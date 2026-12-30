#!/usr/bin/env bash
# Reproduce every number and figure in this repository:
#   fetch GB data, the cluster trace and the forecast archive (only files that are
#   missing) -> job pool -> Experiment B (winter, summer) -> A -> C -> D (cold, then
#   warm-started with greedy's schedule) -> E -> B and A on trace jobs -> A and C with
#   issued forecasts -> stronger heuristics -> online (F) -> scaling (G) -> figures -> test counts -> results/SUMMARY.md and the README results block.
#
# Usage:  bash reproduce.sh
# Env:    PYTHON   interpreter command (default: "uv run --locked python" if uv is
#                  on PATH, else "python")
#         WORKERS  parallel processes (default: CPU count - 2). Results do not
#                  depend on it; only wall-clock times do.
# Runtime: more than a day with 8 workers; Experiments B and D (including their
#          longer-time-limit re-solves) dominate. A, C and E take minutes.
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
$PYTHON scripts/fetch_trace.py
$PYTHON scripts/fetch_forecasts.py
$PYTHON scripts/extract_trace.py
$PYTHON scripts/check_forecast_vintage.py
$PYTHON experiments/exp_crossover.py --section exp_b --window winter --workers "$WORKERS" --fresh
$PYTHON experiments/exp_crossover.py --section exp_b --window summer --workers "$WORKERS" --fresh
$PYTHON experiments/exp_slack.py --workers "$WORKERS"
$PYTHON experiments/exp_baseline.py --workers "$WORKERS"
$PYTHON experiments/exp_crossover.py --section exp_d --workers "$WORKERS" --fresh
$PYTHON experiments/exp_crossover.py --section exp_d --warm-start --workers "$WORKERS" --fresh
$PYTHON experiments/exp_sensitivity.py --workers "$WORKERS"
$PYTHON experiments/exp_crossover.py --section exp_b_trace --window winter --workers "$WORKERS" --fresh
$PYTHON experiments/exp_crossover.py --section exp_b_trace --window summer --workers "$WORKERS" --fresh
$PYTHON experiments/exp_slack.py --section exp_a_trace --workers "$WORKERS"
$PYTHON experiments/exp_slack.py --section exp_a_issued --workers "$WORKERS"
$PYTHON experiments/exp_baseline.py --section exp_c_issued --workers "$WORKERS"
$PYTHON experiments/exp_slack.py --section exp_a_trace_issued --workers "$WORKERS"
$PYTHON experiments/exp_heuristics.py --source exp_b_crossover --workers "$WORKERS" --fresh
$PYTHON experiments/exp_heuristics.py --source exp_b_crossover_summer --workers "$WORKERS" --fresh
$PYTHON experiments/exp_heuristics.py --source exp_b_trace --workers "$WORKERS" --fresh
$PYTHON experiments/exp_heuristics.py --source exp_b_trace_summer --workers "$WORKERS" --fresh
$PYTHON experiments/exp_online.py --window summer_2023 --workers "$WORKERS" --fresh
$PYTHON experiments/exp_online.py --window winter_2023 --workers "$WORKERS" --fresh
$PYTHON experiments/exp_crossover.py --section exp_scaling --workers "$(( WORKERS < 4 ? WORKERS : 4 ))" --fresh
$PYTHON experiments/exp_crossover.py --section exp_scaling_trace --workers "$(( WORKERS < 4 ? WORKERS : 4 ))" --fresh
$PYTHON experiments/analysis_bd.py
$PYTHON scripts/count_tests.py
$PYTHON scripts/make_summary.py

echo
echo "Results written to:"
for f in results/exp_b_crossover.json results/exp_b_crossover_summer.json results/exp_a_slack.json \
         results/exp_c_baseline.json results/exp_d_scale.json results/exp_d_scale_warm.json results/exp_e_sensitivity.json \
         results/fig_b_gap_heatmap.pdf results/fig_b_runtime.pdf results/fig_b_summer_gap_heatmap.pdf \
         results/fig_b_summer_runtime.pdf results/fig_a_savings.pdf results/fig_c_baselines.pdf \
         results/fig_d_gap_heatmap.pdf results/fig_d_runtime.pdf results/fig_d_warm_gap_heatmap.pdf \
         results/fig_d_warm_runtime.pdf results/fig_e_sensitivity.pdf \
         results/forecast_vintage.json results/exp_a_issued.json results/exp_c_issued.json \
         results/exp_a_trace_issued.json \
         results/trace_workload.json results/fig_trace_workload.pdf results/exp_a_trace.json \
         results/exp_b_trace.json results/exp_b_trace_summer.json results/trace_vs_synthetic.json \
         results/heuristics_exp_b_crossover.json \
         results/heuristics_exp_b_crossover_summer.json \
         results/heuristics_exp_b_trace.json \
         results/heuristics_exp_b_trace_summer.json \
         results/exp_online_summer_2023.json results/exp_online_winter_2023.json \
         results/exp_scaling.json results/exp_scaling_trace.json results/fig_scaling.pdf results/fig_edge.pdf \
         results/fig_b_gap_heatmap.png results/fig_edge.png \
         results/payoff.json results/fig_payoff.pdf results/crossover_tests.json \
         results/test_counts.json results/SUMMARY.md README.md; do
  echo "  $f"
done
