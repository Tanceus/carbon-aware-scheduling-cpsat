# Datasets

This study uses **two** data sources: the carbon intensity of the British grid, and
the jobs of a GPU cluster trace. No other data is used.

# 1. Carbon intensity

| | |
|---|---|
| Name | GB Carbon Intensity API, national half-hourly intensity |
| Publisher | National Energy System Operator (NESO) |
| URL | https://api.carbonintensity.org.uk/ (endpoint `/intensity/{from}/{to}`) |
| Licence | CC BY 4.0 |
| Attribution line | Contains carbon intensity data from the National Energy System Operator (NESO), Carbon Intensity API (carbonintensity.org.uk), licensed under CC BY 4.0. |
| Licence confirmed by human | YES |

## Fields used

| Field | Meaning | Used as |
|---|---|---|
| `from`, `to` | half-hour slot boundaries, UTC | time index |
| `intensity.actual` | estimated actual carbon intensity, gCO2/kWh | **oracle** CI and the CI every result is scored on |
| `intensity.forecast` | the forecast for that slot, as returned by the API | **forecast** CI mode (Experiment A) |
| `intensity.index` | categorical band (very low ... very high) | stored, not used |

The **persistence** CI mode is derived, not fetched: `actual` lagged by 24 h
(48 slots).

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

# 2. Cluster trace

Used by `exp_b_trace` and `exp_a_trace` only. All other experiments use synthetic jobs.

| | |
|---|---|
| Name | Alibaba GPU cluster trace 2020 (`cluster-trace-gpu-v2020`) |
| Publisher | Alibaba Group, https://github.com/alibaba/clusterdata |
| Licence | CC BY 4.0 (LICENSE file in the dataset's folder) [VERIFY] |
| Citation asked for by the publisher | Weng et al., "MLaaS in the Wild: Workload Analysis and Scheduling in Large-Scale Heterogeneous GPU Clusters", NSDI 2022 [VERIFY] |
| Licence confirmed by human | NO |

| File (gitignored, `data/raw/alibaba_gpu_2020/`) | Bytes | SHA-256 published by the maintainers |
|---|---|---|
| `pai_job_table.tar.gz` | 62065432 | `5aad7f7caac501136d14ed6a48e40546f825d7b0617a3a4f337e2348fe0a6cb0` |
| `pai_task_table.tar.gz` | 35514117 | `cd1d6dc3215d2a8607ccf6b6dd952b5db776df86926c73259fea7c1499ac40e5` |
| `pai_instance_table.tar.gz` | 694839139 | `1bf1e423a7ce3f8d086699801c362fd56a7182abdb234139e5ebbed97995ca06` |

Fields used: job `status` and `start_time`; task `inst_num` and `plan_gpu`; instance
`start_time` and `end_time`. Names are hashed by the publisher and are used only to
join the tables; they are not written to the job pool. Mapping and filters:
`docs/workloads.md`.

```bash
python scripts/fetch_trace.py      # downloads and verifies; skips files that match
python scripts/extract_trace.py    # writes jobs.csv and results/trace_workload.json
```
