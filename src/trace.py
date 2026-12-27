"""Jobs from the Alibaba GPU cluster trace (2020).

Two steps, both documented in ``docs/workloads.md``:

1. ``extract`` reads the three fetched tables and returns a *job pool*: one row
   per usable trace job, with the number of jobs each filter removed.
2. ``sample_jobs`` draws the jobs of one experiment instance from the pool:
   ``n`` jobs submitted on the same trace day, with their real submission time
   of day, run time and GPU request.

The trace has no power data. Power per GPU is drawn exactly as for the synthetic
jobs (``src/jobs.py``), so it is an assumption, not a measurement.
"""

from __future__ import annotations

import csv
import math
import tarfile
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import cached_property
from pathlib import Path

import numpy as np

from src import seeds
from src.model import Job

DAY_S = 86_400
EPOCH_WEEKDAY = 3  # 1970-01-01 was a Thursday; Monday = 0 as in datetime.weekday()
COLUMNS = {  # the CSV files have no header row; order from the trace documentation
    "job": ["job_name", "inst_id", "user", "status", "start_time", "end_time"],
    "task": [
        "job_name", "task_name", "inst_num", "status", "start_time", "end_time",
        "plan_cpu", "plan_mem", "plan_gpu", "gpu_type",
    ],
    "instance": [
        "job_name", "task_name", "inst_name", "worker_name", "inst_id", "status",
        "start_time", "end_time", "machine",
    ],
}  # fmt: skip
POOL_FIELDS = ("day", "submit_s", "run_s", "gpu_pct")


@dataclass(frozen=True)
class TraceRules:
    """Filters and mapping choices (``trace.rules`` in experiments/config.yaml)."""

    slot_minutes: int = 30
    min_run_s: int = 1800
    max_run_s: int = 172_800
    min_jobs_per_day: int = 1000
    utc_offset_hours: int = 8  # the trace keeps the original time of day and weekday in UTC+8

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TraceSpec:
    """One instance's jobs; the counterpart of ``jobs.WorkloadSpec``."""

    n_jobs: int
    slack_ratio: float
    slot_minutes: int = 30
    kw_per_gpu: tuple[float, float] = (0.3, 0.7)
    resource: str = "gpu"

    def as_dict(self) -> dict:
        return asdict(self)


def read_table(folder: Path, table: str, usecols: Sequence[str], chunksize: int = 400_000) -> Iterator:
    """Chunks of one table, read from inside its archive (nothing is unpacked on disk)."""
    import pandas as pd

    with tarfile.open(Path(folder) / f"pai_{table}_table.tar.gz") as tar:
        member = tar.next()
        if member is None or not member.isfile() or member.name != f"pai_{table}_table.csv":
            raise ValueError(f"unexpected content in pai_{table}_table.tar.gz")
        yield from pd.read_csv(
            tar.extractfile(member),
            header=None,
            names=COLUMNS[table],
            usecols=list(usecols),
            chunksize=chunksize,
        )


def _step(steps: list[dict], name: str, frame) -> None:
    """Record how many jobs (and GPU hours, once known) are left after a filter."""
    left = len(frame)
    hours = None
    if "run_s" in frame and "gpu_pct" in frame:
        hours = float((frame.gpu_pct.astype(float) * frame.run_s.astype(float)).sum() / 100 / 3600)
    steps.append(
        {
            "step": name,
            "jobs_left": left,
            "jobs_dropped": (steps[-1]["jobs_left"] - left) if steps else 0,
            "gpu_hours_left": hours,
        }
    )


def extract(folder: Path, rules: TraceRules):
    """Job pool (DataFrame with ``POOL_FIELDS``) and the list of filter steps.

    * run time = earliest instance start to latest instance end, so the time a job
      waited before its first instance started is not counted;
    * demand = sum over the job's tasks of ``inst_num * plan_gpu`` (100 = one GPU);
    * submission = the job's ``start_time`` (see docs/workloads.md).

    Two diagnostic columns are added to the pool but not used by any experiment:
    ``wait_s``, and ``gpu_s_used``, the GPU-seconds its instances really ran. The job
    model holds the full request for the whole run, so it can only overstate them.
    """
    import pandas as pd

    jobs = pd.concat(read_table(folder, "job", ["job_name", "status", "start_time"]), ignore_index=True)
    steps: list[dict] = []
    _step(steps, "all jobs in the job table", jobs)
    jobs = jobs[jobs.status == "Terminated"]
    _step(steps, "completed successfully (status Terminated)", jobs)

    tasks = pd.concat(
        read_table(folder, "task", ["job_name", "task_name", "inst_num", "plan_gpu"]), ignore_index=True
    )
    tasks["gpu_pct"] = (tasks.inst_num * tasks.plan_gpu).fillna(0.0)
    jobs = jobs.merge(tasks.groupby("job_name", as_index=False).gpu_pct.sum(), on="job_name", how="left")
    jobs = jobs[jobs.gpu_pct > 0].reset_index(drop=True)
    _step(steps, "requests a GPU", jobs)
    if (jobs.gpu_pct % 1 != 0).any():
        raise ValueError("GPU requests are expected in whole hundredths of a GPU")

    tasks = tasks[tasks.job_name.isin(jobs.job_name)]
    index = pd.Index(jobs.job_name)
    task_index = pd.Index(tasks.job_name + "|" + tasks.task_name)
    task_gpu = tasks.plan_gpu.fillna(0.0).to_numpy(float)
    used = np.zeros(len(jobs))
    first, last = np.full(len(jobs), np.inf), np.full(len(jobs), -np.inf)
    for chunk in read_table(folder, "instance", ["job_name", "task_name", "start_time", "end_time"]):
        k = index.get_indexer(chunk.job_name)
        a, b = chunk.start_time.to_numpy(float), chunk.end_time.to_numpy(float)
        ok = (k >= 0) & (a > 0) & (b > 0) & (b >= a)
        np.minimum.at(first, k[ok], a[ok])
        np.maximum.at(last, k[ok], b[ok])
        q = task_index.get_indexer(chunk.job_name[ok] + "|" + chunk.task_name[ok])
        if (q < 0).any():
            raise ValueError("an instance belongs to no task")
        np.add.at(used, k[ok], task_gpu[q] / 100 * (b[ok] - a[ok]))
    jobs["gpu_s_used"] = used
    jobs["wait_s"] = first - jobs.start_time
    jobs["run_s"] = last - first
    jobs = jobs[np.isfinite(first) & (jobs.run_s > 0) & (jobs.wait_s >= 0)]
    _step(steps, "has a start and an end of its instances, not before submission", jobs)
    jobs = jobs[jobs.run_s >= rules.min_run_s]
    _step(steps, f"runs at least {rules.min_run_s} s", jobs)
    jobs = jobs[jobs.run_s <= rules.max_run_s]
    _step(steps, f"runs at most {rules.max_run_s} s", jobs)

    local = jobs.start_time.astype("int64") + rules.utc_offset_hours * 3600
    jobs = jobs.assign(day=local // DAY_S, submit_s=local % DAY_S)
    per_day = jobs.groupby("day").day.transform("size")
    jobs = jobs[per_day >= rules.min_jobs_per_day]
    _step(steps, f"submitted on a day with at least {rules.min_jobs_per_day} such jobs", jobs)

    jobs = jobs.sort_values(["day", "submit_s", "job_name"], kind="stable")
    pool = jobs[[*POOL_FIELDS, "wait_s"]].astype("int64").reset_index(drop=True)
    pool["gpu_s_used"] = jobs.gpu_s_used.to_numpy()
    return pool, steps


def write_pool(path: Path, pool) -> None:
    pool[list(POOL_FIELDS)].to_csv(path, index=False, lineterminator="\n")


@dataclass(frozen=True)
class Pool:
    """Usable trace jobs, grouped by submission day."""

    rows: tuple[tuple[int, int, int, int], ...]  # POOL_FIELDS

    @cached_property
    def by_day(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for i, row in enumerate(self.rows):
            out.setdefault(row[0], []).append(i)
        return dict(sorted(out.items()))


def load_pool(path: Path) -> Pool:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        if tuple(next(reader)) != POOL_FIELDS:
            raise ValueError(f"{path}: unexpected columns")
        return Pool(tuple(tuple(int(v) for v in row) for row in reader))


def weekday(day: int) -> int:
    """Weekday of a trace day, Monday = 0."""
    return (day + EPOCH_WEEKDAY) % 7


def sample_jobs(pool: Pool, spec: TraceSpec, seed: int) -> tuple[tuple[Job, ...], int]:
    """``spec.n_jobs`` jobs of one randomly chosen trace day, and that day.

    Drawn without replacement. Slot 0 is midnight of the trace day in the trace's local
    time. A job is released at the first slot that begins at or after its submission, and
    its run time is rounded up to whole slots.
    """
    if spec.n_jobs < 0 or spec.slack_ratio < 0:
        raise ValueError("n_jobs and slack_ratio must be >= 0")
    slot_s = spec.slot_minutes * 60
    r = seeds.rng(seed)
    day = seeds.rand_choice(r, list(pool.by_day))
    ids = list(pool.by_day[day])
    if spec.n_jobs > len(ids):
        raise ValueError(f"day {day} has only {len(ids)} jobs")
    jobs = []
    for i in range(spec.n_jobs):  # partial Fisher-Yates shuffle
        k = seeds.rand_int(r, i, len(ids) - 1)
        ids[i], ids[k] = ids[k], ids[i]
        _, submit_s, run_s, gpu_pct = pool.rows[ids[i]]
        kw = round(gpu_pct / 100 * seeds.rand_uniform(r, *spec.kw_per_gpu), 3)
        release, duration = math.ceil(submit_s / slot_s), math.ceil(run_s / slot_s)
        slack = math.floor(spec.slack_ratio * duration + 1e-9)
        jobs.append(
            Job(
                id=f"j{i}",
                release=release,
                duration=duration,
                deadline=release + duration + slack,
                power_kw=kw,
                resources={spec.resource: gpu_pct},
            )
        )
    return tuple(jobs), day


def aligned_starts(starts: Sequence[int], slot_time, day: int) -> list[int]:
    """Those start slots that are midnight on the same weekday as the trace day."""

    def fits(t: datetime) -> bool:
        return t.hour == 0 and t.minute == 0 and t.weekday() == weekday(day)

    return [s for s in starts if fits(slot_time(s))]
