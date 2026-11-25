#!/usr/bin/env bash
# Fail if any tracked (or new, not ignored) text file contains a banned term.
# HARD terms fail the run; WARN terms are printed for a human to review.
# Each pattern is spelled with a one-letter character class (e.g. "t[e]rm") so
# that this file never contains the banned words themselves and a plain
# `git log -p | grep` over the repository stays clean. This script and its
# PowerShell twin are still excluded from their own scan.
set -euo pipefail
cd "$(dirname "$0")/.."

HARD_CI='p[r]icing|b[i]lling|t[e]nant|s[a]as|c[u]stomers?|r[o]admap|l[c]as|a[t]test|h[a]sh[- ]?chain'
HARD_CS='\b[V][0-9]+\b'
# Old claim numbers, only when they stand alone (digits inside a longer measured value are fine).
HARD_NUM='(^|[^0-9.])(3[8]\.11|7[4]\.9)([^0-9]|$)|2[9]1 tests|(^|[^0-9.])3[8] ?%'
WARN_CI='t[i]er|c[l]ient|m[a]rket|p[l]atform'

mapfile -t FILES < <(git ls-files --cached --others --exclude-standard \
  | grep -vE '^scripts/banned_terms\.(sh|ps1)$' \
  | while IFS= read -r f; do [ -f "$f" ] && printf '%s\n' "$f"; done)

if [ "${#FILES[@]}" -eq 0 ]; then
  echo "banned_terms: no files to scan"; exit 0
fi

status=0
hits=$( { grep -nIiE "$HARD_CI" -- "${FILES[@]}" || true
          grep -nIE  "$HARD_CS" -- "${FILES[@]}" || true
          grep -nIE  "$HARD_NUM" -- "${FILES[@]}" || true; } | sort -u)
if [ -n "$hits" ]; then
  echo "HARD FAIL: banned terms found:"
  echo "$hits"
  status=1
fi

# uv.lock is HARD-scanned but not WARN-scanned (every "sys_platform" marker would warn).
mapfile -t WARN_FILES < <(printf '%s\n' "${FILES[@]}" | grep -vx 'uv.lock')
warns=$(grep -nIiE "$WARN_CI" -- "${WARN_FILES[@]}" || true)
if [ -n "$warns" ]; then
  echo "WARN (review, does not fail):"
  echo "$warns"
fi

if [ "$status" -eq 0 ]; then
  echo "banned_terms: OK (${#FILES[@]} files scanned, 0 hard hits)"
fi
exit "$status"
