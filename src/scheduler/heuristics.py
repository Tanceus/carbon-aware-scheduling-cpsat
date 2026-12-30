"""Stronger list-scheduling heuristics than the single greedy rule in ``greedy.py``.

* ``best_of_k``: greedy placement in ``k`` seeded random job orders, plus greedy's own
  earliest-deadline-first order; the best schedule is returned, so it is never worse
  than greedy.
* ``local_search``: starts from greedy's schedule and re-places jobs, alone or in pairs,
  as long as the plan improves. It stops at a local optimum or after ``max_moves``
  tried moves. The cap counts moves, not seconds, so the result does not depend on the
  machine.

A schedule is better if it leaves fewer jobs unscheduled or, at an equal number, if its
carbon on the instance's own (planning) intensity is lower.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from src import seeds
from src.capacity import Usage
from src.model import Instance, Job, Schedule

DEFAULT_K = 32
DEFAULT_MAX_MOVES = 200_000
EPS_G = 1e-6  # smallest improvement in grams that counts; far below one solver unit (1 mg)


@dataclass(frozen=True)
class SearchResult:
    schedule: Schedule
    moves: int  # moves tried
    capped: bool  # stopped by ``max_moves`` before reaching a local optimum


def edf_order(jobs: Sequence[Job]) -> list[Job]:
    """The job order of ``greedy.schedule``."""
    return sorted(jobs, key=lambda j: (j.deadline, j.release, j.id))


class _Plan:
    """A partial schedule with its resource usage. Starts are tried cheapest first."""

    def __init__(self, instance: Instance) -> None:
        self.instance = instance
        self.choices: dict[str, list[tuple[float, int]]] = {}  # job -> (grams, start), best first
        for job in instance.jobs:
            sums = [
                (instance.window_ci_sum(s, job.duration), s) for s in range(job.release, job.latest_start + 1)
            ]
            unit = job.power_kw * instance.slot_hours
            self.choices[job.id] = [(unit * w, s) for w, s in sorted(sums)]
        self.reset()

    def reset(self) -> None:
        self.usage = Usage(self.instance)
        self.placed: dict[str, tuple[float, int]] = {}

    def _fits(self, job: Job, start: int) -> bool:
        end = start + job.duration
        for name, qty in job.resources.items():
            if qty and max(self.usage.used[name][start:end]) > self.usage.capacity[name] - qty:
                return False
        return True

    def _put(self, job: Job, choice: tuple[float, int]) -> None:
        self.usage.place(job, choice[1])
        self.placed[job.id] = choice

    def insert(self, job: Job) -> None:
        """Place the job at its cheapest start that fits (ties: earliest), if there is one."""
        for choice in self.choices[job.id]:
            if self._fits(job, choice[1]):
                self._put(job, choice)
                return

    def remove(self, job: Job) -> tuple[float, int] | None:
        choice = self.placed.pop(job.id, None)
        if choice is not None:
            self.usage.remove(job, choice[1])
        return choice

    def regret(self, job: Job) -> float:
        """Grams above the job's cheapest start; infinite if it is not placed."""
        choice = self.placed.get(job.id)
        return math.inf if choice is None else choice[0] - self.choices[job.id][0][0]

    def replace(self, jobs: tuple[Job, ...]) -> bool:
        """Take the jobs out and insert them again in this order; undo unless better."""
        before = [self.remove(j) for j in jobs]
        for j in jobs:
            self.insert(j)
        after = [self.placed.get(j.id) for j in jobs]
        missing = [sum(1 for c in x if c is None) for x in (before, after)]
        grams = [math.fsum(c[0] for c in x if c is not None) for x in (before, after)]
        if missing[1] < missing[0] or (missing[1] == missing[0] and grams[1] < grams[0] - EPS_G):
            return True
        for j in jobs:
            self.remove(j)
        for j, choice in zip(jobs, before, strict=True):
            if choice is not None:
                self._put(j, choice)
        return False

    def blockers(self, job: Job) -> list[Job]:
        """Placed jobs that run during the job's cheapest window and share a resource with it."""
        lo = self.choices[job.id][0][1]
        hi = lo + job.duration
        needs = {name for name, qty in job.resources.items() if qty}
        out = []
        for other in self.instance.jobs:
            choice = self.placed.get(other.id)
            if other.id == job.id or choice is None:
                continue
            if choice[1] < hi and lo < choice[1] + other.duration:
                if any(other.resources.get(name) for name in needs):
                    out.append(other)
        return out

    def key(self) -> tuple[int, float]:
        return len(self.instance.jobs) - len(self.placed), math.fsum(g for g, _ in self.placed.values())

    def schedule(self, method: str) -> Schedule:
        order = edf_order(self.instance.jobs)
        starts = {j.id: self.placed[j.id][1] for j in order if j.id in self.placed}
        return Schedule(method, self.instance, starts, tuple(j.id for j in order if j.id not in starts))


def best_of_k(instance: Instance, seed: int, k: int = DEFAULT_K) -> Schedule:
    r = seeds.rng(seed)
    plan = _Plan(instance)
    orders = [edf_order(instance.jobs)]
    orders += [seeds.shuffled(r, instance.jobs) for _ in range(k)]
    best, best_key = None, None
    for order in orders:
        plan.reset()
        for job in order:
            plan.insert(job)
        key = plan.key()
        if best_key is None or key < best_key:  # ties: the earlier order
            best, best_key = plan.schedule("best_of_k"), key
    return best


def local_search(instance: Instance, max_moves: int = DEFAULT_MAX_MOVES) -> SearchResult:
    """Greedy, then sweeps over the jobs in order of decreasing regret. A job is first
    re-placed alone, then together with each job that blocks its cheapest window (it is
    placed first, the other one second). The first improvement ends the job's turn. Sweeps
    repeat until one of them changes nothing."""
    plan = _Plan(instance)
    for job in edf_order(instance.jobs):
        plan.insert(job)
    moves, improved = 0, True
    while improved:
        improved = False
        for job in sorted(instance.jobs, key=lambda j: (-plan.regret(j), j.id)):
            if plan.regret(job) <= EPS_G:
                continue
            for group in [(job,), *((job, other) for other in plan.blockers(job))]:
                if moves >= max_moves:
                    return SearchResult(plan.schedule("local_search"), moves, True)
                moves += 1
                if plan.replace(group):
                    improved = True
                    break
    return SearchResult(plan.schedule("local_search"), moves, False)
