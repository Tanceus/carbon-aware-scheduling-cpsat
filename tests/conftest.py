"""Shared random-instance factory for the tests (stdlib RNG, fixed seeds)."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import jobs as J  # noqa: E402
from src.model import Instance  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

# Small instances solve to optimality well inside this budget.
TEST_PARAMS = SolverParams(max_deterministic_time=10.0)


def random_ci(r: random.Random, n: int) -> list[float]:
    """Integer CI with a daily-ish wave plus noise, gCO2/kWh."""
    base = r.randint(80, 250)
    amp = r.randint(10, 120)
    return [max(5, base + int(amp * ((t % 48) - 24) ** 2 / 576) + r.randint(-25, 25)) for t in range(n)]


def random_instance(seed: int, *, contention: float | None = None, n_range=(2, 12)) -> Instance:
    """Random small instance. If ``contention <= 1`` the all-at-release schedule
    fits capacity, so the instance is feasible by construction."""
    r = random.Random(seed)
    spec = J.WorkloadSpec(
        n_jobs=r.randint(*n_range),
        slack_ratio=r.choice([0.0, 0.25, 0.5, 1.0, 2.0, 3.0]),
        duration_slots=(1, r.randint(2, 8)),
        release_window_slots=r.randint(4, 24),
    )
    jobs = J.generate_jobs(spec, seed)
    if contention is None:
        contention = r.uniform(0.3, 1.6)
    horizon = J.required_horizon(jobs, tail_slots=r.randint(0, 12))
    return J.build_instance(jobs, random_ci(r, horizon), contention)
