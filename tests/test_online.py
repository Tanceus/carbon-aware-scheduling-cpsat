"""Rolling-horizon simulation: causality, fixed starts, capacity, deadline rules, scoring."""

from __future__ import annotations

import random
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

import common  # noqa: E402
import exp_online as F  # noqa: E402

from src import data, online  # noqa: E402
from src import metrics as M  # noqa: E402
from src.model import Instance, Job, Schedule  # noqa: E402
from src.scheduler import cpsat, greedy  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

PARAMS = SolverParams(max_deterministic_time=2.0)
POLICIES = {
    "greedy": online.greedy_policy,
    "best_heuristic": online.best_heuristic_policy(7, 4, 500),
    "cpsat": online.cpsat_policy(PARAMS),
}


def _jobs(seed: int, n: int = 9, spread: int = 12) -> tuple[Job, ...]:
    r = random.Random(seed)
    out = []
    for i in range(n):
        rel, dur = r.randrange(spread), r.randint(1, 5)
        out.append(
            Job(f"j{i}", rel, dur, rel + dur + r.randint(2, 14), r.uniform(0.5, 3), {"gpu": r.randint(1, 3)})
        )
    return tuple(out)


def _world(seed: int, n: int = 80) -> list[list[float]]:
    """A different forecast for every decision slot: world[now][k] is for slot now + k."""
    r = random.Random(seed)
    return [[r.uniform(50, 300) for _ in range(n)] for _ in range(n)]


def _forecast(world):
    return lambda now, horizon: world[now][:horizon]


@pytest.mark.parametrize("name", POLICIES)
@pytest.mark.parametrize("seed", range(6))
def test_every_job_runs_once_after_release_within_capacity(name, seed):
    jobs, cap = _jobs(seed), {"gpu": 4}
    run = online.simulate(jobs, cap, 60, _forecast(_world(seed)), POLICIES[name])
    inst = Instance(jobs, (1.0,) * 120, 60, cap)
    sched = Schedule(name, inst, run.starts)
    assert sched.is_complete
    assert M.release_violations(sched) == M.capacity_violations(sched) == 0


@pytest.mark.parametrize("name", POLICIES)
@pytest.mark.parametrize("seed", range(4))
def test_decisions_do_not_depend_on_the_future(name, seed):
    """Leakage test. Everything after slot 8 changes: forecasts and arrivals. What was started
    up to slot 8 must stay the same, and something later must differ (so the test can fail)."""
    cut = 8
    jobs = _jobs(seed)
    a_world, b_world = _world(seed), _world(seed + 1000)
    mixed = a_world[: cut + 1] + b_world[cut + 1 :]
    others = tuple(j for j in jobs if j.release <= cut)
    late = Job("new", cut + 1, 3, cut + 12, 5.0, {"gpu": 3})
    a = online.simulate(jobs, {"gpu": 4}, 60, _forecast(a_world), POLICIES[name]).starts
    b = online.simulate((*others, late), {"gpu": 4}, 60, _forecast(mixed), POLICIES[name]).starts
    assert {i: s for i, s in a.items() if s <= cut} == {i: s for i, s in b.items() if s <= cut}
    assert a != b


def test_a_policy_sees_only_arrived_jobs_and_the_forecast_of_that_slot():
    jobs, world, seen = _jobs(3), _world(3), []
    release = {j.id: j.release for j in jobs}

    def spy(inst, previous, now):
        seen.append(now)
        assert all(release[j.id] <= now for j in inst.jobs)
        assert set(previous) <= {j.id for j in inst.jobs}
        assert inst.ci == tuple(world[now][: inst.horizon])
        return online.greedy_policy(inst, previous, now)

    online.simulate(jobs, {"gpu": 4}, 60, _forecast(world), spy)
    assert seen == sorted(set(seen)) and seen[0] == min(release.values())


@pytest.mark.parametrize("seed", range(5))
def test_with_nothing_new_to_learn_online_equals_offline(seed):
    """All jobs known at slot 0 and forecasts that never change."""
    ci = _world(seed)[0]
    jobs = tuple(Job(j.id, 0, j.duration, j.deadline, j.power_kw, j.resources) for j in _jobs(seed, n=6))
    cap = {"gpu": 5}

    def constant(now, horizon):
        return ci[now : now + horizon]

    offline = Instance(jobs, tuple(ci), 60, cap)
    g = greedy.schedule(offline)
    if g.is_complete:
        assert online.simulate(jobs, cap, 60, constant, online.greedy_policy).starts == g.starts
    best = cpsat.solve(offline, PARAMS)
    assert best.status in ("OPTIMAL", "INFEASIBLE")
    if best.is_optimal:
        run = online.simulate(jobs, cap, 60, constant, POLICIES["cpsat"])
        assert cpsat.scaled_cost(offline, run.starts) == best.objective_scaled


def test_a_deadline_lost_to_a_later_arrival_is_counted_not_hidden():
    # The first job waits for the cheap slot 4; then a job that fills the cluster must start at once.
    first = Job("a", 0, 2, 6, 1.0, {"gpu": 1})
    second = Job("b", 3, 4, 7, 1.0, {"gpu": 1})
    ci = [9.0, 9.0, 9.0, 9.0, 1.0, 1.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0]
    for policy in POLICIES.values():
        run = online.simulate((first, second), {"gpu": 1}, 60, lambda t, h: ci[t : t + h], policy)
        sched = Schedule("x", Instance((first, second), (1.0,) * 20, 60, {"gpu": 1}), run.starts)
        assert sched.late_jobs() == ("b",)  # one must be late; it does not displace the other
        assert M.capacity_violations(sched) == 0


def test_an_infeasible_replan_is_marked_as_a_fallback():
    jobs = (Job("a", 0, 3, 3, 1.0, {"gpu": 1}), Job("b", 0, 3, 4, 1.0, {"gpu": 1}))
    run = online.simulate(jobs, {"gpu": 1}, 60, lambda t, h: [1.0] * h, POLICIES["cpsat"])
    assert run.replans[0].plan.status == "INFEASIBLE" and run.replans[0].plan.fallback
    assert run.starts == {"a": 0, "b": 3}


def test_a_policy_that_breaks_a_rule_stops_the_run():
    job = Job("a", 0, 1, 3, 1.0, {"gpu": 1})
    with pytest.raises(AssertionError, match="invalid start"):
        online.simulate((job,), {"gpu": 1}, 60, lambda t, h: [1.0] * h, lambda *_: online.Plan({"a": 5}))


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("rows", [True, False])
def test_occupied_capacity_equals_fixed_jobs(seed, rows):
    """CP-SAT and greedy: capacity marked as taken acts like jobs that cannot move."""
    r = random.Random(seed)
    jobs = tuple(
        Job(j.id, 0, j.duration, j.deadline, j.power_kw, j.resources) for j in _jobs(seed, n=5, spread=1)
    )
    horizon = max(j.deadline for j in jobs)
    ci = tuple(r.uniform(50, 300) for _ in range(horizon))
    busy = [Job(f"b{k}", s, 3, s + 3, 0.0, {"gpu": q}) for k, (s, q) in enumerate(((0, 2), (3, 1), (5, 3)))]
    row = [0] * horizon
    for b in busy:
        for t in range(b.release, min(b.deadline, horizon)):
            row[t] += b.resources["gpu"]
    a = Instance(jobs, ci, 60, {"gpu": 5}, {"gpu": tuple(row)})
    pad = (0.0,) * max(0, 8 - horizon)
    b = Instance((*jobs, *busy), ci + pad, 60, {"gpu": 5})
    params = SolverParams(max_deterministic_time=5.0, time_indexed_capacity_rows=rows)
    x, y = cpsat.solve(a, params), cpsat.solve(b, params)
    assert (x.status, x.objective_scaled) == (y.status, y.objective_scaled)
    if x.schedule.is_complete:
        assert M.capacity_violations(x.schedule) == 0


def test_occupied_is_validated():
    job = Job("a", 0, 1, 2, 1.0, {"gpu": 1})
    for bad in ((1,), (6, 0), (-1, 0)):
        with pytest.raises(ValueError, match="occupied"):
            Instance((job,), (1.0, 1.0), 60, {"gpu": 5}, {"gpu": bad})


def test_warm_start_plan_keeps_old_starts_and_adds_new_jobs():
    jobs = (Job("a", 0, 1, 4, 1.0, {"gpu": 1}), Job("b", 0, 1, 4, 1.0, {"gpu": 1}))
    inst = Instance(jobs, (5.0, 1.0, 3.0, 4.0), 60, {"gpu": 1})
    assert online.updated_plan(inst, {"a": 1}) == {"a": 1, "b": 2}
    full = Instance(jobs, (5.0, 1.0, 3.0, 4.0), 60, {"gpu": 1}, {"gpu": (0, 1, 0, 0)})
    assert online.updated_plan(full, {"a": 1}) is None


# ---- the experiment script ------------------------------------------------------


def test_forecasts_use_the_newest_usable_entry_and_never_a_later_one():
    class Guard(list):
        limit = 0

        def __getitem__(self, i):
            assert i <= self.limit, "asked for a forecast from the future"
            return super().__getitem__(i)

    known = Guard([tuple(100.0 * t + k for k in range(50)) if t % 5 == 0 else None for t in range(100)])
    f = F.forecasts(known, 20)
    for now in range(30):
        known.limit = 20 + now
        source = (20 + now) // 5 * 5
        assert f(now, 10) == tuple(100.0 * source + (20 + now - source) + k for k in range(10))
    known = Guard([None] * 5)
    known.limit = 4
    with pytest.raises(F.NotYetKnown):
        F.forecasts(known, 0)(3, 5)


@pytest.mark.parametrize("name", F.POLICIES)
def test_starts_do_not_depend_on_the_actual_intensity(name, monkeypatch):
    """The actual series picks nothing: replace it and every online start stays the same."""
    pool = common.trace.Pool(
        tuple((d, 600 * k, 1800 * (1 + k % 9), 100) for d in range(7) for k in range(40))
    )
    monkeypatch.setattr(common, "trace_pool", lambda: pool)
    cfg = common.load_config()
    cfg["exp_online"] = {**cfg["exp_online"], "max_moves": 300, "k": 2, "replan_deterministic_time": 0.2}
    n = 48 * 30
    r = random.Random(1)
    info = {"issued": [tuple(r.uniform(50, 300) for _ in range(60)) for _ in range(n)], "last_day": []}
    starts = []
    for shift in (0.0, 500.0):
        actual = tuple(100.0 + shift * (t % 3) + t % 11 for t in range(n))
        series = data.Series(datetime(2023, 6, 1, tzinfo=UTC), 30, actual, actual, (True,) * n)
        inst, meta = F.build(cfg, series, info, "summer_2023", 8, 1.3, 3.0, 0)
        f = F.forecasts(info["issued"], meta["offset_slot"])
        run = online.simulate(inst.jobs, inst.capacity, 30, f, F.policy(cfg, name, 5))
        starts.append((meta["offset_slot"], run.starts))
    assert starts[0] == starts[1]


def test_derived_percentages():
    rec = {
        "asap": {"carbon_g": 200.0},
        "oracle": {"carbon_g": 100.0},
        "greedy": {"carbon_g": 150.0},
        "best_heuristic": {"carbon_g": 125.0},
        "cpsat": {"carbon_g": 120.0},
    }
    d = F.compare(rec)
    assert d["savings_pct"] == {"greedy": 25.0, "best_heuristic": 37.5, "cpsat": 40.0, "oracle": 50.0}
    assert d["regret_pct"] == pytest.approx({"greedy": 50.0, "best_heuristic": 25.0, "cpsat": 20.0})
    assert d["gap_pct"] == pytest.approx({"greedy": 20.0, "best_heuristic": 4.0})
    rec["oracle"]["carbon_g"] = None  # no schedule meets every deadline
    assert F.compare(rec)["regret_pct"]["cpsat"] is None
