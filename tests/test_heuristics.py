"""Best-of-k greedy and local search: valid, deterministic, never worse than greedy."""

from __future__ import annotations

import random
from itertools import product

import pytest
from conftest import random_ci, random_instance

from src import jobs as J
from src import metrics as M
from src.model import Instance, Job
from src.scheduler import cpsat, greedy
from src.scheduler import heuristics as H


def _key(schedule) -> tuple[int, float]:
    return M.infeasible_count(schedule), M.carbon_g(schedule, schedule.instance.ci)


def _valid(schedule) -> None:
    inst = schedule.instance
    assert M.capacity_violations(schedule) == 0
    assert M.deadline_violations(schedule) == 0
    assert M.release_violations(schedule) == 0
    assert set(schedule.starts) | set(schedule.unscheduled) == {j.id for j in inst.jobs}
    assert not set(schedule.starts) & set(schedule.unscheduled)


@pytest.mark.parametrize("seed", range(40))
def test_valid_deterministic_and_never_worse_than_greedy(seed):
    inst = random_instance(seed, n_range=(2, 30))
    g = _key(greedy.schedule(inst))
    b, ls = H.best_of_k(inst, seed=seed, k=8), H.local_search(inst)
    for s in (b, ls.schedule):
        _valid(s)
        assert _key(s) <= (g[0], g[1] + 1e-6)
    assert b.starts == H.best_of_k(inst, seed=seed, k=8).starts
    assert ls == H.local_search(inst)
    assert not ls.capped


@pytest.mark.parametrize("seed", range(20))
def test_best_of_zero_orders_is_greedy(seed):
    inst = random_instance(seed, n_range=(2, 40))
    g = greedy.schedule(inst)
    s = H.best_of_k(inst, seed=1, k=0)
    assert s.starts == g.starts
    assert set(s.unscheduled) == set(g.unscheduled)


def test_more_orders_never_hurt():
    inst = random_instance(3, contention=1.2, n_range=(25, 25))
    keys = [_key(H.best_of_k(inst, seed=5, k=k)) for k in (0, 1, 4, 16, 32)]
    assert keys == sorted(keys, reverse=True)


@pytest.mark.parametrize("seed", range(25))
def test_never_below_the_proven_optimum(seed):
    inst = random_instance(seed, contention=0.9, n_range=(3, 8))
    res = cpsat.solve(inst)
    assert res.is_optimal
    for s in (H.best_of_k(inst, seed=seed), H.local_search(inst).schedule):
        if s.is_complete:
            assert cpsat.scaled_cost(inst, s.starts) >= res.objective_scaled


def _blocked() -> Instance:
    """The early-deadline job takes the only clean slot; swapping the two is much better."""
    small = Job("a", 0, 1, 2, 1.0, {"gpu": 1})
    large = Job("b", 0, 1, 3, 10.0, {"gpu": 1})
    return Instance((small, large), (10.0, 100.0, 100.0), 60, {"gpu": 1})


def test_local_search_swaps_a_blocking_job():
    inst = _blocked()
    assert greedy.schedule(inst).starts == {"a": 0, "b": 1}
    res = H.local_search(inst)
    assert res.schedule.starts == {"b": 0, "a": 1}
    assert res.moves >= 2 and not res.capped
    assert _key(res.schedule)[1] == min(
        inst.job_carbon_g(inst.jobs[0], s) + inst.job_carbon_g(inst.jobs[1], t)
        for s, t in product(range(2), range(3))
        if s != t
    )


def test_move_cap_is_respected_and_reported():
    res = H.local_search(_blocked(), max_moves=1)
    assert res.capped and res.moves == 1
    assert res.schedule.starts == greedy.schedule(_blocked()).starts


def test_local_search_can_place_a_job_greedy_left_out():
    found = 0
    for seed in range(300):
        inst = random_instance(seed, contention=1.3, n_range=(6, 14))
        before, after = greedy.schedule(inst), H.local_search(inst).schedule
        assert len(after.unscheduled) <= len(before.unscheduled)
        found += len(after.unscheduled) < len(before.unscheduled)
    assert found > 0


def test_two_resources_are_respected():
    jobs = J.generate_mix(J.MixSpec(n_jobs=40, slack_ratio=1.0), seed=11)
    ci = random_ci(random.Random(4), J.required_horizon(jobs, 8))
    inst = J.build_instance(jobs, ci, 1.1)
    for s in (H.best_of_k(inst, seed=2, k=4), H.local_search(inst).schedule):
        _valid(s)
        assert _key(s) <= _key(greedy.schedule(inst))
