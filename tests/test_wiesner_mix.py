"""Wiesner-style strategies (src/scheduler/wiesner.py) and the job-mix generator
with two resources (src/jobs.py)."""

from __future__ import annotations

import random

import pytest
from conftest import TEST_PARAMS, random_ci, random_instance

from src import jobs as J
from src import metrics as M
from src.model import Instance, Job
from src.scheduler import cpsat, greedy, wiesner


def _inst(ci, jobs, cap=1):
    return Instance(jobs=tuple(jobs), ci=tuple(ci), slot_minutes=30, capacity={"gpu": cap})


def test_non_interrupting_takes_cheapest_window_earliest_on_ties():
    ci = [5, 1, 1, 5, 1, 1, 5]
    job = Job("a", release=0, duration=2, deadline=7, power_kw=1.0, resources={"gpu": 1})
    s = wiesner.non_interrupting(_inst(ci, [job]))
    assert s.starts == {"a": 1}
    assert s.is_complete and M.deadline_violations(s) == 0


def test_non_interrupting_ignores_capacity_and_the_violation_is_counted():
    ci = [9, 1, 9]
    jobs = [Job(x, release=0, duration=1, deadline=3, power_kw=1.0, resources={"gpu": 1}) for x in "ab"]
    s = wiesner.non_interrupting(_inst(ci, jobs, cap=1))
    assert s.starts == {"a": 1, "b": 1}
    assert M.capacity_violations(s) == 1
    assert M.capacity_violations(greedy.schedule(_inst(ci, jobs, cap=1))) == 0


def test_interrupting_takes_cheapest_slots_and_counts_pauses():
    ci = [1, 9, 1, 9, 1, 9]
    job = Job("a", release=0, duration=3, deadline=6, power_kw=2.0, resources={"gpu": 1})
    s = wiesner.interrupting(_inst(ci, [job]))
    assert s.slots == {"a": (0, 2, 4)}
    assert s.interruptions() == 2
    assert s.deadline_violations() == 0
    assert s.carbon_g(ci) == pytest.approx(2.0 * 0.5 * 3)


def test_slot_schedule_rejects_wrong_slot_counts():
    job = Job("a", release=0, duration=2, deadline=4, power_kw=1.0, resources={"gpu": 1})
    with pytest.raises(ValueError):
        wiesner.SlotSchedule("x", _inst([1, 1, 1, 1], [job]), {"a": (0,)})
    with pytest.raises(ValueError):
        wiesner.SlotSchedule("x", _inst([1, 1, 1, 1], [job]), {})


@pytest.mark.parametrize("seed", range(40))
def test_wiesner_with_ample_capacity_matches_greedy_and_bounds_cpsat(seed):
    inst = random_instance(seed)
    big = Instance(jobs=inst.jobs, ci=inst.ci, slot_minutes=inst.slot_minutes, capacity={"gpu": 10_000})
    ni = wiesner.non_interrupting(big)
    assert ni.starts == greedy.schedule(big).starts
    it = wiesner.interrupting(big)
    assert it.carbon_g(big.ci) <= M.carbon_g(ni, big.ci) + 1e-9
    # On the capacity-limited instance, per-job shifting is a lower bound on CP-SAT's carbon.
    res = cpsat.solve(inst, TEST_PARAMS)
    if res.status == "OPTIMAL":
        assert M.carbon_g(wiesner.non_interrupting(inst), inst.ci) <= res.objective_g + 1e-6 * len(inst.jobs)


def test_mix_generator_is_deterministic_and_labels_classes():
    spec = J.MixSpec(n_jobs=200, slack_ratio=1.0)
    a, b = J.generate_mix(spec, 7), J.generate_mix(spec, 7)
    assert a == b and a != J.generate_mix(spec, 8)
    classes = {c.name: c for c in spec.classes}
    for job in a:
        cls = classes[J.job_class(job)]
        assert cls.duration_slots[0] <= job.duration <= cls.duration_slots[1]
        assert job.resources["gpu"] in cls.gpu_choices
        assert job.resources["power_w"] == round(job.power_kw * 1000)
        assert job.slack_slots == int(1.0 * job.duration)


def test_mix_class_shares_follow_weights():
    spec = J.MixSpec(n_jobs=6000, slack_ratio=0.0)
    jobs = J.generate_mix(spec, 11)
    for cls in spec.classes:
        share = sum(1 for j in jobs if J.job_class(j) == cls.name) / len(jobs)
        assert abs(share - cls.weight) < 0.03


@pytest.mark.parametrize("seed", range(12))
def test_two_resources_are_both_respected(seed):
    r = random.Random(seed)
    job_set = J.generate_mix(J.MixSpec(n_jobs=r.randint(4, 12), slack_ratio=r.choice([0.5, 1.0, 2.0])), seed)
    ci = random_ci(r, J.required_horizon(job_set, 4))
    inst = J.build_instance(job_set, ci, contention=r.uniform(0.6, 1.2))
    assert set(inst.capacity) == {"gpu", "power_w"}
    res = cpsat.solve(inst, TEST_PARAMS)
    if res.schedule.is_complete:
        assert M.capacity_violations(res.schedule) == 0
    g = greedy.schedule(inst)
    assert M.capacity_violations(g) == 0
    if res.status == "OPTIMAL" and g.is_complete:
        assert res.objective_g <= M.carbon_g(g, inst.ci) + 1e-6 * len(inst.jobs)
