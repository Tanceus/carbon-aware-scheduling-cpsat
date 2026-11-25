"""Counterfactual (carbon-unaware) schedules used as savings baselines.

Which counterfactual is "right" is a modelling assumption, so three are
provided and the study reports savings against each:

* ``asap``: every job starts as early as possible.
* ``latest_start``: every job starts as late as its deadline allows.
* ``random_start``: every job starts at a uniformly random slot in its window.

With ``respect_capacity=True`` (default) each baseline is a list schedule that
respects every resource capacity:
``asap`` is ``src.scheduler.asap`` (may run late, never unscheduled while the
horizon has room); ``latest_start`` takes jobs in order of latest start,
descending, and gives each the latest start that fits; ``random_start`` takes
jobs in a seeded random order and gives each a uniformly random start among
those that fit. Jobs that cannot fit in their window are unscheduled.

With ``respect_capacity=False`` each job gets its start independently
(release, latest start, or uniform in the window) and capacity may be exceeded.
"""

from __future__ import annotations

from src import seeds
from src.capacity import Usage
from src.model import Instance, Schedule
from src.scheduler import asap as asap_scheduler


def asap(instance: Instance, *, respect_capacity: bool = True) -> Schedule:
    if respect_capacity:
        sched = asap_scheduler.schedule(instance)
        return Schedule("baseline_asap", instance, sched.starts, sched.unscheduled)
    return Schedule("baseline_asap_uncapacitated", instance, {j.id: j.release for j in instance.jobs})


def latest_start(instance: Instance, *, respect_capacity: bool = True) -> Schedule:
    if not respect_capacity:
        starts = {j.id: j.latest_start for j in instance.jobs}
        return Schedule("baseline_latest_uncapacitated", instance, starts)
    usage = Usage(instance)
    starts: dict[str, int] = {}
    unscheduled: list[str] = []
    order = sorted(instance.jobs, key=lambda j: (-j.latest_start, j.id))
    for job in order:
        for s in range(job.latest_start, job.release - 1, -1):
            if usage.fits(job, s):
                usage.place(job, s)
                starts[job.id] = s
                break
        else:
            unscheduled.append(job.id)
    return Schedule("baseline_latest", instance, starts, tuple(unscheduled))


def random_start(instance: Instance, seed: int, *, respect_capacity: bool = True) -> Schedule:
    r = seeds.rng(seed)
    if not respect_capacity:
        starts = {
            j.id: seeds.rand_int(r, j.release, j.latest_start)
            for j in sorted(instance.jobs, key=lambda j: j.id)
        }
        return Schedule("baseline_random_uncapacitated", instance, starts)
    usage = Usage(instance)
    starts = {}
    unscheduled: list[str] = []
    order = seeds.shuffled(r, sorted(instance.jobs, key=lambda j: j.id))
    for job in order:
        fitting = [s for s in range(job.release, job.latest_start + 1) if usage.fits(job, s)]
        if not fitting:
            unscheduled.append(job.id)
            continue
        s = seeds.rand_choice(r, fitting)
        usage.place(job, s)
        starts[job.id] = s
    return Schedule("baseline_random", instance, starts, tuple(unscheduled))
