# Datasets

This study uses **three** data sources: the carbon intensity of the British grid, the
jobs of a GPU cluster trace, and an archive of the grid's forecasts by issue time.
No other data is used.

# 1. Carbon intensity

| | |
|---|---|
| Name | GB Carbon Intensity API, national half-hourly intensity |
| Publisher | National Energy System Operator (NESO) |
| URL | https://api.carbonintensity.org.uk/ (endpoint `/intensity/{from}/{to}`) |
| Licence | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ |
| Modified | Yes: values are kept as returned, but days with a missing or zero actual intensity are left out, and a copy shifted by 24 hours serves as the persistence forecast. |
| Attribution line | Contains carbon intensity data from the National Energy System Operator (NESO), Carbon Intensity API (carbonintensity.org.uk), licensed under CC BY 4.0. |
| Licence confirmed by human | YES |

## Fields used

| Field | Meaning | Used as |
|---|---|---|
| `from`, `to` | half-hour slot boundaries, UTC | time index |
| `intensity.actual` | estimated actual carbon intensity, gCO2/kWh | **oracle** CI and the CI every result is scored on |
| `intensity.forecast` | the forecast for that slot, as returned by the API: its **last** version, see section 3 | **forecast** CI mode (Experiments A and C) |
| `intensity.index` | categorical band (very low ... very high) | stored, not used |

The **persistence** CI mode is derived, not fetched: `actual` lagged by 24 h
(48 slots). All jobs of an instance are planned at its first slot, so for slots
more than 24 h ahead this mode uses values from after the decision.

These are *average* intensities of the GB grid mix, not *marginal* emission
factors (see README limitations).

## Windows

Defined in `experiments/config.yaml` (UTC, end exclusive). Experiments A, B, C and E use the first two, D and G
the first. The 2023 windows are those covered by the forecast archive (section 3); the online experiment F and
the repetitions of A and C with issued forecasts use them:

| Window | Start | End (exclusive) | File (gitignored) | Rows | SHA-256 |
|---|---|---|---|---|---|
| winter | 2025-12-01T00:00Z | 2026-03-01T00:00Z | `data/raw/gb_20251201_20260301.csv` | 4320 | `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae` |
| summer | 2026-06-01T00:00Z | 2026-08-30T00:00Z | `data/raw/gb_20260601_20260830.csv` | 4320 | `556744bb1cb4616e7be09c720e253016f2d9929037c1affbeea5ca14c4b1604a` |
| summer_2023 | 2023-06-01T00:00Z | 2023-09-01T00:00Z | `data/raw/gb_20230601_20230901.csv` | 4416 | `af534ba61512fe6fe72898de8885cd5dc8be9df33f75f21f8cd8d63cf643d871` |
| winter_2023 | 2023-11-01T00:00Z | 2024-02-01T00:00Z | `data/raw/gb_20231101_20240201.csv` | 4416 | `47bb7d2d71a999439f488f1ffdcb1daa73888ee340563c717cd884a66473cfbd` |

Fetched 2026-11-25, the 2023 windows on 2026-12-27 (exact times in `data/raw/MANIFEST.json`). The API may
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
| summer_2023 | 4416 | 4416 | 0 | 0 | 0 | 4 | 1 of 92 |
| winter_2023 | 4416 | 4416 | 0 | 0 | 0 | 0 | 0 of 92 |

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
python scripts/fetch_gb.py              # all windows; skips files that exist
python scripts/fetch_gb.py --force      # re-download
```

Requests are paged in windows of at most 14 days, one request per second,
with exponential-backoff retries on network errors, HTTP 429 and 5xx. The API
also returns the half-hour that ends at `from`; the script keeps only slots
with `start <= from < end` and de-duplicates on `from`.

# 2. Cluster trace

Used by Experiments A and B on trace jobs (`exp_b_trace`, `exp_b_trace_summer`, `exp_a_trace`,
`exp_a_trace_issued`), by the heuristics runs on them, by the online experiment (`exp_online`) and by
`exp_scaling_trace`. All other experiments use synthetic jobs.

| | |
|---|---|
| Name | Alibaba GPU cluster trace 2020 (`cluster-trace-gpu-v2020`) |
| Publisher | Alibaba Group, https://github.com/alibaba/clusterdata |
| Licence | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ (LICENSE file in the dataset's folder) [VERIFY] |
| Attribution line | Contains data derived from the Alibaba GPU cluster trace 2020 (cluster-trace-gpu-v2020) by Alibaba Group, https://github.com/alibaba/clusterdata, licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). |
| Modified | Yes: filtered, aggregated from tasks and instances, rounded to 30-minute slots and sampled (docs/workloads.md). |
| Citation asked for by the publisher | Weng et al., "MLaaS in the Wild: Workload Analysis and Scheduling in Large-Scale Heterogeneous GPU Clusters", NSDI 2022 [VERIFY] |
| Licence confirmed by human | YES |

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

# 3. Forecasts by issue time

The NESO API overwrites its forecasts and keeps no history. This archive stored what the API showed.

| | |
|---|---|
| Name | carbon-intensity-forecast-tracking, national 48 hour forecast snapshots |
| Creator | Nick Powell, https://github.com/nmpowell/carbon-intensity-forecast-tracking |
| Version | commit `577c6c54a0c1ab8f35ad34d256b8d1ae34b52315` |
| Licence | MIT for the repository (https://github.com/nmpowell/carbon-intensity-forecast-tracking/blob/main/LICENSE); the values come from the NESO API (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/) [VERIFY] |
| Modified | Yes: for each planning moment only values captured before it are used: the newest forecast (`issued`) or the last measured day (`last_day`). Where they end, the last known day is repeated (`src/issued.py`). |
| Licence confirmed by human | YES |

Nine monthly SQLite files, 26,738,688 bytes; names, sizes and SHA-256 are pinned in
`scripts/fetch_forecasts.py`. Fields used: `window_utc`, `capture_utc`, `forecast` and `actual` (the
latter for the `last_day` mode) of the table `national_intensity`.

* A snapshot is labelled with the start of the half-hour in which it was taken. `src/issued.py`
  therefore lets a decision at slot `t` use only snapshots labelled `t - 1` or earlier.
* Snapshots are missing for some half-hours and cannot be recovered; the counts are in
  `results/forecast_vintage.json`. There are none between February 2024 and mid-July 2026.
* Used by the data check (`scripts/check_forecast_vintage.py`), by the `issued` and `last_day` modes of
  Experiments A and C, and by the online experiment.

```bash
python scripts/fetch_forecasts.py
python scripts/check_forecast_vintage.py    # writes results/forecast_vintage.json
```
