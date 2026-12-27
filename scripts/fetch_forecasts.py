"""Fetch GB carbon-intensity forecasts as they were issued (archived API snapshots).

Source: https://github.com/nmpowell/carbon-intensity-forecast-tracking (MIT), which stores the
NESO Carbon Intensity API's 48 hour national forecast about twice an hour. The API itself keeps
no history of its forecasts.

The commit, size and SHA-256 of each monthly SQLite file are pinned (27 MB in total). A file that
does not match is not kept. Output: ``data/raw/gb_issued_forecasts/`` (gitignored).

Usage:  python scripts/fetch_forecasts.py            # skips files that match already
        python scripts/fetch_forecasts.py --check    # verify only, no download
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_trace import HEADERS, MAX_TRIES, ROOT, matches  # noqa: E402

OUT = ROOT / "data" / "raw" / "gb_issued_forecasts"
COMMIT = "577c6c54a0c1ab8f35ad34d256b8d1ae34b52315"
BASE = f"https://raw.githubusercontent.com/nmpowell/carbon-intensity-forecast-tracking/{COMMIT}/data/db/"
FILES = {  # path below data/db -> (bytes, SHA-256)
    "2023/national_2023-06.sqlite": (
        3973120,
        "be24b1d4be6c6c1713e51b8434ce7198cc731a229f3209dd89ae81562c8203cc",
    ),
    "2023/national_2023-07.sqlite": (
        4063232,
        "a98ac1f64236c167b23a237475365d7d29480aca2ae0ce7f0351cba640d88ff0",
    ),
    "2023/national_2023-08.sqlite": (
        4173824,
        "13aaf3d58194b02756f1fcdb01e5d2b7fdacc16c8b7d27d4e2256abd555f04c7",
    ),
    "2023/national_2023-11.sqlite": (
        3915776,
        "ad60726edfc19d496fc2ff9d7e49dfe51be66e4cbbc06be024338f5ebd26450b",
    ),
    "2023/national_2023-12.sqlite": (
        3977216,
        "6585e773f070917e8b11bfbfe84193649479f77204926dbf21d723da7914c55d",
    ),
    "2024/national_2024-01.sqlite": (
        3997696,
        "b73de1117355716c95bbcd50e5db0bf05e71829072d13c4147194d3e2c616102",
    ),
    "2024/national_2024-02.sqlite": (
        413696,
        "e6192c9d11bc300ebe76277de4a54154088545296958223aaf636abc59ac36e7",
    ),
    "2026/national_2026-07.sqlite": (
        569344,
        "7c313b71a35ec8c2e45499d9e4b6d4595932210b21416708c4507edc69b5d31f",
    ),
    "2026/national_2026-08.sqlite": (
        1654784,
        "172d208ae4bc5eb873025791b78c09dacaff000245b5c977ad290c89dfeebff0",
    ),
}


def download(name: str) -> bytes:
    delay = 2.0
    for attempt in range(1, MAX_TRIES + 1):
        try:
            resp = requests.get(BASE + name, headers=HEADERS, timeout=60)
            if resp.status_code != 429 and resp.status_code < 500:
                resp.raise_for_status()
                return resp.content
            reason = f"HTTP {resp.status_code}"
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
            reason = type(exc).__name__
        print(f"  {name}: {reason}, retry {attempt} in {delay:.0f}s", file=sys.stderr)
        time.sleep(delay)
        delay = min(delay * 2, 60)
    raise RuntimeError(f"giving up on {name} after {MAX_TRIES} tries")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify existing files, download nothing")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, (size, digest) in FILES.items():
        path = OUT / Path(name).name
        if matches(path, size, digest):
            print(f"{path.name}: present, SHA-256 matches")
            continue
        if args.check:
            print(f"{path.name}: missing or different")
            ok = False
            continue
        part = path.with_suffix(".part")
        part.write_bytes(download(name))
        if not matches(part, size, digest):
            part.unlink()
            raise SystemExit(f"{name}: size or SHA-256 differs from the pinned value; file removed")
        part.replace(path)
        print(f"{path.name}: done, SHA-256 matches", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
