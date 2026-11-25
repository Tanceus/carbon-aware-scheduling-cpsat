"""Scoring. Carbon is always computed on the CI passed in (the *actual* CI in
every experiment), never on the CI a method scheduled with."""

from __future__ import annotations

import math
from collections.abc import Sequence

from src.capacity import usage_profile
from src.model import Schedule


class IncompleteScheduleError(ValueError):
    """Savings are undefined when either schedule left jobs unscheduled."""


def carbon_g(schedule: Schedule, ci_actual: Sequence[float]) -> float:
    """Grams CO2 of the placed jobs, scored on ``ci_actual``."""
    inst = schedule.instance
    return math.fsum(inst.job_carbon_g(inst.job_by_id[i], s, ci_actual) for i, s in schedule.starts.items())


def savings_pct(schedule: Schedule, baseline: Schedule, ci_actual: Sequence[float]) -> float:
    """``(baseline - schedule) / baseline * 100``, both scored on ``ci_actual``.

    Not clamped: a negative value means the schedule emitted more than the
    baseline. Both schedules must cover the same jobs, capacity and slot
    length; their instances may carry different CI (e.g. one scheduled on a
    forecast), since both are scored on ``ci_actual``. Raises
    ``IncompleteScheduleError`` unless both schedules placed every job.
    """
    a, b = schedule.instance, baseline.instance
    if a is not b and (a.jobs != b.jobs or a.capacity != b.capacity or a.slot_minutes != b.slot_minutes):
        raise ValueError("schedules cover different jobs, capacity or slot length")
    if not (schedule.is_complete and baseline.is_complete):
        raise IncompleteScheduleError(
            f"{schedule.method}: {len(schedule.unscheduled)} unscheduled, "
            f"{baseline.method}: {len(baseline.unscheduled)} unscheduled"
        )
    base = carbon_g(baseline, ci_actual)
    if base <= 0:
        raise ValueError("baseline carbon must be > 0")
    return (base - carbon_g(schedule, ci_actual)) / base * 100.0


def deadline_violations(schedule: Schedule) -> int:
    """Placed jobs that finish after their deadline."""
    return len(schedule.late_jobs())


def release_violations(schedule: Schedule) -> int:
    """Placed jobs that start before their release (always 0 for this code)."""
    return len(schedule.early_jobs())


def capacity_violations(schedule: Schedule) -> int:
    """Number of (resource, slot) pairs where usage exceeds capacity."""
    inst = schedule.instance
    used = usage_profile(inst, schedule.starts)
    return sum(1 for r, row in used.items() for u in row if u > inst.capacity[r])


def infeasible_count(schedule: Schedule) -> int:
    """Jobs the method could not place."""
    return len(schedule.unscheduled)
