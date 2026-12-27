"""Per-slot resource usage tracking shared by the list schedulers and metrics."""

from __future__ import annotations

from collections.abc import Mapping

from src.model import Instance, Job


class Usage:
    """Running per-slot usage of every resource in an instance."""

    def __init__(self, instance: Instance) -> None:
        self.instance = instance
        self.capacity = dict(instance.capacity)
        self.used = {r: list(instance.occupied.get(r, [0] * instance.horizon)) for r in self.capacity}

    def fits(self, job: Job, start: int) -> bool:
        if start < 0 or start + job.duration > self.instance.horizon:
            return False
        for name, qty in job.resources.items():
            if qty == 0:
                continue
            limit = self.capacity[name] - qty
            if limit < 0:
                return False
            row = self.used[name]
            for t in range(start, start + job.duration):
                if row[t] > limit:
                    return False
        return True

    def place(self, job: Job, start: int) -> None:
        for name, qty in job.resources.items():
            row = self.used[name]
            for t in range(start, start + job.duration):
                row[t] += qty

    def remove(self, job: Job, start: int) -> None:
        """Undo ``place(job, start)``."""
        for name, qty in job.resources.items():
            row = self.used[name]
            for t in range(start, start + job.duration):
                row[t] -= qty


def usage_profile(instance: Instance, starts: Mapping[str, int]) -> dict[str, list[int]]:
    """Per-slot usage of each resource for the given starts (no capacity check)."""
    used = {r: list(instance.occupied.get(r, [0] * instance.horizon)) for r in instance.capacity}
    for job_id, start in starts.items():
        job = instance.job_by_id[job_id]
        for name, qty in job.resources.items():
            row = used[name]
            for t in range(start, start + job.duration):
                row[t] += qty
    return used
