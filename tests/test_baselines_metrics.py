"""Unit tests: model validation, generator, baselines, metrics, seeds."""

from __future__ import annotations

import math

import pytest
from conftest import random_instance

from src import baselines as B
from src import jobs as J
from src import metrics as M
from src import seeds
from src.model import Instance, Job, Schedule


def _two_job_instance():
    a = Job("a", release=0, duration=2, deadline=4, power_kw=2.0, resources={"gpu": 1})
    b = Job("b", release=1, duration=1, deadline=4, power_kw=1.0, resources={"gpu": 1})
    return Instance((a, b), ci=[100, 200, 300, 50], slot_minutes=30, capacity={"gpu": 2})


# ---- model -------------------------------------------------------------------


def test_job_validation():
    with pytest.raises(ValueError):
        Job("x", release=0, duration=3, deadline=2, power_kw=1.0)
    with pytest.raises(ValueError):
        Job("x", release=0, duration=0, deadline=2, power_kw=1.0)
    with pytest.raises(ValueError):
        Job("x", release=0, duration=1, deadline=2, power_kw=-1.0)
    with pytest.raises(ValueError):
        Job("x", release=0, duration=1, deadline=2, power_kw=1.0, resources={"gpu": 1.5})


def test_instance_validation():
    job = Job("a", release=0, duration=2, deadline=5, power_kw=1.0, resources={"gpu": 1})
    with pytest.raises(ValueError):  # deadline beyond CI horizon
        Instance((job,), ci=[1, 2, 3], slot_minutes=30, capacity={"gpu": 1})
    with pytest.raises(ValueError):  # resource without capacity
        Instance((job,), ci=[1] * 5, slot_minutes=30, capacity={"cpu": 1})
    with pytest.raises(ValueError):  # duplicate ids
        Instance((job, job), ci=[1] * 5, slot_minutes=30, capacity={"gpu": 2})


def test_schedule_must_account_for_every_job():
    inst = _two_job_instance()
    with pytest.raises(ValueError):
        Schedule("x", inst, {"a": 0})
    with pytest.raises(ValueError):
        Schedule("x", inst, {"a": 0, "b": 1}, ("b",))


# ---- generator ---------------------------------------------------------------


@pytest.mark.parametrize("slack", [0.0, 0.25, 1.0, 3.0])
def test_generator_slack_is_exact(slack):
    for job in J.generate_jobs(J.WorkloadSpec(n_jobs=200, slack_ratio=slack), 1):
        assert job.slack_slots == math.floor(slack * job.duration + 1e-9)
        assert 1 <= job.duration <= 16 and 0 <= job.release < 48
        assert job.resources["gpu"] in (1, 2, 4, 8)
        assert 0.3 * job.resources["gpu"] - 0.01 <= job.power_kw <= 0.7 * job.resources["gpu"] + 0.01


@pytest.mark.parametrize("contention", [0.5, 0.9, 1.3])
def test_capacity_hits_target_contention(contention):
    jobs = J.generate_jobs(J.WorkloadSpec(n_jobs=100, slack_ratio=1.0), 3)
    cap = J.capacity_for_contention(jobs, contention)
    real = J.realised_contention(jobs, cap)["gpu"]
    peak = J.asap_peak_demand(jobs)["gpu"]
    assert real <= contention + 1e-9
    assert cap["gpu"] == math.ceil(peak / contention - 1e-9)  # no clamp at this size
    assert cap["gpu"] >= max(j.resources["gpu"] for j in jobs)


def test_capacity_never_below_largest_demand():
    jobs = (Job("a", release=0, duration=1, deadline=1, power_kw=1.0, resources={"gpu": 8}),)
    assert J.capacity_for_contention(jobs, 1.3) == {"gpu": 8}


# ---- baselines ---------------------------------------------------------------


def test_uncapacitated_baselines():
    inst = random_instance(11)
    asap = B.asap(inst, respect_capacity=False)
    late = B.latest_start(inst, respect_capacity=False)
    rnd = B.random_start(inst, 5, respect_capacity=False)
    for j in inst.jobs:
        assert asap.starts[j.id] == j.release
        assert late.starts[j.id] == j.latest_start
        assert j.release <= rnd.starts[j.id] <= j.latest_start


@pytest.mark.parametrize("seed", range(300, 340))
def test_capacity_aware_baselines(seed):
    inst = random_instance(seed)
    for sched in (B.asap(inst), B.latest_start(inst), B.random_start(inst, seed)):
        assert M.capacity_violations(sched) == 0
        assert M.release_violations(sched) == 0
    assert M.deadline_violations(B.latest_start(inst)) == 0
    assert M.deadline_violations(B.random_start(inst, seed)) == 0


def test_latest_start_baseline_prefers_late_slots():
    inst = _two_job_instance()
    assert B.latest_start(inst).starts == {"a": 2, "b": 3}


# ---- metrics -----------------------------------------------------------------


def test_carbon_hand_computed():
    inst = _two_job_instance()
    s = Schedule("x", inst, {"a": 0, "b": 3})
    # a: 2 kW * 0.5 h * (100 + 200) = 300 g; b: 1 kW * 0.5 h * 50 = 25 g
    assert M.carbon_g(s, inst.ci) == pytest.approx(325.0)
    # scored on a different CI (e.g. actual vs forecast)
    assert M.carbon_g(s, [10, 10, 10, 10]) == pytest.approx(2 * 0.5 * 20 + 1 * 0.5 * 10)


def test_savings_pct_signed_and_unclamped():
    inst = _two_job_instance()
    good = Schedule("good", inst, {"a": 0, "b": 3})  # 325 g
    bad = Schedule("bad", inst, {"a": 1, "b": 2})  # 2*0.5*500 + 0.5*300 = 650 g
    assert M.savings_pct(good, bad, inst.ci) == pytest.approx(50.0)
    assert M.savings_pct(bad, good, inst.ci) == pytest.approx(-100.0)


def test_savings_across_ci_modes_same_jobs():
    inst = _two_job_instance()
    forecast_view = Instance(inst.jobs, ci=[10, 10, 10, 10], slot_minutes=30, capacity=dict(inst.capacity))
    planned = Schedule("on_forecast", forecast_view, {"a": 0, "b": 3})
    asap = Schedule("asap", inst, {"a": 1, "b": 2})
    # Both scored on the actual CI (inst.ci): 325 g vs 650 g.
    assert M.savings_pct(planned, asap, inst.ci) == pytest.approx(50.0)
    other_jobs = Instance((inst.jobs[0],), ci=list(inst.ci), slot_minutes=30, capacity=dict(inst.capacity))
    with pytest.raises(ValueError):
        M.savings_pct(Schedule("x", other_jobs, {"a": 0}), asap, inst.ci)


def test_savings_requires_complete_schedules():
    inst = _two_job_instance()
    full = Schedule("full", inst, {"a": 0, "b": 3})
    partial = Schedule("partial", inst, {"a": 0}, ("b",))
    with pytest.raises(M.IncompleteScheduleError):
        M.savings_pct(partial, full, inst.ci)
    assert M.infeasible_count(partial) == 1


def test_violation_counters():
    inst = _two_job_instance()
    late = Schedule("late", inst, {"a": 3 - 1, "b": 3})
    assert M.deadline_violations(late) == 0
    tight = Instance(
        (Job("a", release=1, duration=2, deadline=3, power_kw=1.0, resources={"gpu": 1}),),
        ci=[1, 1, 1, 1, 1],
        slot_minutes=30,
        capacity={"gpu": 1},
    )
    assert M.deadline_violations(Schedule("x", tight, {"a": 2})) == 1
    assert M.release_violations(Schedule("x", tight, {"a": 0})) == 1
    crowded = Instance(
        tuple(Job(i, release=0, duration=2, deadline=4, power_kw=1.0, resources={"gpu": 1}) for i in "abc"),
        ci=[1] * 4,
        slot_minutes=30,
        capacity={"gpu": 2},
    )
    assert M.capacity_violations(Schedule("x", crowded, {"a": 0, "b": 0, "c": 1})) == 1


# ---- seeds -------------------------------------------------------------------


def test_rand_helpers_respect_bounds():
    r = seeds.rng(1)
    ints = [seeds.rand_int(r, 3, 7) for _ in range(2000)]
    assert min(ints) == 3 and max(ints) == 7
    assert sorted(seeds.shuffled(r, list(range(20)))) == list(range(20))
    assert {seeds.rand_choice(r, "abc", [0, 1, 0]) for _ in range(100)} == {"b"}
