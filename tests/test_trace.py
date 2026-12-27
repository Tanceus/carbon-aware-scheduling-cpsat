"""Trace extractor and job sampler, on a small made-up trace in the real file format."""

from __future__ import annotations

import io
import math
import sys
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402
import exp_slack as XA  # noqa: E402

from src import data  # noqa: E402
from src import trace as T  # noqa: E402

H8 = 8 * 3600
DAY = 20  # local trace day used by the fixture


def at(day: int, local_s: int) -> int:
    """Trace timestamp of a local (UTC+8) time of day."""
    return day * T.DAY_S + local_s - H8


# name: (status, submit, wait, run, [(task, inst_num, plan_gpu)])
JOBS = {
    "ok": ("Terminated", at(DAY, 3600), 100, 1800, [("worker", 2, 50), ("ps", 1, "")]),
    "ok_edge": ("Terminated", at(DAY, 0), 0, 1801, [("worker", 1, 25)]),
    "ok_max": ("Terminated", at(DAY, 86399), 0, 7200, [("worker", 1, 800)]),
    "failed": ("Failed", at(DAY, 10), 0, 3600, [("worker", 1, 100)]),
    "running": ("Running", at(DAY, 10), 0, 3600, [("worker", 1, 100)]),
    "cpu_only": ("Terminated", at(DAY, 10), 0, 3600, [("worker", 1, "")]),
    "waited": ("Terminated", at(DAY, 10), 9000, 1799, [("worker", 1, 100)]),
    "too_long": ("Terminated", at(DAY, 10), 0, 7201, [("worker", 1, 100)]),
    "no_instance": ("Terminated", at(DAY, 10), 0, None, [("worker", 1, 100)]),
    "early": ("Terminated", at(DAY, 10), -5, 3600, [("worker", 1, 100)]),
    "quiet_day": ("Terminated", at(DAY + 1, 10), 0, 3600, [("worker", 1, 100)]),
}
RULES = T.TraceRules(max_run_s=7200, min_jobs_per_day=2)


def _archive(folder, table: str, lines: list[str]) -> None:
    data = ("\n".join(lines) + "\n").encode()
    with tarfile.open(folder / f"pai_{table}_table.tar.gz", "w:gz") as tar:
        info = tarfile.TarInfo(f"pai_{table}_table.csv")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("trace")
    job, task, inst = [], [], []
    for name, (status, submit, wait, run, tasks) in JOBS.items():
        end = "" if run is None else submit + wait + run
        job.append(f"{name},i,u,{status},{submit}.0,{end}")
        for t, num, gpu in tasks:
            task.append(f"{name},{t},{num}.0,{status},{submit}.0,{end},600.0,29.3,{gpu},T4")
            if run is None:
                inst.append(f"{name},{t},x,w,i,{status},,,m")
                continue
            # first instance starts after the wait; the last one ends the job
            inst.append(f"{name},{t},x,w,i,{status},{submit + wait}.0,{end - 1}.0,m")
            inst.append(f"{name},{t},y,w,i,{status},{submit + wait + 1}.0,{end}.0,m")
            inst.append(f"{name},{t},z,w,i,Failed,0.0,0.0,m")  # never started
    _archive(out, "job", job)
    _archive(out, "task", task)
    _archive(out, "instance", inst)
    return out


def test_extract_keeps_only_usable_jobs_and_counts_every_filter(folder):
    pool, steps = T.extract(folder, RULES)
    assert pool.drop(columns="gpu_s_used").values.tolist() == [
        [DAY, 0, 1801, 25, 0],
        [DAY, 3600, 1800, 100, 100],
        [DAY, 86399, 7200, 800, 0],
    ]
    assert [s["jobs_dropped"] for s in steps] == [0, 2, 1, 2, 1, 1, 1]
    assert steps[0]["jobs_left"] == len(JOBS)
    assert steps[-1]["jobs_left"] == len(pool)
    for a, b in zip(steps, steps[1:], strict=False):
        assert a["jobs_left"] - b["jobs_dropped"] == b["jobs_left"]
    # two instances per task, one second short at either end; "ok" has two GPU instances planned
    assert pool.gpu_s_used.tolist() == [0.25 * 2 * 1800, 0.5 * 2 * 1799, 8.0 * 2 * 7199]
    hours = (1801 * 25 + 1800 * 100 + 7200 * 800) / 100 / 3600
    assert steps[-1]["gpu_hours_left"] == pytest.approx(hours)


def test_waiting_time_is_not_counted_as_run_time(folder):
    # "waited" took 10799 s from submission to end but ran for 1799 s only
    pool, _ = T.extract(folder, RULES)
    assert 100 in pool.wait_s.tolist()
    assert len(pool) == 3
    loose = T.TraceRules(max_run_s=7200, min_jobs_per_day=2, min_run_s=1799)
    assert 9000 in T.extract(folder, loose)[0].wait_s.tolist()


def test_pool_file_round_trip(folder, tmp_path):
    pool, _ = T.extract(folder, RULES)
    path = tmp_path / "jobs.csv"
    T.write_pool(path, pool)
    assert b"\r" not in path.read_bytes()
    rows = T.load_pool(path).rows
    assert rows == ((DAY, 0, 1801, 25), (DAY, 3600, 1800, 100), (DAY, 86399, 7200, 800))
    path.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="unexpected columns"):
        T.load_pool(path)


def test_archive_with_other_content_is_refused(tmp_path):
    with tarfile.open(tmp_path / "pai_job_table.tar.gz", "w:gz") as tar:
        info = tarfile.TarInfo("something_else.csv")
        tar.addfile(info, io.BytesIO(b""))
    with pytest.raises(ValueError, match="unexpected content"):
        next(T.read_table(tmp_path, "job", ["job_name"]))


@pytest.fixture(scope="module")
def pool():
    rows = [(d, (i * 977) % T.DAY_S, 1800 + 613 * i, 1 + i % 300) for d in (12, 13, 14) for i in range(120)]
    return T.Pool(tuple(rows))


@pytest.mark.parametrize("slack", [0, 0.25, 1.0, 3.0])
def test_sampled_jobs_follow_the_trace_rows(pool, slack):
    jobs, day = T.sample_jobs(pool, T.TraceSpec(n_jobs=60, slack_ratio=slack), seed=5)
    assert len({j.id for j in jobs}) == 60
    source = {(math.ceil(s / 1800), math.ceil(r / 1800), g) for d, s, r, g in pool.rows if d == day}
    for j in jobs:
        gpu = j.resources["gpu"]
        assert (j.release, j.duration, gpu) in source
        assert 0 <= j.release <= 48 and j.duration >= 1
        assert j.slack_slots == math.floor(slack * j.duration + 1e-9)
        assert 0.3 * gpu / 100 - 0.001 <= j.power_kw <= 0.7 * gpu / 100 + 0.001


def test_sampling_is_seeded_without_replacement_and_slack_only_moves_deadlines(pool):
    def draw(slack, seed, n=120):
        return T.sample_jobs(pool, T.TraceSpec(n_jobs=n, slack_ratio=slack), seed)

    a, day = draw(1.0, 7)
    assert draw(1.0, 7) == (a, day)
    b, day_b = draw(3.0, 7)
    assert day_b == day
    key = [(j.id, j.release, j.duration, j.power_kw, dict(j.resources)) for j in a]
    assert key == [(j.id, j.release, j.duration, j.power_kw, dict(j.resources)) for j in b]
    # the whole day is drawn: every trace row appears exactly once
    want = sorted((math.ceil(s / 1800), math.ceil(r / 1800), g) for d, s, r, g in pool.rows if d == day)
    assert sorted((j.release, j.duration, j.resources["gpu"]) for j in a) == want
    assert len({draw(1.0, s)[1] for s in range(20)}) == 3
    with pytest.raises(ValueError, match="only 120 jobs"):
        draw(1.0, 7, n=121)


def test_weekday_and_alignment():
    for day in (0, 3, 12, 74):
        assert T.weekday(day) == (datetime(1970, 1, 1) + timedelta(days=day)).weekday()
    start = datetime(2025, 12, 1, tzinfo=UTC)  # a Monday
    starts = T.aligned_starts(range(48 * 21), lambda s: start + timedelta(minutes=30 * s), day=18)
    assert T.weekday(18) == 0
    assert starts == [0, 7 * 48, 14 * 48]


@pytest.fixture
def series():
    n = 48 * 90
    ci = tuple(float(100 + (t * 7) % 90) for t in range(n))
    return data.Series(datetime(2025, 12, 1, tzinfo=UTC), 30, ci, ci, (True,) * n)


def test_experiment_b_uses_trace_jobs_with_common_random_numbers(pool, series, monkeypatch):
    monkeypatch.setattr(common, "trace_pool", lambda: pool)
    cfg = common.load_config()
    seen = set()
    for cont in (0.5, 1.3):
        for slack in (0.25, 1.0, 3.0):
            inst, ci, meta = XB.build_instance(cfg, "exp_b_trace", series, 25, cont, slack, 4)
            start = series.slot_time(meta["offset_slot"])
            _, day = T.sample_jobs(pool, T.TraceSpec(25, slack), meta["jobs_seed"])
            assert (start.hour, start.minute, start.weekday()) == (0, 0, T.weekday(day))
            assert max(j.resources["gpu"] for j in inst.jobs) <= inst.capacity["gpu"]
            assert len(ci) == inst.horizon
            seen.add((meta["offset_slot"], tuple((j.release, j.duration, j.power_kw) for j in inst.jobs)))
    assert len(seen) == 1  # only deadlines and capacity change between cells


def test_experiment_a_trace_section_shares_jobs_across_information_modes(pool, series, monkeypatch):
    monkeypatch.setattr(common, "trace_pool", lambda: pool)
    cfg = common.load_config()
    insts, _, meta = XA.build_instances(cfg, series, "winter", 0, 5, "exp_a_trace")
    assert {m: i.jobs for m, i in insts.items()} == dict.fromkeys(insts, insts["oracle"].jobs)
    assert series.slot_time(meta["offset_slot"]).hour == 0
    assert all(j.slack_slots == 5 * j.duration for j in insts["oracle"].jobs)


def test_trace_grid_is_the_grid_of_experiment_b():
    cfg = common.load_config()
    same = ("windows", "ci_mode", "n_instances", "jobs", "contention", "slack", "tail_slots", "long_limit")
    assert {k: cfg["exp_b_trace"][k] for k in same} == {k: cfg["exp_b"][k] for k in same}
    same = ("windows", "modes", "methods", "n_instances", "n_jobs", "contention", "tail_slots")
    assert {k: cfg["exp_a_trace"][k] for k in same} == {k: cfg["exp_a"][k] for k in same}
    assert cfg["exp_a_trace"]["slack"] == [max(cfg["exp_a"]["slack"])]


def test_committed_extraction_matches_the_config():
    import json

    t = json.loads((ROOT / "results" / "trace_workload.json").read_text(encoding="utf-8"))
    cfg = common.load_config()
    assert t["rules"] == T.TraceRules(**cfg["trace"]["rules"]).as_dict()
    assert t["filters"][-1]["jobs_left"] == t["trace"]["jobs"]
    c = t["checks"]
    assert c["negative_or_zero_durations"] == 0
    assert t["rules"]["min_run_s"] <= c["min_run_s"] and c["max_run_s"] <= t["rules"]["max_run_s"]
    assert c["jobs_per_day"]["min"] >= max(cfg["exp_b_trace"]["jobs"])
    assert all(r["jobs_above_capacity"] == 0 for r in t["instances"]["exp_b_trace"])
