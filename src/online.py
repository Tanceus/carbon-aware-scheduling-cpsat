"""Rolling-horizon simulation: the scheduler learns about jobs and forecasts as time passes.

In every slot ``now`` in which an arrived job has not started, the policy plans all of those
jobs again with the forecast it is given for ``now``. Jobs planned for ``now`` start and are
fixed from then on (non-preemptive); everything else may be planned differently in the next slot.

What a policy can see is limited by construction. ``simulate`` is never given the actual
intensity, so it cannot be leaked; the caller scores the starts afterwards. A policy gets an
``Instance`` holding only jobs that have arrived, the forecast for ``now`` and the capacity taken
by running jobs. Slot 0 of that instance is ``now``.

Deadlines. A policy never plans a job past its deadline, but jobs that arrive later can make a
deadline impossible that was fine before. One rule, the same for every policy, keeps the
simulation going: jobs that the policy could not place, and jobs whose latest start has passed,
take the earliest slots that the plan leaves free (earliest deadline first). They never displace
a job that can still be on time. Every job that finishes late is a deadline miss.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from src import seeds
from src.capacity import Usage
from src.model import Instance, Job, Schedule
from src.scheduler import cpsat, greedy, heuristics
from src.scheduler.params import SolverParams

Forecast = Callable[[int, int], Sequence[float]]  # (now, horizon) -> values for now, now + 1, ...


@dataclass(frozen=True)
class Plan:
    starts: Mapping[str, int]  # relative to now; jobs left out could not be placed
    status: str = ""  # solver status, empty for heuristics
    fallback: bool = False  # the solver gave no schedule, so greedy's plan was used
    deterministic_time: float = 0.0


# (instance, previous plan relative to now, now) -> plan
Policy = Callable[[Instance, Mapping[str, int], int], Plan]


@dataclass(frozen=True)
class Replan:
    now: int
    jobs: int
    wall_s: float
    plan: Plan


@dataclass(frozen=True)
class OnlineRun:
    starts: Mapping[str, int]
    replans: tuple[Replan, ...] = field(repr=False)


def _earliest_fit(taken: dict[str, list[int]], capacity: Mapping[str, int], job: Job) -> int:
    """First start with room; ``taken`` is extended with free slots where it ends."""
    if any(q > capacity[r] for r, q in job.resources.items()):
        raise ValueError(f"job {job.id} needs more than the capacity")
    s = 0
    while True:
        for r, q in job.resources.items():
            row = taken[r]
            row.extend([0] * (s + job.duration - len(row)))
            full = [t for t in range(s, s + job.duration) if row[t] + q > capacity[r]]
            if full:
                s = full[-1] + 1
                break
        else:
            return s


def _take(taken: dict[str, list[int]], job: Job, start: int) -> None:
    for r, q in job.resources.items():
        row = taken[r]
        row.extend([0] * (start + job.duration - len(row)))
        for t in range(start, start + job.duration):
            row[t] += q


def simulate(
    jobs: Sequence[Job], capacity: Mapping[str, int], slot_minutes: int, forecast: Forecast, policy: Policy
) -> OnlineRun:
    arrivals = sorted(jobs, key=lambda j: (j.release, j.id))
    pending: dict[str, Job] = {}
    running: list[tuple[Job, int]] = []
    starts: dict[str, int] = {}
    previous: dict[str, int] = {}  # absolute planned starts of pending jobs
    replans = []
    now = nxt = 0
    while nxt < len(arrivals) or pending:
        while nxt < len(arrivals) and arrivals[nxt].release <= now:
            pending[arrivals[nxt].id] = arrivals[nxt]
            nxt += 1
        if pending:
            running = [(j, s) for j, s in running if s + j.duration > now]
            taken: dict[str, list[int]] = {r: [] for r in capacity}
            for j, s in running:
                rest = Job(j.id, 0, s + j.duration - now, s + j.duration - now, j.power_kw, j.resources)
                _take(taken, rest, 0)
            planned: dict[str, int] = {}
            waiting = sorted(pending.values(), key=lambda j: (j.deadline, j.release, j.id))
            open_jobs = [j for j in waiting if j.latest_start >= now]
            if open_jobs:
                horizon = max(j.deadline for j in open_jobs) - now
                inst = Instance(
                    jobs=tuple(
                        Job(j.id, 0, j.duration, j.deadline - now, j.power_kw, j.resources) for j in open_jobs
                    ),
                    ci=tuple(forecast(now, horizon)),
                    slot_minutes=slot_minutes,
                    capacity=capacity,
                    occupied={r: tuple((row + [0] * horizon)[:horizon]) for r, row in taken.items()},
                )
                before = {j.id: previous[j.id] - now for j in open_jobs if j.id in previous}
                t0 = time.perf_counter()
                plan = policy(inst, before, now)
                replans.append(Replan(now, len(open_jobs), time.perf_counter() - t0, plan))
                _check(inst, plan)
                for j in open_jobs:
                    if j.id in plan.starts:
                        planned[j.id] = plan.starts[j.id]
                        _take(taken, j, planned[j.id])
            for j in [j for j in waiting if j.id not in planned]:
                planned[j.id] = _earliest_fit(taken, capacity, j)
                _take(taken, j, planned[j.id])
            for i, s in planned.items():
                if s == 0:
                    job = pending.pop(i)
                    starts[i] = now
                    running.append((job, now))
            previous = {i: now + s for i, s in planned.items() if s > 0}
        now += 1
    return OnlineRun(starts, tuple(replans))


def _check(inst: Instance, plan: Plan) -> None:
    """A policy that breaks a deadline or the capacity is a bug, not a result."""
    usage = Usage(inst)
    for i, s in plan.starts.items():
        job = inst.job_by_id[i]
        if not 0 <= s <= job.latest_start or not usage.fits(job, s):
            raise AssertionError(f"policy placed job {i} at an invalid start {s}")
        usage.place(job, s)


def _key(schedule: Schedule) -> tuple[int, float]:
    inst = schedule.instance
    return len(schedule.unscheduled), math.fsum(
        inst.job_carbon_g(inst.job_by_id[i], s) for i, s in sorted(schedule.starts.items())
    )


def greedy_policy(inst: Instance, previous: Mapping[str, int], now: int) -> Plan:
    return Plan(greedy.schedule(inst).starts)


def best_heuristic_policy(seed: int, k: int, max_moves: int) -> Policy:
    """The best plan of greedy, best-of-k and local search, judged on the forecast."""

    def policy(inst: Instance, previous: Mapping[str, int], now: int) -> Plan:
        found = [
            greedy.schedule(inst),
            heuristics.best_of_k(inst, seeds.derive_seed(seed, "replan", now), k),
            heuristics.local_search(inst, max_moves).schedule,
        ]
        return Plan(min(found, key=_key).starts)  # ties: the first of the list

    return policy


def updated_plan(inst: Instance, previous: Mapping[str, int]) -> dict[str, int] | None:
    """The previous plan with new jobs added by greedy's rule, or ``None`` if one does not fit."""
    usage, out = Usage(inst), {}
    for i, s in previous.items():
        job = inst.job_by_id[i]
        if s > job.latest_start or not usage.fits(job, s):
            return None
        usage.place(job, s)
        out[i] = s
    for job in heuristics.edf_order([j for j in inst.jobs if j.id not in previous]):
        options = [s for s in range(job.latest_start + 1) if usage.fits(job, s)]
        if not options:
            return None
        s = min(options, key=lambda s: (inst.window_ci_sum(s, job.duration), s))
        usage.place(job, s)
        out[job.id] = s
    return out


def cpsat_policy(params: SolverParams) -> Policy:
    """CP-SAT, warm-started with the previous plan (new jobs added by greedy's rule); if that is
    no longer valid, with greedy's plan. Without a solver schedule greedy's plan is used, and marked."""

    def policy(inst: Instance, previous: Mapping[str, int], now: int) -> Plan:
        hint = updated_plan(inst, previous)
        fresh = greedy.schedule(inst)
        if hint is None and fresh.is_complete:
            hint = dict(fresh.starts)
        res = cpsat.solve(inst, params, hint=hint)
        if res.schedule.is_complete:
            return Plan(res.schedule.starts, res.status, False, res.deterministic_time)
        return Plan(fresh.starts, res.status, True, res.deterministic_time)

    return policy
