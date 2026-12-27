"""Fetch the three tables of the Alibaba GPU cluster trace (2020) used here.

Source: https://github.com/alibaba/clusterdata, folder ``cluster-trace-gpu-v2020``
(CC BY 4.0). Only the job, task and instance tables are downloaded (about 790 MB).

* URL, size in bytes and SHA-256 of each file are pinned below. The hashes are
  the ones the maintainers publish. A file that does not match is not kept.
* An interrupted download continues from its ``.part`` file.
* Output: ``data/raw/alibaba_gpu_2020/`` (gitignored). The archives are not
  unpacked on disk; ``src/trace.py`` reads the table inside each one.

Usage:  python scripts/fetch_trace.py            # skips files that match already
        python scripts/fetch_trace.py --check    # verify only, no download
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "alibaba_gpu_2020"
BASE = "https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/"
FILES = {  # name -> (bytes, SHA-256)
    "pai_job_table.tar.gz": (
        62065432,
        "5aad7f7caac501136d14ed6a48e40546f825d7b0617a3a4f337e2348fe0a6cb0",
    ),
    "pai_task_table.tar.gz": (
        35514117,
        "cd1d6dc3215d2a8607ccf6b6dd952b5db776df86926c73259fea7c1499ac40e5",
    ),
    "pai_instance_table.tar.gz": (
        694839139,
        "1bf1e423a7ce3f8d086699801c362fd56a7182abdb234139e5ebbed97995ca06",
    ),
}
HEADERS = {"User-Agent": "carbon-aware-scheduling-cpsat (research)"}
CHUNK = 1 << 18
MAX_TRIES = 8


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def matches(path: Path, size: int, digest: str) -> bool:
    return path.exists() and path.stat().st_size == size and sha256(path) == digest


def download(name: str, size: int, part: Path) -> None:
    """Append to ``part`` until it holds ``size`` bytes."""
    delay = 2.0
    for attempt in range(1, MAX_TRIES + 1):
        have = part.stat().st_size if part.exists() else 0
        if have >= size:
            return
        headers = {**HEADERS, **({"Range": f"bytes={have}-"} if have else {})}
        try:
            with requests.get(BASE + name, headers=headers, timeout=60, stream=True) as resp:
                resp.raise_for_status()
                with part.open("ab" if resp.status_code == 206 else "wb") as fh:
                    for block in resp.iter_content(CHUNK):
                        fh.write(block)
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
            print(f"  {name}: {type(exc).__name__}, retry {attempt} in {delay:.0f}s", file=sys.stderr)
            time.sleep(delay)
            delay = min(delay * 2, 60)
    if not part.exists() or part.stat().st_size < size:
        raise RuntimeError(f"giving up on {name} after {MAX_TRIES} tries")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify existing files, download nothing")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ok = True
    for name, (size, digest) in FILES.items():
        path, part = OUT / name, OUT / f"{name}.part"
        if matches(path, size, digest):
            print(f"{name}: present, SHA-256 matches")
            continue
        if args.check:
            print(f"{name}: missing or different")
            ok = False
            continue
        print(f"{name}: downloading {size} bytes", flush=True)
        download(name, size, part)
        if not matches(part, size, digest):
            part.unlink()
            raise SystemExit(f"{name}: size or SHA-256 differs from the pinned value; file removed")
        part.replace(path)
        print(f"{name}: done, SHA-256 matches", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
