"""Build the job pool from the fetched cluster trace and compare it with the synthetic jobs.

    python scripts/fetch_trace.py      # once: downloads the three tables
    python scripts/extract_trace.py

Writes:
* ``data/raw/alibaba_gpu_2020/jobs.csv`` (gitignored): the job pool;
* ``results/trace_workload.json``: jobs removed by each filter, checks, and trace against
  synthetic distributions; ``results/fig_trace_workload.pdf``: the same as a figure.

No scheduler runs here. Rules: ``trace`` in experiments/config.yaml, explained in
docs/workloads.md.
"""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402
import fetch_trace  # noqa: E402
import plots  # noqa: E402

from src import jobs as J  # noqa: E402
from src import seeds  # noqa: E402
from src import trace as T  # noqa: E402

QUANTILES = (0.05, 0.25, 0.5, 0.75, 0.95, 0.99)
OUT = common.RESULTS / "trace_workload.json"


def describe(values) -> dict:
    x = np.asarray(values, dtype=float)
    return {
        "mean": math.fsum(x) / x.size,
        **{f"p{round(q * 100)}": float(np.quantile(x, q)) for q in QUANTILES},
        "min": float(x.min()),
        "max": float(x.max()),
    }


def cdf(values, grid) -> list[float]:
    x = np.sort(np.asarray(values, dtype=float))
    return [float(v) for v in np.searchsorted(x, np.asarray(grid, dtype=float), side="right") / x.size]


def workload(durations, gpus, releases) -> dict:
    """Distributions of one job set: slots, GPUs, GPU-hours, release hour."""
    d, g = np.asarray(durations, dtype=float), np.asarray(gpus, dtype=float)
    work = d * g
    top = np.sort(work)[::-1][: max(1, work.size // 100)]
    hours = np.bincount(np.asarray(releases) // 2 % 24, minlength=24) / work.size
    return {
        "jobs": int(work.size),
        "duration_slots": describe(d),
        "gpus": describe(g),
        "gpu_hours": describe(work / 2),
        "share_one_slot": float((d == 1).mean()),
        "share_below_one_gpu": float((g < 1).mean()),
        "share_one_gpu": float((g == 1).mean()),
        "share_above_one_gpu": float((g > 1).mean()),
        "share_longer_than_synthetic_max": float((d > J.WorkloadSpec(0, 0).duration_slots[1]).mean()),
        "work_share_of_largest_1pct": math.fsum(top) / math.fsum(work),
        "release_share_by_hour": [float(h) for h in hours],
        "duration_cdf": cdf(d, plots.TRACE_DURATION_GRID),
        "gpu_cdf": cdf(g, plots.TRACE_GPU_GRID),
    }


def instance_checks(cfg: dict, section: str) -> list[dict]:
    """Structure of the instances a crossover section uses; nothing is scheduled.
    Capacity follows the contention target but never drops below the largest job."""
    sec, base = cfg[section], cfg["seeds"]["base"]
    out = []
    for n in sec["jobs"]:
        sets = [
            XB.make_jobs(sec, n, 0.0, seeds.derive_seed(base, section, "jobs", n, i))
            for i in range(sec["n_instances"])
        ]
        row = {"n_jobs": n, "instances": len(sets), "jobs_above_capacity": 0, "realised_contention_mean": {}}
        for label, target in sec["contention"].items():
            caps = [J.capacity_for_contention(s, target) for s in sets]
            row["jobs_above_capacity"] += sum(
                j.resources["gpu"] > c["gpu"] for s, c in zip(sets, caps, strict=True) for j in s
            )
            row["realised_contention_mean"][label] = common.mean(
                J.realised_contention(s, c)["gpu"] for s, c in zip(sets, caps, strict=True)
            )
        row["largest_job_share_of_peak_mean"] = common.mean(
            max(j.resources["gpu"] for j in s) / J.asap_peak_demand(s)["gpu"] for s in sets
        )
        out.append(row)
    return out


def main() -> int:
    cfg = common.load_config()
    rules = T.TraceRules(**cfg["trace"]["rules"])
    for name, (size, digest) in fetch_trace.FILES.items():
        if not fetch_trace.matches(common.TRACE_DIR / name, size, digest):
            raise SystemExit(f"{name}: missing or different; run python scripts/fetch_trace.py")
    t0 = time.perf_counter()
    pool, steps = T.extract(common.TRACE_DIR, rules)
    T.write_pool(common.TRACE_POOL, pool)
    print(f"{len(pool)} jobs -> {common.TRACE_POOL} ({time.perf_counter() - t0:.0f}s)", flush=True)

    slot_s = rules.slot_minutes * 60
    duration = np.ceil(pool.run_s / slot_s).astype(int)
    release = np.ceil(pool.submit_s / slot_s).astype(int)
    cmp_cfg = cfg["trace"]["comparison"]
    spec = J.WorkloadSpec(n_jobs=cmp_cfg["synthetic_jobs"], slack_ratio=0)
    synthetic = [
        j
        for i in range(cmp_cfg["synthetic_instances"])
        for j in J.generate_jobs(spec, seeds.derive_seed(cfg["seeds"]["base"], "trace_comparison", i))
    ]
    requested = pool.gpu_pct.to_numpy(float) / 100 * pool.run_s.to_numpy(float)
    per_day = pool.groupby("day").size()
    result = {
        "experiment": "trace_workload",
        "description": "job pool from the Alibaba GPU cluster trace 2020; see docs/workloads.md",
        "source": {
            "url": fetch_trace.BASE,
            "files": {k: {"bytes": b, "sha256": h} for k, (b, h) in fetch_trace.FILES.items()},
        },
        "pool": {"file": common.TRACE_POOL.name, "sha256": common.sha256_file(common.TRACE_POOL)},
        "rules": rules.as_dict(),
        "filters": steps,
        "checks": {
            "min_run_s": int(pool.run_s.min()),
            "max_run_s": int(pool.run_s.max()),
            "min_gpu_pct": int(pool.gpu_pct.min()),
            "negative_or_zero_durations": int((pool.run_s <= 0).sum()),
            "days": len(per_day),
            "jobs_per_day": {
                "min": int(per_day.min()),
                "median": float(per_day.median()),
                "max": int(per_day.max()),
            },
            # The model holds a job's whole GPU request for its whole rounded run time.
            "gpu_time_of_instances_over_request": math.fsum(pool.gpu_s_used) / math.fsum(requested),
            "gpu_time_rounded_over_exact": math.fsum(duration * slot_s * pool.gpu_pct)
            / math.fsum(requested * 100),
            "waiting_s": describe(pool.wait_s),
        },
        "trace": workload(duration, pool.gpu_pct / 100, release),
        "synthetic": workload(
            [j.duration for j in synthetic],
            [j.resources["gpu"] for j in synthetic],
            [j.release for j in synthetic],
        ),
        "grids": {"duration_slots": plots.TRACE_DURATION_GRID, "gpus": plots.TRACE_GPU_GRID},
        "instances": {s: instance_checks(cfg, s) for s in ("exp_b_trace", "exp_b")},
        "code_sha256": common.code_fingerprint(),
    }
    common.write_json(OUT, result)
    print(f"wrote {OUT}")
    for f in plots.trace_workload_figure(OUT, common.RESULTS):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
