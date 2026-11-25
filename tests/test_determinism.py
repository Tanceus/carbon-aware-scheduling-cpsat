"""Same seed -> identical jobs, schedules, objectives."""

from __future__ import annotations

import random

from conftest import TEST_PARAMS, random_ci

from src import baselines as B
from src import jobs as J
from src import seeds
from src.scheduler import asap, cpsat, greedy


def _instance(seed: int, n: int = 40):
    spec = J.WorkloadSpec(n_jobs=n, slack_ratio=1.0)
    jobs = J.generate_jobs(spec, seed)
    ci = random_ci(random.Random(seed), J.required_horizon(jobs, 8))
    return J.build_instance(jobs, ci, contention=1.1)


def test_generator_is_deterministic():
    spec = J.WorkloadSpec(n_jobs=50, slack_ratio=0.5)
    assert J.generate_jobs(spec, 123) == J.generate_jobs(spec, 123)
    assert J.generate_jobs(spec, 123) != J.generate_jobs(spec, 124)


def test_cpsat_same_seed_same_schedule_and_objective():
    inst = _instance(5)
    a, b = cpsat.solve(inst, TEST_PARAMS), cpsat.solve(inst, TEST_PARAMS)
    assert a.status == b.status
    assert a.schedule.starts == b.schedule.starts
    assert a.objective_scaled == b.objective_scaled
    assert a.deterministic_time == b.deterministic_time


def test_cpsat_deterministic_under_time_limit():
    # A budget too small to prove optimality on 120 jobs: the incumbent must still repeat.
    spec = J.WorkloadSpec(n_jobs=120, slack_ratio=3.0)
    jobs = J.generate_jobs(spec, 9)
    inst = J.build_instance(jobs, random_ci(random.Random(9), J.required_horizon(jobs, 8)), 1.2)
    from src.scheduler.params import SolverParams

    p = SolverParams(max_deterministic_time=0.05)
    a, b = cpsat.solve(inst, p), cpsat.solve(inst, p)
    assert a.status == b.status
    assert a.schedule.starts == b.schedule.starts
    assert a.objective_scaled == b.objective_scaled


def test_list_schedulers_and_baselines_are_deterministic():
    inst = _instance(6)
    assert greedy.schedule(inst) == greedy.schedule(inst)
    assert asap.schedule(inst) == asap.schedule(inst)
    assert B.latest_start(inst) == B.latest_start(inst)
    assert B.random_start(inst, 42) == B.random_start(inst, 42)
    assert B.random_start(inst, 42).starts != B.random_start(inst, 43).starts


def test_derive_seed_is_stable_and_key_sensitive():
    a = seeds.derive_seed(1, "exp_b", 25, 0.9, 3)
    assert a == seeds.derive_seed(1, "exp_b", 25, 0.9, 3)
    assert a != seeds.derive_seed(1, "exp_b", 25, 0.9, 4)
    assert a != seeds.derive_seed(2, "exp_b", 25, 0.9, 3)
    assert 0 <= a < 2**63
