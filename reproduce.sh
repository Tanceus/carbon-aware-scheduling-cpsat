#!/usr/bin/env bash
# Reproduce every number and figure in this repository:
#   fetch GB data (only windows that are missing) -> Experiment B -> A -> C
#   -> figures -> results/SUMMARY.md and the README results block.
#
# Usage:  bash reproduce.sh
# Env:    PYTHON   interpreter command (default: "uv run --locked python" if uv is
#                  on PATH, else "python")
#         WORKERS  parallel processes (default: CPU count - 2). Results do not
#                  depend on it; only wall-clock times do.
# Runtime: Experiment B dominates (about 50 min with 14 workers on the author's
#          16-core machine); A and C take a few minutes.
set -euo pipefail
cd "$(dirname "$0")"

if [ -z "${PYTHON:-}" ]; then
  if command -v uv >/dev/null 2>&1; then PYTHON="uv run --locked python"; else PYTHON="python"; fi
fi
if [ -z "${WORKERS:-}" ]; then
  n=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)
  WORKERS=$(( n > 3 ? n - 2 : 1 ))
fi
echo "python: $PYTHON | workers: $WORKERS"

$PYTHON scripts/fetch_gb.py
$PYTHON experiments/exp_crossover.py --workers "$WORKERS" --fresh
$PYTHON experiments/exp_slack.py --workers "$WORKERS"
$PYTHON experiments/exp_baseline.py --workers "$WORKERS"
$PYTHON experiments/plots.py --readme
$PYTHON scripts/make_summary.py

echo
echo "Results written to:"
for f in results/exp_b_crossover.json results/exp_a_slack.json results/exp_c_baseline.json \
         results/fig_b_gap_heatmap.pdf results/fig_b_runtime.pdf results/fig_a_savings.pdf \
         results/fig_c_baselines.pdf results/fig_b_gap_heatmap.png results/fig_a_savings.png \
         results/SUMMARY.md README.md; do
  echo "  $f"
done
