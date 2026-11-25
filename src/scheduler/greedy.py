"""Greedy carbon-aware list scheduler.

Jobs are taken in earliest-deadline-first order (ties: earlier release, then
job id). Each job takes the start in ``[release, deadline - duration]`` with the
lowest carbon over its run window among the starts that still fit the
remaining capacity of every resource (ties: earliest start). If no start fits,
the job is marked unscheduled (infeasible for this method). The greedy
scheduler never places a job past its deadline.
"""

from __future__ import annotations

from src.capacity import Usage
from src.model import Instance, Schedule

METHOD = "greedy"


def schedule(instance: Instance) -> Schedule:
    usage = Usage(instance)
    starts: dict[str, int] = {}
    unscheduled: list[str] = []
    order = sorted(instance.jobs, key=lambda j: (j.deadline, j.release, j.id))
    for job in order:
        best_start, best_sum = None, float("inf")
        for s in range(job.release, job.latest_start + 1):
            window = instance.window_ci_sum(s, job.duration)
            if window < best_sum and usage.fits(job, s):
                best_start, best_sum = s, window
        if best_start is None:
            unscheduled.append(job.id)
            continue
        usage.place(job, best_start)
        starts[job.id] = best_start
    return Schedule(METHOD, instance, starts, tuple(unscheduled))
