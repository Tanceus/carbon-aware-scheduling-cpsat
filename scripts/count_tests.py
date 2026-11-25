"""Count the test suite and write results/test_counts.json, so the README can
state the counts without a hand-typed number.

* test_functions: functions named ``test_*`` in tests/test_*.py (AST count).
* collected_cases: items pytest collects for the whole suite (each parametrized
  case counts once).

Usage: python scripts/count_tests.py
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "test_counts.json"


def count_functions(tests_dir: Path = ROOT / "tests") -> int:
    return sum(
        1
        for f in sorted(tests_dir.glob("test_*.py"))
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    )


def parse_collected(output: str) -> int:
    m = re.search(r"^(\d+) tests? collected", output, re.MULTILINE)
    if not m:
        raise SystemExit(f"could not read the collected count from pytest output:\n{output}")
    return int(m.group(1))


def count_cases() -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return parse_collected(out.stdout)


def main() -> int:
    counts = {"test_functions": count_functions(), "collected_cases": count_cases()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(counts, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
