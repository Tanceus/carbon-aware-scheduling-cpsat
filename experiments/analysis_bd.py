"""Secondary analyses of the recorded Experiment B and D results. No solver runs.

    python experiments/analysis_bd.py

Specification: docs/preregistration.md, section 1. Settings: ``analysis_bd`` in config.yaml.

* ``results/payoff.json``: grams CP-SAT saves over greedy against the grams its own
  computation emits, per cell. Solver carbon = wall time x assumed watts per core x mean
  carbon intensity of the window. The solver is single-threaded, so wall time bounds its
  CPU time from above. This file depends on recorded wall times, so a rerun of the
  experiments changes it.
* ``results/crossover_tests.json``: one-sided sign-flip test per cell, Holm-adjusted within
  each result file, next to the unadjusted crossover counts. Deterministic.
"""

from __future__ import annotations

import json
import math

import common

SOURCES = (  # results file, config section
    ("exp_b_crossover", "exp_b"),
    ("exp_b_crossover_summer", "exp_b"),
    ("exp_d_scale", "exp_d"),
    ("exp_d_scale_warm", "exp_d"),
)
JOULES_PER_KWH = 3.6e6
CLASSES = ("pays", "unclear", "does not pay", "no data")


def load(name: str) -> dict:
    return json.loads((common.RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def cell_rows(res: dict, cell: dict) -> list[dict]:
    key = ("n_jobs", "contention", "slack")
    return [r for r in res["instances"] if all(r[k] == cell[k] for k in key)]


def solver_grams(wall_s: float, watts: float, mean_ci: float) -> float:
    return wall_s / JOULES_PER_KWH * watts * mean_ci


def classify(net: dict) -> str:
    if net["lo"] is None:
        return "no data"
    if net["lo"] > 0:
        return "pays"
    return "does not pay" if net["hi"] < 0 else "unclear"


def payoff_cell(rows: list[dict], watts: float, mean_ci: float, seed: int, resamples: int) -> dict:
    paired = [r for r in rows if r["gap_pct"] is not None]
    saved = [r["greedy"]["carbon_g"] - r["cpsat"]["carbon_g"] for r in paired]
    cost = [solver_grams(r["cpsat"]["wall_s"], watts, mean_ci) for r in paired]
    net = common.bootstrap_mean_ci([s - c for s, c in zip(saved, cost, strict=True)], seed, resamples)
    total_saved, total_cost = math.fsum(saved), math.fsum(cost)
    return {
        "n_instances": len(rows),
        "n_paired": len(paired),
        "wall_s": common.quantiles([r["cpsat"]["wall_s"] for r in rows]),
        "saved_g_mean": common.mean(saved),
        "solver_g_mean": common.mean(cost),
        "net_g": net,
        "class": classify(net),
        "saved_g_total": total_saved,
        "solver_g_total": total_cost,
        # Core power at which the solver would emit exactly what it saved.
        "break_even_watts": watts * total_saved / total_cost if total_saved > 0 else None,
    }


def payoff(cfg: dict, name: str, section: str, res: dict, mean_ci: float) -> dict:
    an = cfg["analysis_bd"]
    cells = []
    for c in res["cells"]:
        seed = common.seeds_bootstrap(cfg, "payoff", name, c["n_jobs"], c["contention"], c["slack"])
        cells.append(
            {
                **{k: c[k] for k in ("n_jobs", "contention", "slack", "crossover")},
                "gap_pct": {k: c["gap_pct"][k] for k in ("n", "mean", "lo", "hi")},
                **payoff_cell(
                    cell_rows(res, c), an["watts_per_core"], mean_ci, seed, an["bootstrap_resamples"]
                ),
            }
        )
    counts = {k: sum(1 for c in cells if c["class"] == k) for k in CLASSES}
    return {
        "source": f"{name}.json",
        "source_code_sha256": res["git"]["code_sha256"],
        "window": res["window"],
        "warm_start": bool(res.get("warm_start")),
        "workers": res["run"]["workers"],
        "window_mean_ci": mean_ci,
        "class_counts": counts,
        "class_counts_crossover_cells": {
            k: sum(1 for c in cells if c["class"] == k and c["crossover"]) for k in CLASSES
        },
        "saved_g_total": math.fsum(c["saved_g_total"] for c in cells),
        "solver_g_total": math.fsum(c["solver_g_total"] for c in cells),
        "cells": cells,
    }


def crossover_tests(cfg: dict, name: str, section: str, res: dict) -> dict:
    an, alpha = cfg["analysis_bd"], cfg["analysis_bd"]["alpha"]
    cells = []
    for c in res["cells"]:
        gaps = [r["gap_pct"] for r in cell_rows(res, c) if r["gap_pct"] is not None]
        seed = common.seeds_bootstrap(cfg, "sign_flip", name, c["n_jobs"], c["contention"], c["slack"])
        in_family = len(gaps) >= 2  # fewer have no CI and cannot be a crossover
        cells.append(
            {
                **{k: c[k] for k in ("n_jobs", "contention", "slack", "crossover")},
                "n_paired": len(gaps),
                "n_nonzero": sum(1 for g in gaps if g != 0),
                "p": common.sign_flip_p(gaps, seed, an["exact_max_nonzero"], an["sign_flip_draws"])
                if in_family
                else None,
            }
        )
    family = [c for c in cells if c["p"] is not None]
    for c, adjusted in zip(family, common.holm([c["p"] for c in family]), strict=True):
        c["p_holm"] = adjusted
    counts = {}
    for k in res["config"][section]["crossover_min_paired"]:
        x = [c for c in family if c["crossover"] and c["n_paired"] >= k]
        counts[str(k)] = {
            "crossover": len(x),
            "p_unadjusted": sum(1 for c in x if c["p"] <= alpha),
            "p_holm": sum(1 for c in x if c["p_holm"] <= alpha),
        }
    return {
        "source": f"{name}.json",
        "source_code_sha256": res["git"]["code_sha256"],
        "window": res["window"],
        "warm_start": bool(res.get("warm_start")),
        "family_size": len(family),
        "counts_by_min_paired": counts,
        "cells": cells,
    }


def main() -> int:
    cfg = common.load_config()
    e = load("exp_e_sensitivity")
    data_sha = {d["window"]: d["sha256"] for d in e["datasets"]}
    pay, tests = {}, {}
    for name, section in SOURCES:
        res = load(name)
        window = res["window"]
        if res["dataset"]["sha256"] != data_sha[window]:
            raise SystemExit(f"{name}: not the data file whose window mean Experiment E recorded")
        pay[name] = payoff(cfg, name, section, res, e["window_mean_ci"][window])
        tests[name] = crossover_tests(cfg, name, section, res)
        for k, v in tests[name]["counts_by_min_paired"].items():
            if v["crossover"] != sum(c["crossover_by_min_paired"][k] for c in res["cells"]):
                raise SystemExit(f"{name}: unadjusted count differs from the recorded crossover count")
    spec = "docs/preregistration.md, section 1"
    an = cfg["analysis_bd"]
    for fname, spec_part, results in (
        ("payoff.json", "1a", {"watts_per_core_assumed": an["watts_per_core"], "runs": pay}),
        ("crossover_tests.json", "1b", {"alpha_one_sided": an["alpha"], "runs": tests}),
    ):
        common.write_json(
            common.RESULTS / fname,
            {
                "analysis": f"{spec}{spec_part[1]}",
                "config": {"analysis_bd": an, "seeds": cfg["seeds"]},
                **results,
            },
        )
        print(f"wrote {common.RESULTS / fname}")

    import plots

    for f in plots.payoff_figure(common.RESULTS / "payoff.json", common.RESULTS):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
