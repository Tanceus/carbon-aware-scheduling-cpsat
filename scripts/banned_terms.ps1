# PowerShell twin of banned_terms.sh. Same patterns, same exit code.
# Patterns use one-letter character classes so this file never contains the
# banned words themselves (see banned_terms.sh).
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

$hardCi  = 'p[r]icing|b[i]lling|t[e]nant|s[a]as|c[u]stomers?|r[o]admap|l[c]as|a[t]test|h[a]sh[- ]?chain'
$hardCs  = '\b[V][0-9]+\b'
# Old claim numbers, only when they stand alone (digits inside a longer measured value are fine).
$hardNum = '(^|[^0-9.])(3[8]\.11|7[4]\.9)([^0-9]|$)|2[9]1 tests|(^|[^0-9.])3[8] ?%'
$warnCi  = 't[i]er|c[l]ient|m[a]rket|p[l]atform'

$files = git ls-files --cached --others --exclude-standard |
  Where-Object { $_ -notmatch '^scripts/banned_terms\.(sh|ps1)$' -and (Test-Path $_ -PathType Leaf) }

function Test-Binary([string]$path) {
  $bytes = [System.IO.File]::ReadAllBytes((Resolve-Path $path))
  $n = [Math]::Min($bytes.Length, 8000)
  for ($i = 0; $i -lt $n; $i++) { if ($bytes[$i] -eq 0) { return $true } }
  return $false
}

$text = $files | Where-Object { -not (Test-Binary $_) }
$hard = @()
$hard += Select-String -LiteralPath $text -Pattern $hardCi
$hard += Select-String -LiteralPath $text -Pattern $hardCs -CaseSensitive
$hard += Select-String -LiteralPath $text -Pattern $hardNum
$hard = $hard | Sort-Object Path, LineNumber -Unique

if ($hard.Count -gt 0) {
  Write-Output 'HARD FAIL: banned terms found:'
  $hard | ForEach-Object { "{0}:{1}:{2}" -f (Resolve-Path -Relative $_.Path), $_.LineNumber, $_.Line }
}
# uv.lock is HARD-scanned but not WARN-scanned (every "sys_platform" marker would warn).
$warn = Select-String -LiteralPath @($text | Where-Object { $_ -ne 'uv.lock' }) -Pattern $warnCi
if ($warn) {
  Write-Output 'WARN (review, does not fail):'
  $warn | ForEach-Object { "{0}:{1}:{2}" -f (Resolve-Path -Relative $_.Path), $_.LineNumber, $_.Line }
}
if ($hard.Count -gt 0) { exit 1 }
Write-Output ("banned_terms: OK ({0} files scanned, 0 hard hits)" -f @($text).Count)
exit 0
