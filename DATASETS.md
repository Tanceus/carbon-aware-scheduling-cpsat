# Datasets

This study uses **one** data source. No other data is used.

| | |
|---|---|
| Name | GB Carbon Intensity API, national half-hourly intensity |
| Publisher | National Energy System Operator (NESO) |
| URL | https://api.carbonintensity.org.uk/ (endpoint `/intensity/{from}/{to}`) |
| Licence | CC BY 4.0 |
| Attribution line | <FILL> |
| Licence confirmed by human | NO |

## Fields used

| Field | Meaning | Used as |
|---|---|---|
| `from`, `to` | half-hour slot boundaries, UTC | time index |
| `intensity.actual` | estimated actual carbon intensity, gCO2/kWh | **oracle** CI and the CI every result is scored on |
| `intensity.forecast` | the forecast for that slot, as returned by the API | **forecast** CI mode (Experiment A) |
| `intensity.index` | categorical band (very low ... very high) | stored, not used |

The **persistence** CI mode is derived, not fetched: `actual` lagged by 24 h
(48 slots).

**⚠ Results that use the forecast or the persistence CI mode are not reliable and
are being rerun.** Both modes contain values from after the moment of planning; the
note at the top of `README.md` says why.

These are *average* intensities of the GB grid mix, not *marginal* emission
factors (see README limitations).

## Windows

Defined in `experiments/config.yaml` (UTC, end exclusive, 90 days each):

| Window | Start | End (exclusive) | File (gitignored) | Rows | SHA-256 |
|---|---|---|---|---|---|
| winter | 2025-12-01T00:00Z | 2026-03-01T00:00Z | `data/raw/gb_20251201_20260301.csv` | 4320 | `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae` |
| summer | 2026-06-01T00:00Z | 2026-08-30T00:00Z | `data/raw/gb_20260601_20260830.csv` | 4320 | `556744bb1cb4616e7be09c720e253016f2d9929037c1affbeea5ca14c4b1604a` |

Fetched 2026-11-25 (exact times in `data/raw/MANIFEST.json`). The API may
revise historical `actual` values, so a later fetch can produce a different
file; compare the SHA-256 against the table above.

## Missing data and quality

Policy (in `src/data.py`): **drop, never interpolate.** A UTC day is used only if
all 48 of its slots are present with both a forecast and an actual value, and
every actual value is above 0 (a national average of 0 gCO2/kWh is not
physically plausible, so it is treated as missing). Values are kept as
returned. Slots in dropped days are marked invalid; experiments draw instance
start slots only from windows that lie entirely inside valid days, and the
persistence forecast is invalid for the day after a dropped day.

Result (`data/raw/QUALITY.json`):

| Window | Expected slots | Rows returned | Missing slots | Null forecast | Null actual | Actual <= 0 | Days dropped |
|---|---|---|---|---|---|---|---|
| winter | 4320 | 4320 | 0 | 0 | 0 | 0 | 0 of 90 |
| summer | 4320 | 4320 | 0 | 0 | 0 | 1 | 1 of 90 |

Values found by inspection:

* summer, slot 2026-08-06T11:00Z: `actual` = 0 (neighbouring slots 34 and 41).
  That day (2026-08-06) is dropped under the rule above; 89 of 90 summer days
  are used.
* `forecast` far below `actual` at 2026-02-23T07:00Z (winter) and
  2026-08-22T20:30Z, 2026-08-23T20:30Z (summer). Kept: the forecast mode is
  defined as the forecast *as returned by the API*.

## Sample

`data/sample/gb_sample.csv` is the first 7 days of the winter window
(2025-12-01 to 2025-12-07, 336 rows, same columns). It is committed and is
used only by the tests (no experiment reads it).
SHA-256: `4f04930c7352a12e12a823bc0cab8bbb3e6f3207022abd4762d4651a8d76c1ed`.

## Fetch command

```bash
python scripts/fetch_gb.py              # both windows; skips files that exist
python scripts/fetch_gb.py --force      # re-download
```

Requests are paged in windows of at most 14 days, one request per second,
with exponential-backoff retries on network errors, HTTP 429 and 5xx. The API
also returns the half-hour that ends at `from`; the script keeps only slots
with `start <= from < end` and de-duplicates on `from`.
