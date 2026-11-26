"""Seeded synthetic workload generator.

The workloads are synthetic, not a real trace. Distributions and their
rationale are documented in ``docs/workloads.md``.

Two experiment knobs are set exactly by construction:

* slack ratio ``(deadline - release - duration) / duration``: every job gets
  ``floor(slack_ratio * duration)`` slack slots;
* contention ``peak ASAP demand / capacity``: capacity is set from the peak
  per-slot demand that results if every job starts at its release with no
  capacity limit (``capacity_for_contention``). Capacity is rounded up to an
  integer and never set below the largest single-job demand, so the realised
  contention can be lower than the target; it is reported by
  ``realised_contention``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from src import seeds
from src.model import Instance, Job


@dataclass(frozen=True)
class WorkloadSpec:
    n_jobs: int
    slack_ratio: float
    duration_slots: tuple[int, int] = (1, 16)
    release_window_slots: int = 48
    demand_choices: tuple[int, ...] = (1, 2, 4, 8)
    demand_weights: tuple[float, ...] = (0.4, 0.3, 0.2, 0.1)
    kw_per_unit: tuple[float, float] = (0.3, 0.7)
    resource: str = "gpu"

    def as_dict(self) -> dict:
        return asdict(self)


def generate_jobs(spec: WorkloadSpec, seed: int) -> tuple[Job, ...]:
    if spec.n_jobs < 0 or spec.slack_ratio < 0:
        raise ValueError("n_jobs and slack_ratio must be >= 0")
    r = seeds.rng(seed)
    dmin, dmax = spec.duration_slots
    jobs = []
    for i in range(spec.n_jobs):
        duration = seeds.rand_int(r, dmin, dmax)
        release = seeds.rand_int(r, 0, spec.release_window_slots - 1)
        demand = seeds.rand_choice(r, spec.demand_choices, spec.demand_weights)
        kw = round(demand * seeds.rand_uniform(r, *spec.kw_per_unit), 2)
        slack = math.floor(spec.slack_ratio * duration + 1e-9)
        jobs.append(
            Job(
                id=f"j{i}",
                release=release,
                duration=duration,
                deadline=release + duration + slack,
                power_kw=kw,
                resources={spec.resource: demand},
            )
        )
    return tuple(jobs)


@dataclass(frozen=True)
class JobClass:
    """One class of the job mix. Power = host kW + GPUs x kW per GPU."""

    name: str
    weight: float
    duration_slots: tuple[int, int]
    gpu_choices: tuple[int, ...]
    gpu_weights: tuple[float, ...]
    kw_per_gpu: tuple[float, float]
    kw_host: tuple[float, float]


# Assumed round-number classes (docs/workloads.md); not calibrated to a trace.
DEFAULT_MIX: tuple[JobClass, ...] = (
    JobClass("training", 0.2, (8, 32), (4, 8), (0.6, 0.4), (0.30, 0.40), (0.30, 0.60)),
    JobClass("batch", 0.5, (2, 8), (1, 2), (0.6, 0.4), (0.20, 0.35), (0.10, 0.30)),
    JobClass("etl", 0.3, (1, 4), (0,), (1.0,), (0.0, 0.0), (0.10, 0.30)),
)


@dataclass(frozen=True)
class MixSpec:
    """Job-class mix with two resources: GPU count and power draw (integer watts)."""

    n_jobs: int
    slack_ratio: float
    classes: tuple[JobClass, ...] = DEFAULT_MIX
    release_window_slots: int = 48
    gpu_resource: str = "gpu"
    power_resource: str = "power_w"

    def as_dict(self) -> dict:
        return asdict(self)


def job_class(job: Job) -> str:
    """Class name of a job made by ``generate_mix`` (``"j<i>.<class>"``)."""
    return job.id.split(".", 1)[1] if "." in job.id else ""


def generate_mix(spec: MixSpec, seed: int) -> tuple[Job, ...]:
    """Jobs drawn from ``spec.classes``. Each job demands GPUs (possibly 0) and
    its own power draw in watts, so capacity can bind on either resource."""
    if spec.n_jobs < 0 or spec.slack_ratio < 0:
        raise ValueError("n_jobs and slack_ratio must be >= 0")
    r = seeds.rng(seed)
    names = tuple(c.name for c in spec.classes)
    weights = tuple(c.weight for c in spec.classes)
    by_name = {c.name: c for c in spec.classes}
    jobs = []
    for i in range(spec.n_jobs):
        cls = by_name[seeds.rand_choice(r, names, weights)]
        duration = seeds.rand_int(r, *cls.duration_slots)
        release = seeds.rand_int(r, 0, spec.release_window_slots - 1)
        gpus = seeds.rand_choice(r, cls.gpu_choices, cls.gpu_weights)
        kw = round(seeds.rand_uniform(r, *cls.kw_host) + gpus * seeds.rand_uniform(r, *cls.kw_per_gpu), 2)
        slack = math.floor(spec.slack_ratio * duration + 1e-9)
        jobs.append(
            Job(
                id=f"j{i}.{cls.name}",
                release=release,
                duration=duration,
                deadline=release + duration + slack,
                power_kw=kw,
                resources={spec.gpu_resource: gpus, spec.power_resource: round(kw * 1000)},
            )
        )
    return tuple(jobs)


def required_horizon(jobs: Sequence[Job], tail_slots: int = 0) -> int:
    """Slots of CI needed: latest deadline plus ``tail_slots`` (room for late ASAP runs)."""
    return max((j.deadline for j in jobs), default=0) + tail_slots


def asap_peak_demand(jobs: Sequence[Job]) -> dict[str, int]:
    """Peak per-slot demand per resource if every job starts at its release."""
    horizon = required_horizon(jobs)
    names = sorted({k for j in jobs for k in j.resources})
    peak = {}
    for name in names:
        row = [0] * (horizon + 1)
        for j in jobs:
            q = j.resources.get(name, 0)
            row[j.release] += q
            row[j.release + j.duration] -= q
        running, best = 0, 0
        for v in row:
            running += v
            best = max(best, running)
        peak[name] = best
    return peak


def capacity_for_contention(jobs: Sequence[Job], contention: float) -> dict[str, int]:
    if contention <= 0:
        raise ValueError("contention must be > 0")
    peak = asap_peak_demand(jobs)
    cap = {}
    for name, p in peak.items():
        largest = max(j.resources.get(name, 0) for j in jobs)
        cap[name] = max(math.ceil(p / contention - 1e-9), largest, 1)
    return cap


def realised_contention(jobs: Sequence[Job], capacity: dict[str, int]) -> dict[str, float]:
    peak = asap_peak_demand(jobs)
    return {name: peak[name] / capacity[name] for name in peak}


def build_instance(
    jobs: Sequence[Job],
    ci: Sequence[float],
    contention: float,
    slot_minutes: int = 30,
) -> Instance:
    """Instance whose capacity gives the target contention. ``ci`` must cover
    at least ``required_horizon(jobs)`` slots; its full length is the horizon."""
    return Instance(
        jobs=tuple(jobs),
        ci=tuple(ci),
        slot_minutes=slot_minutes,
        capacity=capacity_for_contention(jobs, contention),
    )
