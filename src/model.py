"""Problem data: jobs, instances and schedules.

Conventions
-----------
* Time is an integer slot index. One slot lasts ``Instance.slot_minutes``.
* A job may start at any slot ``s`` with ``release <= s <= deadline - duration``.
  It then occupies slots ``s .. s + duration - 1`` and finishes at
  ``s + duration``. The deadline is the first slot the job may no longer occupy.
* Jobs are non-preemptive and have a fixed duration and a constant power draw.
* ``resources`` maps a resource name to an integer demand (e.g. accelerator
  count). ``Instance.capacity`` maps the same names to integer capacities.
* ``Instance.occupied`` (optional) is the part of the capacity that is already taken in
  each slot by jobs outside the instance: the running jobs of an online scheduler.
* ``ci`` is the carbon intensity per slot in gCO2/kWh. Carbon of a job run is
  ``power_kw * slot_hours * sum(ci[s : s + duration])`` grams.

This module has no I/O and imports only the standard library.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property


@dataclass(frozen=True)
class Job:
    id: str
    release: int
    duration: int
    deadline: int
    power_kw: float
    resources: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.duration < 1:
            raise ValueError(f"job {self.id}: duration must be >= 1 slot")
        if self.release < 0:
            raise ValueError(f"job {self.id}: release must be >= 0")
        if self.deadline < self.release + self.duration:
            raise ValueError(f"job {self.id}: deadline < release + duration")
        if not (self.power_kw >= 0 and math.isfinite(self.power_kw)):
            raise ValueError(f"job {self.id}: power_kw must be finite and >= 0")
        for name, qty in self.resources.items():
            if not isinstance(qty, int) or qty < 0:
                raise ValueError(f"job {self.id}: demand for {name!r} must be an int >= 0")
        object.__setattr__(self, "resources", dict(self.resources))

    @property
    def latest_start(self) -> int:
        return self.deadline - self.duration

    @property
    def slack_slots(self) -> int:
        return self.deadline - self.release - self.duration


@dataclass(frozen=True)
class Instance:
    jobs: tuple[Job, ...]
    ci: tuple[float, ...]
    slot_minutes: int
    capacity: Mapping[str, int]
    occupied: Mapping[str, tuple[int, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "jobs", tuple(self.jobs))
        object.__setattr__(self, "ci", tuple(float(v) for v in self.ci))
        object.__setattr__(self, "capacity", dict(self.capacity))
        if self.slot_minutes <= 0:
            raise ValueError("slot_minutes must be > 0")
        if not all(math.isfinite(v) and v >= 0 for v in self.ci):
            raise ValueError("ci values must be finite and >= 0")
        for name, cap in self.capacity.items():
            if not isinstance(cap, int) or cap < 0:
                raise ValueError(f"capacity for {name!r} must be an int >= 0")
        object.__setattr__(self, "occupied", {k: tuple(v) for k, v in self.occupied.items()})
        for name, row in self.occupied.items():
            if len(row) != self.horizon or not all(0 <= q <= self.capacity[name] for q in row):
                raise ValueError(f"occupied {name!r}: needs one value in 0..capacity per slot")
        ids = [j.id for j in self.jobs]
        if len(set(ids)) != len(ids):
            raise ValueError("job ids must be unique")
        for job in self.jobs:
            if job.deadline > self.horizon:
                raise ValueError(f"job {job.id}: deadline {job.deadline} > horizon {self.horizon}")
            unknown = set(job.resources) - set(self.capacity)
            if unknown:
                raise ValueError(f"job {job.id}: no capacity defined for {sorted(unknown)}")

    @property
    def horizon(self) -> int:
        return len(self.ci)

    @property
    def slot_hours(self) -> float:
        return self.slot_minutes / 60.0

    @cached_property
    def job_by_id(self) -> dict[str, Job]:
        return {j.id: j for j in self.jobs}

    @cached_property
    def _prefix(self) -> tuple[float, ...]:
        out = [0.0]
        for v in self.ci:
            out.append(out[-1] + v)
        return tuple(out)

    def window_ci_sum(self, start: int, duration: int) -> float:
        """Sum of ``ci[start : start + duration]`` (the instance's own CI)."""
        return self._prefix[start + duration] - self._prefix[start]

    def job_carbon_g(self, job: Job, start: int, ci: Sequence[float] | None = None) -> float:
        """Grams CO2 of running ``job`` from ``start`` on ``ci`` (default: own CI)."""
        if ci is None:
            window = self.window_ci_sum(start, job.duration)
        else:
            if start + job.duration > len(ci):
                raise ValueError(f"job {job.id}: ci too short to score start {start}")
            window = math.fsum(ci[start : start + job.duration])
        return job.power_kw * self.slot_hours * window


@dataclass(frozen=True)
class Schedule:
    """Start slot per placed job, plus the jobs a method could not place.

    ``unscheduled`` jobs are reported as infeasible for that method. A placed
    job whose start is after its latest start is late (a deadline violation);
    only the ASAP scheduler and the ASAP baseline can produce those.
    """

    method: str
    instance: Instance
    starts: Mapping[str, int]
    unscheduled: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "starts", dict(self.starts))
        object.__setattr__(self, "unscheduled", tuple(self.unscheduled))
        placed, missing = set(self.starts), set(self.unscheduled)
        every = set(self.instance.job_by_id)
        if placed & missing:
            raise ValueError("a job is both placed and unscheduled")
        if placed | missing != every:
            raise ValueError("schedule must account for every job exactly once")

    @property
    def is_complete(self) -> bool:
        return not self.unscheduled

    def late_jobs(self) -> tuple[str, ...]:
        jobs = self.instance.job_by_id
        return tuple(sorted(i for i, s in self.starts.items() if s > jobs[i].latest_start))

    def early_jobs(self) -> tuple[str, ...]:
        jobs = self.instance.job_by_id
        return tuple(sorted(i for i, s in self.starts.items() if s < jobs[i].release))
