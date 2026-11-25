"""Fetch half-hourly GB carbon intensity from the NESO Carbon Intensity API.

Source: https://api.carbonintensity.org.uk/intensity/{from}/{to}
(national GB figures; fields used: from, to, forecast, actual, index).

* Requests are paged in windows of at most 14 days, one request per second,
  with exponential-backoff retries on network errors, HTTP 429 and 5xx.
* The API also returns the half-hour that *ends* at ``from``; rows are kept
  only if ``window_start <= from < window_end`` and de-duplicated on ``from``.
* Output: ``data/raw/gb_<start>_<end>.csv`` (gitignored), one row per slot the
  API returned (missing slots are not invented), plus
  ``data/raw/MANIFEST.json`` with fetch time, row count and SHA-256 per file,
  and ``data/raw/QUALITY.json`` with missing-slot / null counts.

Usage:  python scripts/fetch_gb.py            # every window in experiments/config.yaml
        python scripts/fetch_gb.py --window winter
        python scripts/fetch_gb.py --force    # re-download even if the file exists
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data import quality_report, read_rows  # noqa: E402

API = "https://api.carbonintensity.org.uk/intensity/{start}/{end}"
PAGE = timedelta(days=14)
PAUSE_S = 1.0
MAX_TRIES = 6
HEADERS = {"Accept": "application/json", "User-Agent": "carbon-aware-scheduling-cpsat/0.1 (research)"}
FIELDS = ["from", "to", "forecast", "actual", "index"]


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def parse(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def get_page(session: requests.Session, start: datetime, end: datetime) -> list[dict]:
    url = API.format(start=iso(start), end=iso(end))
    delay = 2.0
    for attempt in range(1, MAX_TRIES + 1):
        try:
            resp = session.get(url, headers=HEADERS, timeout=60)
            if resp.status_code == 200:
                return resp.json()["data"]
            if resp.status_code != 429 and resp.status_code < 500:
                resp.raise_for_status()
            reason = f"HTTP {resp.status_code}"
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason = type(exc).__name__
        if attempt == MAX_TRIES:
            raise RuntimeError(f"giving up on {url} after {MAX_TRIES} tries ({reason})")
        print(f"  retry {attempt} for {iso(start)} in {delay:.0f}s ({reason})", file=sys.stderr)
        time.sleep(delay)
        delay *= 2
    raise AssertionError("unreachable")


def fetch_window(start: datetime, end: datetime) -> list[dict]:
    rows: dict[str, dict] = {}
    with requests.Session() as session:
        page_start = start
        while page_start < end:
            page_end = min(page_start + PAGE, end)
            for item in get_page(session, page_start, page_end):
                ts = parse(item["from"])
                if not (start <= ts < end):
                    continue
                inten = item.get("intensity") or {}
                rows[item["from"]] = {
                    "from": item["from"],
                    "to": item["to"],
                    "forecast": "" if inten.get("forecast") is None else inten["forecast"],
                    "actual": "" if inten.get("actual") is None else inten["actual"],
                    "index": inten.get("index") or "",
                }
            page_start = page_end
            time.sleep(PAUSE_S)
    return [rows[k] for k in sorted(rows)]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(ROOT / "experiments" / "config.yaml"))
    ap.add_argument("--window", action="append", help="window name(s) from the config")
    ap.add_argument("--out", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    windows = cfg["data"]["windows"]
    names = args.window or list(windows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest_path, quality_path = out / "MANIFEST.json", out / "QUALITY.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    quality = json.loads(quality_path.read_text()) if quality_path.exists() else {}

    for name in names:
        w = windows[name]
        start, end = parse(w["start"]), parse(w["end"])
        path = out / f"gb_{start:%Y%m%d}_{end:%Y%m%d}.csv"
        if path.exists() and not args.force:
            print(f"[{name}] exists, skipping download: {path.name}")
        else:
            print(f"[{name}] fetching {iso(start)} .. {iso(end)} (end exclusive)")
            rows = fetch_window(start, end)
            with path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
            manifest[path.name] = {
                "window": name,
                "start": iso(start),
                "end_exclusive": iso(end),
                "source": API,
                "fetched_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "rows": len(rows),
                "sha256": sha256(path),
            }
        q = quality_report(read_rows(path), start, end, cfg["data"]["slot_minutes"])
        quality[path.name] = q
        print(f"[{name}] {path.name} sha256={sha256(path)}")
        print(f"[{name}] quality: {json.dumps(q)}")

    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    quality_path.write_text(json.dumps(quality, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
