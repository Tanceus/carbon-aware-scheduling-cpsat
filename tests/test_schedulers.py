"""Correctness properties of CP-SAT, greedy and ASAP on random instances."""

from __future__ import annotations

import pytest
from conftest import TEST_PARAMS, random_instance

from src import metrics as M
from src.model import Instance, Job
from src.scheduler import asap, cpsat, greedy

FEASIBLE_SEEDS = range(200)
MIXED_SEEDS = range(1000, 1200)


@pytest.mark.parametrize("seed", FEASIBLE_SEEDS)
def test_cpsat_never_violates_deadline_on_feasible_instances(seed):
    inst = random_instance(seed, contention=0.3 + 0.7 * (seed % 10) / 9)
    # Feasibility certificate: with contention <= 1 every job fits at its release.
    certificate = asap.schedule(inst)
    assert certificate.is_complete and all(certificate.starts[j.id] == j.release for j in inst.jobs)

    res = cpsat.solve(inst, TEST_PARAMS)
    assert res.status == "OPTIMAL"
    sched = res.schedule
    assert sched.is_complete
    assert M.deadline_violations(sched) == 0
    assert M.release_violations(sched) == 0
    assert M.capacity_violations(sched) == 0
    for job in inst.jobs:
        assert sched.starts[job.id] + job.duration <= job.deadline


@pytest.mark.parametrize("seed", list(FEASIBLE_SEEDS) + list(MIXED_SEEDS))
def test_cpsat_objective_never_worse_than_greedy(seed):
    inst = random_instance(seed, contention=None if seed >= 1000 else 0.9)
    res = cpsat.solve(inst, TEST_PARAMS)
    g = greedy.schedule(inst)
    assert res.status in ("OPTIMAL", "INFEASIBLE")
    if g.is_complete:
        # Greedy found a deadline-respecting schedule, so one exists.
        assert res.status == "OPTIMAL"
        assert res.objective_scaled <= cpsat.scaled_cost(inst, g.starts)
    if res.status == "INFEASIBLE":
        assert not g.is_complete


def test_greedy_ever_complete_in_mixed_set():
    complete = sum(greedy.schedule(random_instance(s)).is_complete for s in MIXED_SEEDS)
    incomplete = len(MIXED_SEEDS) - complete
    assert complete > 0 and incomplete > 0  # both branches of the comparison are exercised


def test_greedy_marks_infeasible_instead_of_violating():
    # Two jobs need the same single slot window on a capacity-1 resource.
    jobs = (
        Job("a", release=0, duration=2, deadline=2, power_kw=1.0, resources={"gpu": 1}),
        Job("b", release=0, duration=2, deadline=2, power_kw=1.0, resources={"gpu": 1}),
    )
    inst = Instance(jobs, ci=[100, 100, 50, 50], slot_minutes=30, capacity={"gpu": 1})
    g = greedy.schedule(inst)
    assert g.starts == {"a": 0}
    assert g.unscheduled == ("b",)
    assert M.deadline_violations(g) == 0
    # ASAP places it late instead, and records the violation.
    a = asap.schedule(inst)
    assert a.starts == {"a": 0, "b": 2}
    assert a.late_jobs() == ("b",)
    # CP-SAT proves there is no deadline-respecting schedule.
    assert cpsat.solve(inst, TEST_PARAMS).status == "INFEASIBLE"


@pytest.mark.parametrize("seed", MIXED_SEEDS)
def test_greedy_never_late_and_capacity_never_exceeded(seed):
    inst = random_instance(seed)
    for sched in (greedy.schedule(inst), asap.schedule(inst), cpsat.solve(inst, TEST_PARAMS).schedule):
        assert M.capacity_violations(sched) == 0
        assert M.release_violations(sched) == 0
    assert M.deadline_violations(greedy.schedule(inst)) == 0
    assert M.deadline_violations(cpsat.solve(inst, TEST_PARAMS).schedule) == 0


def test_greedy_takes_cheapest_window():
    job = Job("a", release=0, duration=2, deadline=6, power_kw=2.0, resources={"gpu": 1})
    inst = Instance((job,), ci=[300, 200, 100, 100, 400, 50], slot_minutes=30, capacity={"gpu": 1})
    assert greedy.schedule(inst).starts == {"a": 2}  # 100+100 is the cheapest pair
    assert cpsat.solve(inst, TEST_PARAMS).schedule.starts == {"a": 2}


def test_cpsat_beats_greedy_when_edf_order_misleads():
    # Greedy (EDF) gives job a the cheap slot first; b then has only expensive slots.
    # Optimal: b takes the cheap slot (it has the larger power draw), a waits.
    a = Job("a", release=0, duration=1, deadline=2, power_kw=1.0, resources={"gpu": 1})
    b = Job("b", release=0, duration=1, deadline=3, power_kw=10.0, resources={"gpu": 1})
    inst = Instance((a, b), ci=[50, 400, 400], slot_minutes=60, capacity={"gpu": 1})
    g = greedy.schedule(inst)
    res = cpsat.solve(inst, TEST_PARAMS)
    assert g.starts == {"a": 0, "b": 1}
    assert res.schedule.starts == {"a": 1, "b": 0}
    assert M.carbon_g(res.schedule, inst.ci) < M.carbon_g(g, inst.ci)


def test_cpsat_objective_matches_grams():
    inst = random_instance(7, contention=0.8)
    res = cpsat.solve(inst, TEST_PARAMS)
    assert res.objective_g == pytest.approx(M.carbon_g(res.schedule, inst.ci))
    # Rounding bound documented in params.py: <= 0.5 mg per job.
    assert abs(res.objective_scaled / 1000 - res.objective_g) <= 0.5 * len(inst.jobs) / 1000 + 1e-9


def test_capacity_rows_do_not_change_optimum():
    from src.scheduler.params import SolverParams

    off = SolverParams(max_deterministic_time=10.0, time_indexed_capacity_rows=False)
    for seed in range(2000, 2030):
        inst = random_instance(seed)
        a, b = cpsat.solve(inst, TEST_PARAMS), cpsat.solve(inst, off)
        assert a.status == b.status
        assert a.objective_scaled == b.objective_scaled


def test_empty_instance():
    inst = Instance((), ci=[100.0], slot_minutes=30, capacity={"gpu": 1})
    res = cpsat.solve(inst, TEST_PARAMS)
    assert res.status == "OPTIMAL" and res.schedule.starts == {}
    assert greedy.schedule(inst).starts == {} and asap.schedule(inst).starts == {}


# --- warm start (complete greedy hint) ---------------------------------------


@pytest.mark.parametrize("limit", [0.01, 10.0])
def test_warm_start_reports_the_hint_first_and_never_ends_above_it(limit):
    from dataclasses import replace

    params = replace(TEST_PARAMS, max_deterministic_time=limit)
    hinted = 0
    for seed in range(3000, 3040):
        inst = random_instance(seed, contention=1.2, n_range=(6, 14))
        g = greedy.schedule(inst)
        if not g.is_complete:  # no hint when greedy left a job unscheduled
            continue
        hinted += 1
        res = cpsat.solve(inst, params, hint=g.starts)
        assert res.hint_objective_scaled == cpsat.scaled_cost(inst, g.starts)
        assert res.objective_scaled is not None
        assert res.first_solution_objective_scaled == res.hint_objective_scaled
        assert res.incumbent_le_hint is True
        assert res.objective_scaled <= res.hint_objective_scaled
    assert hinted >= 10


def test_warm_start_does_not_change_the_optimum():
    for seed in range(3100, 3130):
        inst = random_instance(seed, contention=1.1)
        g = greedy.schedule(inst)
        if not g.is_complete:
            continue
        cold, warm = cpsat.solve(inst, TEST_PARAMS), cpsat.solve(inst, TEST_PARAMS, hint=g.starts)
        assert cold.status == warm.status == "OPTIMAL"
        assert cold.objective_scaled == warm.objective_scaled


def test_cold_solve_records_no_hint():
    res = cpsat.solve(random_instance(7, contention=0.8), TEST_PARAMS)
    assert res.hint_objective_scaled is None
    assert res.first_solution_objective_scaled is None
    assert res.incumbent_le_hint is None


def test_hint_must_cover_every_job_inside_its_window():
    inst = random_instance(11, contention=0.8, n_range=(3, 6))
    g = greedy.schedule(inst)
    assert g.is_complete
    first = inst.jobs[0]
    with pytest.raises(ValueError):
        cpsat.solve(inst, TEST_PARAMS, hint={k: v for k, v in g.starts.items() if k != first.id})
    with pytest.raises(ValueError):
        cpsat.solve(inst, TEST_PARAMS, hint={**g.starts, first.id: first.latest_start + 1})
