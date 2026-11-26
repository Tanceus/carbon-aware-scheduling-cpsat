"""Wiesner-style temporal shifting, re-implemented from the paper text.

Source: P. Wiesner, I. Behnke, D. Scheinert, K. Gontarska, L. Thamsen,
"Let's Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon Emissions
in the Cloud", Middleware 2021, section 5.2.1 (scheduling strategies). The
authors' public code was not consulted.

Both strategies schedule every job on its own, on the CI they are given, and,
as in the paper (section 5.3), ignore resource capacity. Capacity violations
are therefore measured afterwards, never prevented.

* ``non_interrupting``: the contiguous window ``[s, s + d)`` inside
  ``[release, deadline)`` with the lowest average CI (equivalently, lowest
  sum); ties: earliest start. Returns a normal ``Schedule``.
* ``interrupting``: the ``d`` individual slots inside ``[release, deadline)``
  with the lowest CI; ties: earlier slot. The job is split across those slots
  with no checkpoint overhead, as in the paper. Returns a ``SlotSchedule``.

Both always place every job and never miss a deadline.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from src.model import Instance, Schedule

METHOD_NI = "wiesner_ni"
METHOD_INT = "wiesner_int"


def non_interrupting(instance: Instance) -> Schedule:
    starts = {}
    for job in instance.jobs:
        best_start, best_sum = job.release, instance.window_ci_sum(job.release, job.duration)
        for s in range(job.release + 1, job.latest_start + 1):
            window = instance.window_ci_sum(s, job.duration)
            if window < best_sum:
                best_start, best_sum = s, window
        starts[job.id] = best_start
    return Schedule(METHOD_NI, instance, starts, ())


@dataclass(frozen=True)
class SlotSchedule:
    """Per job, the slots it runs in (preemptive)."""

    method: str
    instance: Instance
    slots: Mapping[str, tuple[int, ...]]

    def __post_init__(self) -> None:
        object.__setattr__(self, "slots", {k: tuple(sorted(v)) for k, v in self.slots.items()})
        if set(self.slots) != set(self.instance.job_by_id):
            raise ValueError("slot schedule must cover every job exactly once")
        for job_id, ts in self.slots.items():
            job = self.instance.job_by_id[job_id]
            if len(ts) != job.duration or len(set(ts)) != len(ts):
                raise ValueError(f"job {job_id}: needs {job.duration} distinct slots")

    def carbon_g(self, ci: Sequence[float]) -> float:
        inst = self.instance
        return math.fsum(
            inst.job_by_id[j].power_kw * inst.slot_hours * ci[t] for j, ts in self.slots.items() for t in ts
        )

    def usage(self) -> dict[str, list[int]]:
        inst = self.instance
        used = {r: [0] * inst.horizon for r in inst.capacity}
        for job_id, ts in self.slots.items():
            for name, qty in inst.job_by_id[job_id].resources.items():
                row = used[name]
                for t in ts:
                    row[t] += qty
        return used

    def capacity_violations(self) -> int:
        """Number of (resource, slot) pairs where usage exceeds capacity."""
        cap = self.instance.capacity
        return sum(1 for r, row in self.usage().items() for u in row if u > cap[r])

    def deadline_violations(self) -> int:
        jobs = self.instance.job_by_id
        return sum(1 for j, ts in self.slots.items() if ts[-1] >= jobs[j].deadline or ts[0] < jobs[j].release)

    def interruptions(self) -> int:
        """Total pauses: for every job, the number of contiguous runs minus one."""
        return sum(
            sum(1 for a, b in zip(ts, ts[1:], strict=False) if b != a + 1) for ts in self.slots.values()
        )


def interrupting(instance: Instance) -> SlotSchedule:
    slots = {}
    ci = instance.ci
    for job in instance.jobs:
        window = sorted(range(job.release, job.deadline), key=lambda t: (ci[t], t))
        slots[job.id] = tuple(window[: job.duration])
    return SlotSchedule(METHOD_INT, instance, slots)
