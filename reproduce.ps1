# PowerShell twin of reproduce.sh:
#   fetch GB data (only windows that are missing) -> Experiment B -> A -> C
#   -> figures -> results/SUMMARY.md and the README results block.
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
Invoke-Step @('experiments/exp_crossover.py', '--workers', "$workers", '--fresh')
Invoke-Step @('experiments/exp_slack.py', '--workers', "$workers")
Invoke-Step @('experiments/exp_baseline.py', '--workers', "$workers")
Invoke-Step @('experiments/plots.py', '--readme')
Invoke-Step @('scripts/make_summary.py')

Write-Output ''
Write-Output 'Results written to:'
@('results/exp_b_crossover.json', 'results/exp_a_slack.json', 'results/exp_c_baseline.json',
  'results/fig_b_gap_heatmap.pdf', 'results/fig_b_runtime.pdf', 'results/fig_a_savings.pdf',
  'results/fig_c_baselines.pdf', 'results/fig_b_gap_heatmap.png', 'results/fig_a_savings.png',
  'results/SUMMARY.md', 'README.md') | ForEach-Object { "  $_" }
