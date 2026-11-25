"""Every CP-SAT setting used in this repository, in one place.

Determinism: one search worker, a fixed random seed and a *deterministic* time
limit (CP-SAT's work counter, not wall clock). Under these settings the same
instance and the same parameters give the same schedule and objective on any
machine running the same OR-Tools version. No wall-clock limit is set.

Objective scale: per-job, per-start carbon costs are converted to integers as
``round(COST_SCALE * grams)``, so the objective unit is milligrams of CO2.
The rounding error is at most 0.5 mg per job, i.e. at most
``0.5 * n_jobs / COST_SCALE`` grams for a whole schedule.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

COST_SCALE = 1000


@dataclass(frozen=True)
class SolverParams:
    num_workers: int = 1
    random_seed: int = 0
    max_deterministic_time: float = 30.0
    log_search_progress: bool = False
    # Model option, not a solver option: add the redundant time-indexed
    # capacity rows next to AddCumulative (see cpsat.py). They do not change
    # the feasible set or the optimum; they tighten the LP relaxation.
    time_indexed_capacity_rows: bool = True

    @classmethod
    def from_config(cls, cfg: dict) -> SolverParams:
        return cls(**{k: v for k, v in cfg.items() if k in cls.__dataclass_fields__})

    def apply(self, solver) -> None:  # solver: ortools CpSolver
        p = solver.parameters
        p.num_workers = self.num_workers
        p.random_seed = self.random_seed
        p.max_deterministic_time = self.max_deterministic_time
        p.log_search_progress = self.log_search_progress

    def as_dict(self) -> dict:
        out = asdict(self)
        out["cost_scale"] = COST_SCALE
        return out


DEFAULT_PARAMS = SolverParams()
