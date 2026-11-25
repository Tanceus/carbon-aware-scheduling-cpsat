"""Carbon-unaware ASAP list scheduler.

Jobs are taken in release order (ties: job id). Each job starts at its release
slot if every resource has room, otherwise at the next slot where it fits. If
that pushes the job past its deadline it is still placed and recorded as late
(``Schedule.late_jobs()``; counted by ``metrics.deadline_violations``). If the
job cannot fit anywhere before the end of the CI horizon it is marked
unscheduled.
"""

from __future__ import annotations

from src.capacity import Usage
from src.model import Instance, Schedule

METHOD = "asap"


def schedule(instance: Instance) -> Schedule:
    usage = Usage(instance)
    starts: dict[str, int] = {}
    unscheduled: list[str] = []
    for job in sorted(instance.jobs, key=lambda j: (j.release, j.id)):
        placed = False
        for s in range(job.release, instance.horizon - job.duration + 1):
            if usage.fits(job, s):
                usage.place(job, s)
                starts[job.id] = s
                placed = True
                break
        if not placed:
            unscheduled.append(job.id)
    return Schedule(METHOD, instance, starts, tuple(unscheduled))
