"""Experiment E: stylized greener-grid sensitivity. Not a forecast.

One command:  python experiments/exp_sensitivity.py [--workers K]
Writes:       results/exp_e_sensitivity.json, results/fig_e_sensitivity.pdf

Design (experiments/config.yaml, section exp_e):
* For each window, the CI series is rescaled around the window mean ``m`` of
  its actual series (valid slots only): ``ci' = m + f * (ci - m)``. ``f = 1``
  is the observed data; a smaller ``f`` keeps the mean and shrinks the
  variation. This is a stylized sensitivity on one trace, not a model of a
  future grid (a greener grid would also lower the mean and change the shape).
* Oracle CI: every method schedules on the rescaled series and is scored on it.
* Instances: ``n_jobs`` jobs, contention x slack cells, N per window. Instance i
  has the same jobs, CI start slot and capacity at every factor (common random
  numbers); only the scaling changes.
* Methods: CP-SAT, greedy, ASAP. Reported per cell and factor: savings vs ASAP
  (% and kg), the CP-SAT vs greedy gap, CP-SAT status, and how many CP-SAT and
  greedy schedules are identical to their ``f = 1`` schedule. The rescaling is
  affine with a positive factor, so it cannot change which schedule is
  cheapest (up to cost rounding and ties); it changes how much is saved.
* Savings vs ASAP are reported only where ASAP met every deadline in the cell.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402

from src import jobs as J  # noqa: E402
from src import metrics as M  # noqa: E402
from src import seeds  # noqa: E402
from src.scheduler import asap, cpsat, greedy  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

OUT_JSON = common.RESULTS / "exp_e_sensitivity.json"
_STATE: dict = {}


def window_mean(series) -> float:
    vals = [v for v, ok in zip(series.actual, series.valid, strict=True) if ok and not math.isnan(v)]
    return math.fsum(vals) / len(vals)


def rescale(values, mean: float, factor: float) -> tuple[float, ...]:
    """``mean + factor * (v - mean)`` per slot (NaN stays NaN)."""
    return tuple(v if math.isnan(v) else mean + factor * (v - mean) for v in values)


def _init_worker(cfg: dict) -> None:
    _STATE["cfg"] = cfg
    _STATE["series"] = {w: common.load_window(cfg, w) for w in cfg["exp_e"]["windows"]}
    _STATE["mean"] = {w: window_mean(s) for w, s in _STATE["series"].items()}
    _STATE["params"] = SolverParams.from_config(cfg["solver"])


def run_task(task: tuple) -> dict:
    window, c_label, c_val, s_label, s_val, i = task
    cfg, params = _STATE["cfg"], _STATE["params"]
    ee, base = cfg["exp_e"], cfg["seeds"]["base"]
    series, m = _STATE["series"][window], _STATE["mean"][window]

    jobs_seed = seeds.derive_seed(base, "exp_e", "jobs", window, i)
    offset_seed = seeds.derive_seed(base, "exp_e", "offset", window, i)
    h_max = max(
        J.required_horizon(
            J.generate_jobs(J.WorkloadSpec(n_jobs=ee["n_jobs"], slack_ratio=s), jobs_seed), ee["tail_slots"]
        )
        for s in ee["slack"].values()
    )
    ok = series.valid_starts(h_max, (ee["ci_mode"], "oracle"))
    offset = ok[seeds.rand_int(seeds.rng(offset_seed), 0, len(ok) - 1)]
    job_set = J.generate_jobs(J.WorkloadSpec(n_jobs=ee["n_jobs"], slack_ratio=s_val), jobs_seed)
    horizon = J.required_horizon(job_set, ee["tail_slots"])
    raw = series.actual[offset : offset + horizon]

    rec = {
        "key": f"{window}|{c_label}|{s_label}|{i}",
        "window": window,
        "contention": c_label,
        "slack": s_label,
        "i": i,
        "jobs_seed": jobs_seed,
        "offset_slot": offset,
        "start_utc": series.slot_time(offset).strftime("%Y-%m-%dT%H:%MZ"),
        "window_mean_ci": m,
        "factors": {},
    }
    ref = {}
    for f in ee["factors"]:
        ci = rescale(raw, m, f)
        inst = J.build_instance(job_set, ci, c_val, cfg["data"]["slot_minutes"])
        a = asap.schedule(inst)
        g = greedy.schedule(inst)
        res = cpsat.solve(inst, params)
        c = res.schedule
        a_c = M.carbon_g(a, ci) if a.is_complete else None
        g_c = M.carbon_g(g, ci) if g.is_complete else None
        c_c = M.carbon_g(c, ci) if c.is_complete else None
        if f == ee["factors"][0]:
            ref = {"cpsat": dict(c.starts), "greedy": dict(g.starts)}
        rec["factors"][str(f)] = {
            "capacity": inst.capacity["gpu"],
            "asap": {"carbon_g": a_c, "late": M.deadline_violations(a), "unscheduled": M.infeasible_count(a)},
            "greedy": {
                "carbon_g": g_c,
                "unscheduled": M.infeasible_count(g),
                "same_as_ref": g.starts == ref["greedy"],
            },
            "cpsat": {
                "status": res.status,
                "det_time": res.deterministic_time,
                "carbon_g": c_c,
                "same_as_ref": c.starts == ref["cpsat"],
            },
            "savings_pct": {
                "cpsat": None if a_c is None or c_c is None else (a_c - c_c) / a_c * 100.0,
                "greedy": None if a_c is None or g_c is None else (a_c - g_c) / a_c * 100.0,
            },
            "saving_kg": {
                "cpsat": None if a_c is None or c_c is None else (a_c - c_c) / 1000.0,
                "greedy": None if a_c is None or g_c is None else (a_c - g_c) / 1000.0,
            },
            "gap_pct": None if g_c is None or c_c is None else (g_c - c_c) / g_c * 100.0,
        }
    return rec


def summarise(cfg: dict, recs: list[dict]) -> list[dict]:
    ee = cfg["exp_e"]
    rs_n = ee["bootstrap_resamples"]
    cells = []
    for window in ee["windows"]:
        for cl, cv in ee["contention"].items():
            for sl, sv in ee["slack"].items():
                rs = [r for r in recs if r["window"] == window and r["contention"] == cl and r["slack"] == sl]
                for f in ee["factors"]:
                    xs = [r["factors"][str(f)] for r in rs]
                    asap_late = sum(1 for x in xs if x["asap"]["late"] > 0)

                    def boot(vals, *keys, window=window, cl=cl, sl=sl, f=f):
                        seed = common.seeds_bootstrap(cfg, "exp_e", window, cl, sl, f, *keys)
                        return common.bootstrap_mean_ci([v for v in vals if v is not None], seed, rs_n)

                    status: dict[str, int] = {}
                    for x in xs:
                        status[x["cpsat"]["status"]] = status.get(x["cpsat"]["status"], 0) + 1
                    cells.append(
                        {
                            "window": window,
                            "contention": cl,
                            "contention_target": cv,
                            "slack": sl,
                            "slack_ratio": sv,
                            "factor": f,
                            "n_instances": len(xs),
                            "asap_instances_with_late": asap_late,
                            "savings_reported": asap_late == 0,
                            "savings_pct": {
                                m: boot([x["savings_pct"][m] for x in xs], "savings", m)
                                for m in ("cpsat", "greedy")
                            },
                            "saving_kg": {
                                m: boot([x["saving_kg"][m] for x in xs], "kg", m) for m in ("cpsat", "greedy")
                            },
                            "gap_pct": boot([x["gap_pct"] for x in xs], "gap"),
                            "cpsat_status_counts": dict(sorted(status.items())),
                            "cpsat_same_as_factor1": sum(1 for x in xs if x["cpsat"]["same_as_ref"]),
                            "greedy_same_as_factor1": sum(1 for x in xs if x["greedy"]["same_as_ref"]),
                        }
                    )
    return cells


def main() -> int:
    ap = argparse.ArgumentParser(description="Experiment E (greener-grid sensitivity, stylized)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, help="instances per cell (smoke runs only)")
    ap.add_argument("--out", default=str(OUT_JSON))
    ap.add_argument("--figures-only", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)

    if not args.figures_only:
        cfg = common.load_config()
        ee = cfg["exp_e"]
        if ee["factors"][0] != 1.0:
            raise SystemExit("exp_e.factors must start with 1.0 (the observed data)")
        n_inst = args.limit or ee["n_instances"]
        prov = common.provenance_multi(cfg, ee["windows"])
        tasks = [
            (w, cl, cv, sl, sv, i)
            for w in ee["windows"]
            for cl, cv in ee["contention"].items()
            for sl, sv in ee["slack"].items()
            for i in range(n_inst)
        ]
        print(
            f"exp_e: {len(tasks)} instances x {len(ee['factors'])} factors, {args.workers} workers",
            flush=True,
        )
        t0 = time.perf_counter()
        with Pool(args.workers, initializer=_init_worker, initargs=(cfg,)) as pool:
            recs = pool.map(run_task, tasks, chunksize=1)
        print(f"  done in {time.perf_counter() - t0:.0f}s", flush=True)
        means = {w: window_mean(common.load_window(cfg, w)) for w in ee["windows"]}
        result = {
            "experiment": "E_sensitivity",
            "description": (
                "stylized sensitivity, not a forecast: ci' = mean + factor * (ci - mean) per window; "
                "savings % = (ASAP - method) / ASAP * 100; gap % = (greedy - cpsat) / greedy * 100"
            ),
            **prov,
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {"exp_e": ee, "solver": cfg["solver"], "seeds": cfg["seeds"]},
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "workload_defaults": J.WorkloadSpec(n_jobs=0, slack_ratio=0).as_dict(),
            "window_mean_ci": means,
            "run": {"workers": args.workers, "smoke": bool(args.limit), "os": sys.platform},
            "cells": summarise(cfg, recs),
            "instances": recs,
        }
        common.write_json(out, result)
        print(f"wrote {out}")

    import plots

    for f in plots.exp_e_figures(out, out.parent):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
