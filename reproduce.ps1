# PowerShell twin of reproduce.sh:
#   fetch GB data (only windows that are missing) -> Experiment B (winter, summer)
#   -> A -> C -> D (cold, then warm-started with greedy's schedule) -> E
#   -> figures -> test counts -> results/SUMMARY.md and the README results block.
#
# Usage:  pwsh -File reproduce.ps1
# Env:    $env:PYTHON   interpreter command (default: "uv run --locked python" if uv
#                       is on PATH, else "python")
#         $env:WORKERS  parallel processes (default: CPU count - 2)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if ($env:PYTHON) { $py = $env:PYTHON -split ' ' }
elseif (Get-Command uv -ErrorAction SilentlyContinue) { $py = @('uv', 'run', '--locked', 'python') }
else { $py = @('python') }
$workers = if ($env:WORKERS) { [int]$env:WORKERS } else { [Math]::Max(1, [Environment]::ProcessorCount - 2) }
Write-Output ("python: {0} | workers: {1}" -f ($py -join ' '), $workers)

function Invoke-Step([string[]]$stepArgs) {
  $exe = $py[0]
  $rest = @($py | Select-Object -Skip 1) + $stepArgs
  & $exe @rest
  if ($LASTEXITCODE -ne 0) { throw "step failed: $($stepArgs -join ' ')" }
}

Invoke-Step @('scripts/fetch_gb.py')
Invoke-Step @('scripts/fetch_trace.py')
Invoke-Step @('scripts/fetch_forecasts.py')
Invoke-Step @('scripts/extract_trace.py')
Invoke-Step @('scripts/check_forecast_vintage.py')
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_b', '--window', 'winter', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_b', '--window', 'summer', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_slack.py', '--workers', "$workers")
Invoke-Step @('experiments/exp_baseline.py', '--workers', "$workers")
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_d', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_d', '--warm-start', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_sensitivity.py', '--workers', "$workers")
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_b_trace', '--window', 'winter', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_b_trace', '--window', 'summer', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_slack.py', '--section', 'exp_a_trace', '--workers', "$workers")
Invoke-Step @('experiments/exp_slack.py', '--section', 'exp_a_issued', '--workers', "$workers")
Invoke-Step @('experiments/exp_baseline.py', '--section', 'exp_c_issued', '--workers', "$workers")
Invoke-Step @('experiments/exp_slack.py', '--section', 'exp_a_trace_issued', '--workers', "$workers")
Invoke-Step @('experiments/exp_heuristics.py', '--source', 'exp_b_crossover', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_heuristics.py', '--source', 'exp_b_crossover_summer', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_heuristics.py', '--source', 'exp_b_trace', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_heuristics.py', '--source', 'exp_b_trace_summer', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_online.py', '--window', 'summer_2023', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_online.py', '--window', 'winter_2023', '--workers', "$workers", '--fresh')
$few = "$([math]::Min(4, [int]$workers))"
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_scaling', '--workers', $few, '--fresh')
Invoke-Step @('experiments/exp_crossover.py', '--section', 'exp_scaling_trace', '--workers', $few, '--fresh')
Invoke-Step @('experiments/analysis_bd.py')
Invoke-Step @('scripts/count_tests.py')
Invoke-Step @('scripts/make_summary.py')

Write-Output ''
Write-Output 'Results written to:'
@('results/exp_b_crossover.json', 'results/exp_b_crossover_summer.json', 'results/exp_a_slack.json',
  'results/exp_c_baseline.json', 'results/exp_d_scale.json', 'results/exp_d_scale_warm.json', 'results/exp_e_sensitivity.json',
  'results/fig_b_gap_heatmap.pdf', 'results/fig_b_runtime.pdf', 'results/fig_b_summer_gap_heatmap.pdf',
  'results/fig_b_summer_runtime.pdf', 'results/fig_a_savings.pdf', 'results/fig_c_baselines.pdf',
  'results/fig_d_gap_heatmap.pdf', 'results/fig_d_runtime.pdf', 'results/fig_d_warm_gap_heatmap.pdf',
  'results/fig_d_warm_runtime.pdf', 'results/fig_e_sensitivity.pdf',
  'results/forecast_vintage.json',
  'results/exp_a_issued.json', 'results/exp_c_issued.json', 'results/exp_a_trace_issued.json',
  'results/trace_workload.json', 'results/fig_trace_workload.pdf', 'results/exp_a_trace.json',
  'results/exp_b_trace.json', 'results/exp_b_trace_summer.json', 'results/trace_vs_synthetic.json',
  'results/heuristics_exp_b_crossover.json', 'results/heuristics_exp_b_crossover_summer.json',
  'results/heuristics_exp_b_trace.json', 'results/heuristics_exp_b_trace_summer.json',
  'results/exp_online_summer_2023.json', 'results/exp_online_winter_2023.json',
  'results/exp_scaling.json', 'results/exp_scaling_trace.json', 'results/fig_scaling.pdf', 'results/fig_edge.pdf',
  'results/payoff.json', 'results/fig_payoff.pdf', 'results/crossover_tests.json',
  'results/test_counts.json', 'results/SUMMARY.md', 'README.md') | ForEach-Object { "  $_" }
