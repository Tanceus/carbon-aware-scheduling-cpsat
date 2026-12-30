"""Shared helpers for the experiment scripts: config, data, provenance, bootstrap."""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
import sys
from datetime import UTC, datetime
from functools import lru_cache
from importlib import metadata
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import data, issued, trace  # noqa: E402

RESULTS = ROOT / "results"
RAW = ROOT / "data" / "raw"
TRACE_DIR = RAW / "alibaba_gpu_2020"
TRACE_POOL = TRACE_DIR / "jobs.csv"  # written by scripts/extract_trace.py
ISSUED_DIR = RAW / "gb_issued_forecasts"
PACKAGES = ("ortools", "numpy", "pandas", "matplotlib", "pyyaml", "requests")


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "experiments" / "config.yaml").read_text(encoding="utf-8"))


def window_file(cfg: dict, name: str) -> Path:
    w = cfg["data"]["windows"][name]
    start, end = data.parse_ts(w["start"]), data.parse_ts(w["end"])
    return RAW / f"gb_{start:%Y%m%d}_{end:%Y%m%d}.csv"


def load_window(cfg: dict, name: str) -> data.Series:
    w = cfg["data"]["windows"][name]
    path = window_file(cfg, name)
    if not path.exists():
        raise SystemExit(f"missing {path}; run: python scripts/fetch_gb.py --window {name}")
    return data.load(path, w["start"], w["end"], cfg["data"]["slot_minutes"])


def issued_files() -> list[Path]:
    files = sorted(ISSUED_DIR.glob("national_*.sqlite"))
    if not files:
        raise SystemExit(f"no files in {ISSUED_DIR}; run: python scripts/fetch_forecasts.py")
    return files


def load_information(cfg: dict, window: str, max_age: int) -> dict:
    """What a scheduler could know at each slot of a window (src/issued.py)."""
    series = load_window(cfg, window)
    first = issued.slot_of(series.start)
    archive = issued.load(issued_files(), first - 8 * issued.DAY, first + series.n_slots)
    return issued.information(archive, first, series.n_slots, max_age)


@lru_cache(maxsize=1)
def trace_pool() -> trace.Pool:
    if not TRACE_POOL.exists():
        raise SystemExit(
            f"missing {TRACE_POOL}; run: python scripts/fetch_trace.py, then python scripts/extract_trace.py"
        )
    return trace.load_pool(TRACE_POOL)


def trace_info() -> dict:
    """Which job pool a trace experiment used."""
    pool = trace_pool()
    return {
        "name": "Alibaba GPU cluster trace 2020 (cluster-trace-gpu-v2020)",
        "file": TRACE_POOL.name,
        "sha256": sha256_file(TRACE_POOL),
        "jobs": len(pool.rows),
        "days": len(pool.by_day),
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_fingerprint() -> str:
    """SHA-256 over every source file that can change a result (plots.py only draws)."""
    h = hashlib.sha256()
    files = sorted(
        [*ROOT.glob("src/**/*.py"), *ROOT.glob("experiments/*.py"), ROOT / "experiments" / "config.yaml"]
    )
    files = [f for f in files if f.name != "plots.py"]
    for f in files:
        h.update(f.relative_to(ROOT).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def git_info() -> dict:
    def run(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
            return out.stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None

    commit = run("rev-parse", "HEAD")
    # results/ is excluded: a reproduce run rewrites it while later experiments still run.
    dirty = run("status", "--porcelain", "--", ".", ":(exclude)results")
    return {
        "commit": commit,
        "dirty": None if dirty is None else bool(dirty),
        "dirty_scope": "tracked and untracked files outside results/",
        "note": None if commit else "no commit yet; see code_sha256",
        "code_sha256": code_fingerprint(),
    }


def dataset_info(cfg: dict, window: str) -> dict:
    path = window_file(cfg, window)
    manifest_path = RAW / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    series = load_window(cfg, window)
    per_day = series.slots_per_day
    return {
        "name": "NESO GB Carbon Intensity API, national half-hourly",
        "window": window,
        "start": cfg["data"]["windows"][window]["start"],
        "end_exclusive": cfg["data"]["windows"][window]["end"],
        "file": path.name,
        "sha256": sha256_file(path),
        "fetched_at_utc": manifest.get(path.name, {}).get("fetched_at_utc"),
        "days_used": sum(series.valid[d] for d in range(0, series.n_slots, per_day)),
        "days_total": series.n_slots // per_day,
    }


def _env() -> dict:
    return {
        "python": sys.version.split()[0],
        "libraries": {p: metadata.version(p) for p in PACKAGES},
        "git": git_info(),
    }


def provenance(cfg: dict, window: str) -> dict:
    return {
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset": dataset_info(cfg, window),
        **_env(),
    }


def provenance_multi(cfg: dict, windows: list[str]) -> dict:
    return {
        "created_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "datasets": [dataset_info(cfg, w) for w in windows],
        **_env(),
    }


def seeds_bootstrap(cfg: dict, *keys: object) -> int:
    """Bootstrap seed for one cell, derived from the configured bootstrap seed."""
    from src import seeds

    return seeds.derive_seed(cfg["seeds"]["bootstrap"], *keys)


def mean(values) -> float | None:
    """Mean from an exactly rounded sum. The built-in ``sum`` of floats gives different
    last digits before and after Python 3.12; this does not depend on version or order."""
    xs = list(values)
    return math.fsum(xs) / len(xs) if xs else None


def bootstrap_mean_ci(values, seed: int, resamples: int = 10_000, level: float = 0.95) -> dict:
    """Percentile bootstrap CI of the mean. ``None`` bounds when n < 2."""
    x = np.asarray(values, dtype=float)
    n = x.size
    out = {"n": int(n), "mean": float(x.mean()) if n else None, "lo": None, "hi": None}
    if n < 2:
        return out
    rng = np.random.Generator(np.random.PCG64(seed))
    idx = rng.integers(0, n, size=(resamples, n))
    means = x[idx].mean(axis=1)
    alpha = (1 - level) / 2
    out["lo"] = float(np.quantile(means, alpha))
    out["hi"] = float(np.quantile(means, 1 - alpha))
    return out


def bootstrap_diff_ci(a, b, seed: int, resamples: int = 10_000, level: float = 0.95) -> dict:
    """Percentile bootstrap CI of ``mean(a) - mean(b)`` for two independent samples."""
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    out = {"n_a": int(x.size), "n_b": int(y.size), "mean": None, "lo": None, "hi": None}
    if x.size and y.size:
        out["mean"] = mean(x) - mean(y)
    if x.size < 2 or y.size < 2:
        return out
    rng = np.random.Generator(np.random.PCG64(seed))
    means = [v[rng.integers(0, v.size, size=(resamples, v.size))].mean(axis=1) for v in (x, y)]
    diff = means[0] - means[1]
    alpha = (1 - level) / 2
    out["lo"], out["hi"] = float(np.quantile(diff, alpha)), float(np.quantile(diff, 1 - alpha))
    return out


def sign_flip_p(values, seed: int, exact_max: int = 16, draws: int = 100_000) -> float | None:
    """One-sided sign-flip randomization test. H0: symmetric about zero; statistic: the mean.
    Zeros are unchanged by a flip and drop out. Exact up to ``exact_max`` non-zero values,
    seeded Monte Carlo above, p = (1 + hits) / (1 + draws). ``None`` without data."""
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        return None
    x = x[x != 0]
    k = x.size
    if k == 0:
        return 1.0
    observed = math.fsum(x)
    tol = 1e-9 * math.fsum(abs(x))  # sums that tie with the observed one count as at least as large
    if k <= exact_max:
        bits = (np.arange(2**k)[:, None] >> np.arange(k)) & 1
        return int(((1 - 2 * bits) @ x >= observed - tol).sum()) / 2**k
    rng = np.random.Generator(np.random.PCG64(seed))
    signs = 1 - 2 * rng.integers(0, 2, size=(draws, k), dtype=np.int8)
    return (1 + int((signs @ x >= observed - tol).sum())) / (1 + draws)


def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    m = len(pvalues)
    out, running = [0.0] * m, 0.0
    for rank, i in enumerate(sorted(range(m), key=lambda i: pvalues[i])):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        out[i] = running
    return out


def quantiles(values) -> dict:
    x = np.asarray(values, dtype=float)
    if x.size == 0:
        return {"median": None, "p95": None, "max": None}
    return {
        "median": float(np.quantile(x, 0.5)),
        "p95": float(np.quantile(x, 0.95)),
        "max": float(x.max()),
    }


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=False) + "\n", encoding="utf-8")
