"""`make dataset`: rows from stored attempt records (no cluster)."""

import json

import pytest

from scaler import dataset
from scaler.dataset import DatasetError, build_rows, check_rows, host_spec_id

MIB = 2**20
FEATS = {"file_size_bytes": 100, "n_contigs": 3, "total_length": 90, "gc_content": 0.5, "n50": 40,
         "longest_contig": 50}
FINAL = {"version": 1, "exit_code": 0, "wall_ns": 12_000_000_000, "anon_peak_bytes": 1000 * MIB,
         "memory_peak_bytes": 1100 * MIB, "swap_peak_bytes": 0, "memory_max": 2560 * MIB, "oom": 0,
         "oom_kill": 0, "usage_usec": 10_000_000, "nr_periods": 100, "nr_throttled": 10,
         "throttled_usec": 5000, "io_rbytes": 5, "pgmajfault": 1, "workingset_refault_file": 0}


def attempt(task, n=1, **kw):
    rec = {"run_id": "r", "strategy": "na", "task_id": task, "task": "assess", "attempt": n, "round": 1,
           "input_path": f"/data/{task}.fa", "input_sha256": "s-" + task, "input_group": "g-" + task,
           "features": FEATS, "decided_cpu_millis": 1000, "decided_memory_bytes": 2560 * MIB,
           "pod_name": f"pod-{task}-{n}", "pod_uid": f"uid-{task}-{n}", "applied_cpu_millis": 1000,
           "applied_memory_bytes": 2560 * MIB, "enqueued_at": "2026-11-13T10:00:00.000+00:00",
           "submitted_at": "2026-11-13T10:00:01.000+00:00", "scheduled_at": "2026-11-13T10:00:01.000+00:00",
           "started_at": "2026-11-13T10:00:02.000+00:00", "finished_at": "2026-11-13T10:00:14.000+00:00",
           "pod_phase": "Succeeded", "pod_reason": None, "termination_reason": "Completed",
           "exit_code": 0, "wrapper_final": dict(FINAL), "wrapper_peak_anon_max": 990 * MIB,
           "prom_cpu_seconds": None, "status": "succeeded", "task_status": "succeeded",
           "failure_reason": None}
    rec.update(kw)
    return rec


def oom(task, n=1, limit=2560 * MIB):
    return attempt(task, n, status="oom", termination_reason="OOMKilled", exit_code=137,
                   wrapper_final=None, wrapper_peak_anon_max=limit - 5 * MIB, pod_phase="Failed",
                   applied_memory_bytes=limit, decided_memory_bytes=limit, task_status=None)


def no_pod(task, status):
    return {"run_id": "r", "strategy": "na", "task_id": task, "task": "assess", "attempt": 1, "round": 2,
            "input_path": f"/data/{task}.fa", "input_sha256": "s-" + task, "input_group": "g-" + task,
            "features": FEATS, "decided_cpu_millis": None, "decided_memory_bytes": None,
            "pod_name": None, "pod_uid": None, "applied_cpu_millis": None, "applied_memory_bytes": None,
            "enqueued_at": None, "submitted_at": None, "scheduled_at": None, "started_at": None,
            "finished_at": "2026-11-13T10:00:20.000+00:00", "status": status, "task_status": status,
            "failure_reason": None}


def make_run(tmp_path, attempts, host_spec=None):
    root = tmp_path
    run_dir = root / "runs" / "r"
    (run_dir / "logs").mkdir(parents=True)
    wl = root / "workloads" / "w"
    wl.mkdir(parents=True)
    (wl / "workflow.yaml").write_text(
        "name: w\nimage: img:1\ndefaults:\n  resources: {cpu: '1', memory: 512Mi}\n  timeout_seconds: 60\n"
        "posthoc: posthoc.py\ntemplates:\n  - name: t\n    command: [run]\ntasks:\n  - name: assess\n"
        "    template: t\n")
    (wl / "posthoc.py").write_text(
        "def parse(log):\n    return {'coding': int(log.split('CODING=')[1].split()[0])}\n")
    (run_dir / "run.json").write_text(json.dumps({"workload": {"name": "w"}, "host_spec": host_spec}))
    (run_dir / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    (run_dir / "tasks.jsonl").write_text("".join(
        json.dumps({"task_id": a["task_id"], "input_group": a["input_group"], "features": FEATS,
                    "host_path": None}) + "\n" for a in attempts if a["attempt"] == 1))
    for a in attempts:
        if a["pod_name"]:
            (run_dir / "logs" / f"{a['pod_name']}.log").write_text("CODING=1234 done\n")
    return root, run_dir


def rows_of(tmp_path, attempts, **kw):
    root, run_dir = make_run(tmp_path, attempts, **kw)
    return build_rows(run_dir, root)[0]


def test_succeeded_row_target_prefixes_and_posthoc(tmp_path):
    (r,) = rows_of(tmp_path, [attempt("a")])
    assert r["status"] == "succeeded" and r["censored"] is False
    assert r["target_anon_peak_bytes"] == 1000 * MIB and r["target_censor_bound_bytes"] is None
    assert r["posthoc_coding"] == 1234
    assert r["pre_n50"] == 40 and r["diag_throttled_ratio"] == 0.1 and r["diag_wall_seconds"] == 12.0
    assert r["input_group"] == "g-a"
    assert check_rows([r]) == []


def test_pre_columns_are_exactly_the_stored_features(tmp_path):
    (r,) = rows_of(tmp_path, [attempt("a")])
    assert {k[4:] for k in r if k.startswith("pre_")} == set(FEATS)
    # nothing measured after the run may be named pre_
    assert not any(k.startswith("pre_") and ("peak" in k or "wall" in k) for k in r)


def test_oom_is_censored_with_applied_limit_as_bound_not_target(tmp_path):
    (r,) = rows_of(tmp_path, [oom("a", limit=1024 * MIB)])
    assert r["status"] == "oom" and r["censored"] is True
    assert r["target_anon_peak_bytes"] is None
    assert r["target_censor_bound_bytes"] == 1024 * MIB
    assert r["diag_anon_sampled_bytes"] == 1019 * MIB and r["anon_peak_source"] == "wrapper_progress"
    assert "posthoc_coding" not in r
    assert check_rows([r]) == []


def test_no_pod_statuses_keep_stored_status_and_null_pod_columns(tmp_path):
    rows = rows_of(tmp_path, [no_pod("u", "unschedulable"), no_pod("s", "skipped_upstream_failed")])
    assert [r["status"] for r in rows] == ["unschedulable", "skipped_upstream_failed"]
    assert all(r["target_anon_peak_bytes"] is None and r["pod_uid"] is None for r in rows)
    assert check_rows(rows) == []


def test_stored_status_disagreeing_with_classify_fails(tmp_path):
    bad = attempt("a", status="oom")
    with pytest.raises(DatasetError, match="classify"):
        rows_of(tmp_path, [bad])


def test_no_pod_record_with_a_pod_status_fails(tmp_path):
    with pytest.raises(DatasetError):
        rows_of(tmp_path, [no_pod("u", "succeeded")])


def test_null_task_status_and_failure_reason_are_allowed_when_succeeded(tmp_path):
    rows = rows_of(tmp_path, [oom("a", 1), attempt("a", 2, task_status=None)])
    assert rows[1]["task_status"] is None and rows[1]["failure_reason"] is None
    assert check_rows(rows) == []


def test_checks_catch_nulls_and_gaps(tmp_path):
    r1, r2 = rows_of(tmp_path, [attempt("a"), attempt("b")])
    r1["pre_n50"] = None
    r2["target_anon_peak_bytes"] = None
    r2["attempt"] = 2
    problems = "\n".join(check_rows([r1, r2]))
    assert "pre_n50" in problems and "target_anon_peak_bytes" in problems and "not 1..n" in problems


def test_checks_catch_swap_and_oom_bound_mismatch(tmp_path):
    ok, o = rows_of(tmp_path, [attempt("a"), oom("b")])
    ok["diag_swap_peak_bytes"] = 4096
    o["target_censor_bound_bytes"] = 1
    problems = "\n".join(check_rows([ok, o]))
    assert "swap" in problems and "censor bound" in problems


def test_host_spec_id_ignores_timestamps_git_and_load():
    base = {"host": {"cpu_cores": 8}, "generated_at": "t1", "git_commit": "a", "git_dirty": False}
    other = {**base, "generated_at": "t2", "git_commit": "b", "git_dirty": True, "load": [1, 2]}
    assert host_spec_id(base) == host_spec_id(other) and len(host_spec_id(base)) == 12
    assert host_spec_id({**base, "host": {"cpu_cores": 4}}) != host_spec_id(base)
    assert host_spec_id(None) is None


def test_write_dataset_files_dictionary_and_summary(tmp_path):
    root, run_dir = make_run(tmp_path, [attempt("a"), oom("b"), no_pod("c", "unschedulable")])
    rows, _ = build_rows(run_dir, root)
    written = dataset.write_dataset(rows, run_dir / "dataset")
    assert {p.suffix for p in written} == {".parquet", ".csv"}
    import pandas as pd
    df = pd.read_parquet(run_dir / "dataset.parquet")
    assert len(df) == 3 and str(df["target_anon_peak_bytes"].dtype) == "Int64"
    names = [d["name"] for d in dataset.column_dictionary(list(df.columns))]
    assert names == list(df.columns)
    assert (run_dir / "dataset.columns.csv").read_text().startswith("name,prefix,meaning,nullable")
    assert all(d["meaning"] != "(undocumented)" for d in dataset.column_dictionary(list(df.columns)))
    text = dataset.summary(rows)
    assert "rows: 3" in text and "oom=1" in text and "distinct input_groups: 3" in text


def test_make_dataset_end_to_end_checks_decisions(tmp_path, capsys):
    root, run_dir = make_run(tmp_path, [attempt("a")])
    (run_dir / "decisions.jsonl").write_text(json.dumps({"action": "launched"}) + "\n")
    assert dataset.make_dataset(root, ["r"]) == 0
    assert (run_dir / "dataset.csv").exists()
    (run_dir / "decisions.jsonl").write_text("")
    with pytest.raises(DatasetError, match="launched"):
        dataset.make_dataset(root, ["r"])
