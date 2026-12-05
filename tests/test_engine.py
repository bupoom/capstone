"""Engine loop against a fake cluster: admission, deferral, retries, skip propagation, run files."""

import dataclasses
import json
from pathlib import Path

import pytest

from scaler import config as cfg
from scaler.engine import Engine, EngineError, task_views
from scaler.measurement import classify
from scaler.pods import pod_name
from scaler.runrecord import Run
from scaler.spec import expand, load_workflow
from scaler.strategy import Decision, NoAutoscaling, RoundPlan
from scaler.units import parse_memory

ROOT = Path(__file__).resolve().parent.parent
MIB = 2**20
FINAL = {"version": 1, "exit_code": 0, "anon_peak_bytes": 900 * MIB, "usage_usec": 5_000_000,
         "memory_peak_bytes": 1000 * MIB, "swap_peak_bytes": 0, "oom_kill": 0, "memory_max": 0}


def ok(anon=900 * MIB):
    return {"reason": "Completed", "exit": 0, "log": "CAPSTONE_MEASURE " + json.dumps(
        {**FINAL, "anon_peak_bytes": anon}), "pod_reason": None}


def oom():
    return {"reason": "OOMKilled", "exit": 137, "log": 'CAPSTONE_PEAK {"anon_bytes": 500000000}',
            "pod_reason": None}


def err():
    return {"reason": "Error", "exit": 1, "log": "boom", "pod_reason": None}


class FakeCluster:
    """Free memory is fixed; `script(task_id, attempt)` says how each Pod ends."""

    def __init__(self, script, alloc_mem=5691 * MIB, free_mem=5659 * MIB, alloc_cpu=8000, free_cpu=7900):
        self.script, self.cap = script, (alloc_cpu, alloc_mem, free_cpu, free_mem)
        self.created, self.deleted, self.waits, self.pods = [], [], [], {}
        self.hung_logs = set()

    def capacity(self):
        return self.cap

    def create_pod(self, manifest):
        labels = manifest["metadata"]["labels"]
        pod = json.loads(json.dumps(manifest))
        pod["metadata"]["uid"] = f"uid-{len(self.created)}"
        self.created.append((labels["capstone/task-id"], int(labels["capstone/attempt"]), pod))
        self.pods[pod["metadata"]["name"]] = (labels["capstone/task-id"], int(labels["capstone/attempt"]))
        return pod

    def wait(self, names, timeout):
        self.waits.append((set(names), timeout))
        done = {}
        for name in names:
            task, attempt = self.pods[name]
            res = self.script(task, attempt)
            if res is None:                     # still running at the barrier deadline
                continue
            pod = next(p for t, a, p in self.created if p["metadata"]["name"] == name)
            term = {"reason": res["reason"], "exitCode": res["exit"], "startedAt": "2026-11-13T12:00:10Z",
                    "finishedAt": "2026-11-13T12:05:00Z"}
            pod["status"] = {"phase": "Failed" if res["exit"] else "Succeeded", "reason": res["pod_reason"],
                             "conditions": [{"type": "PodScheduled", "status": "True",
                                             "lastTransitionTime": "2026-11-13T12:00:01Z"}],
                             "containerStatuses": [{"name": pod["spec"]["containers"][0]["name"],
                                                    "image": "i", "imageID": "id",
                                                    "state": {"terminated": term}}]}
            pod["_log"] = res["log"]
            done[name] = pod
        return done, set(names) - set(done)

    def logs(self, name, container):
        return next((p["_log"] for t, a, p in self.created if p["metadata"]["name"] == name and "_log" in p),
                    "CAPSTONE_PEAK {\"anon_bytes\": 700000000}" if name in self.hung_logs else "")

    def delete_pod(self, name):
        self.deleted.append(name)

    def memory_pressure(self):
        return False

    def cleanup(self):
        pass


def make_engine(tmp_path, cluster, strategy=None, workload="checkm2", bins=4, overrides=(), db_bytes=None):
    data = tmp_path / "data"
    if workload == "checkm2":
        (data / "checkm2" / "bins").mkdir(parents=True)
        if db_bytes is not None:
            db = data / "checkm2" / "checkm2_database" / "CheckM2_database"
            db.mkdir(parents=True)
            (db / "a.dmnd").write_bytes(b"x" * db_bytes)
            (db / "b.json").write_bytes(b"y" * 10)
        for i in range(bins):
            (data / "checkm2" / "bins" / f"b{i}.fa").write_text(f">c\n{'ACGT' * (i + 1)}\n")
    config = cfg.load(ROOT, list(overrides))
    wf = load_workflow(ROOT / "workloads" / workload)
    if db_bytes is None:                       # warm-up only in the tests that ask for it
        wf = dataclasses.replace(wf, warmup_volumes=())
    instances = expand(wf, data)
    views = {i: v for i, (v, _) in task_views(instances, features=None, input_group=None).items()}
    run = Run.start(tmp_path, kind="run", workload=workload, strategy="test", collect_host_spec=False)
    strategy = strategy or NoAutoscaling(config["na"])
    return Engine(workflow=wf, instances=instances, views=views, strategy=strategy, config=config,
                  cluster=cluster, run=run, namespace="experiments", node_label=("workload", "experiment"),
                  data_node_dir="/capstone-data", data_dir=data), run


def lines(run, name):
    p = run.dir / name
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


class Fixed:
    """A strategy returning a fixed size and requested parallelism for every ready task."""
    name = "fixed"

    def __init__(self, parallelism, mem, bump=None):
        self.parallelism, self.mem, self.bump = parallelism, mem, bump

    def plan_round(self, ctx):
        ds = []
        for t in ctx.ready:
            mem = self.bump(t) if (self.bump and t.attempts) else self.mem
            ds.append(Decision(t.id, 1000, mem, "fixed"))
        return RoundPlan(self.parallelism, tuple(ds))

    def observe(self, results):
        pass


# --------------------------------------------------------------------------------------------

def test_na_runs_every_task_in_rounds_of_two(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster)
    summary = eng.run_all()
    assert summary == {"rounds": 2, "tasks": 4, "task_status": {"succeeded": 4}, "attempts": 4}
    assert [len(names) for names, _ in cluster.waits] == [2, 2]
    assert sorted(cluster.deleted) == sorted(p["metadata"]["name"] for _, _, p in cluster.created)
    rows = lines(run, "attempts.jsonl")
    assert [r["task_id"] for r in rows] == ["assess-b0", "assess-b1", "assess-b2", "assess-b3"]
    assert all(r["status"] == "succeeded" and r["task_status"] == "succeeded" for r in rows)
    assert all(r["failure_reason"] is None for r in rows)
    assert rows[0]["applied_memory_bytes"] == rows[0]["decided_memory_bytes"] == 2560 * MIB
    assert (run.logs_dir / f"{rows[0]['pod_name']}.log").read_text().startswith("CAPSTONE_MEASURE")


def test_barrier_deadline_is_largest_timeout_plus_grace(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, _ = make_engine(tmp_path, cluster)
    eng.run_all()
    assert cluster.waits[0][1] == 1800 + 120


def test_records_hold_raw_facts_and_classify_reproduces_status(tmp_path):
    cluster = FakeCluster(lambda t, a: oom() if t.endswith("b0") else ok())
    eng, run = make_engine(tmp_path, cluster, overrides=["engine.max_attempts=1"])
    eng.run_all()
    for r in lines(run, "attempts.jsonl"):
        assert classify(r).status == r["status"]
        for key in ("wrapper_final", "wrapper_peak_anon_max", "termination_reason", "exit_code",
                    "pod_phase", "pod_reason", "decided_memory_bytes", "applied_memory_bytes",
                    "submitted_at", "scheduled_at", "started_at", "finished_at", "enqueued_at"):
            assert key in r
    oomed = next(r for r in lines(run, "attempts.jsonl") if r["task_id"] == "assess-b0")
    assert oomed["wrapper_final"] is None and oomed["wrapper_peak_anon_max"] == 500000000
    assert oomed["termination_reason"] == "OOMKilled"


def test_only_the_engine_decides_what_fits_and_the_rest_is_deferred(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())                   # 5659 MiB free: two 2560 MiB fit
    eng, run = make_engine(tmp_path, cluster, strategy=Fixed(parallelism=8, mem=2560 * MIB))
    summary = eng.run_all()
    assert summary["rounds"] == 2
    dec = lines(run, "decisions.jsonl")
    first = [d for d in dec if d["round"] == 1]
    assert [d["action"] for d in first] == ["launched", "launched", "deferred", "deferred"]
    assert all(d["reason"] == "fixed" and "latency_ms" in d for d in dec)
    assert [d["memory_bytes"] for d in first] == [2560 * MIB] * 4          # never lowered


class PerTask:
    """A strategy with a fixed memory per task (MiB, by task-id suffix) and a large parallelism."""
    name = "per_task"

    def __init__(self, mib):
        self.mib = mib

    def plan_round(self, ctx):
        return RoundPlan(8, tuple(Decision(t.id, 1000, self.mib[t.id] * MIB, "per task") for t in ctx.ready))

    def observe(self, results):
        pass


def test_admission_stops_at_the_first_decision_that_does_not_fit(tmp_path):
    # 5659 MiB free: b0 (3000) fits; b1 (3000) does not fit the 2659 left; b2 (500) would, but
    # admission stops at b1 and never reorders the plan to fill the gap.
    cluster = FakeCluster(lambda t, a: ok())
    sizes = {"assess-b0": 3000, "assess-b1": 3000, "assess-b2": 500, "assess-b3": 500}
    eng, run = make_engine(tmp_path, cluster, strategy=PerTask(sizes))
    assert eng.run_all()["task_status"] == {"succeeded": 4}
    dec = lines(run, "decisions.jsonl")
    first = [(d["task"], d["action"]) for d in dec if d["round"] == 1]
    assert first == [("assess-b0", "launched"), ("assess-b1", "deferred"),
                     ("assess-b2", "deferred"), ("assess-b3", "deferred")]
    second = [(d["task"], d["action"]) for d in dec if d["round"] == 2]
    assert second == [("assess-b1", "launched"), ("assess-b2", "launched"), ("assess-b3", "launched")]
    assert not [d for d in dec if d["action"] in ("unschedulable", "failed_bump")]


def test_requested_parallelism_caps_admission(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, _ = make_engine(tmp_path, cluster, strategy=Fixed(parallelism=1, mem=100 * MIB))
    assert eng.run_all()["rounds"] == 4


def test_decision_larger_than_free_allocatable_is_unschedulable_without_a_pod(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, strategy=Fixed(2, 9000 * MIB), bins=2)
    summary = eng.run_all()
    assert summary["task_status"] == {"unschedulable": 2} and not cluster.created
    rows = lines(run, "attempts.jsonl")
    assert [r["status"] for r in rows] == ["unschedulable"] * 2
    assert all(r["pod_uid"] is None and r["applied_memory_bytes"] is None for r in rows)
    assert {d["action"] for d in lines(run, "decisions.jsonl")} == {"unschedulable"}


def test_oom_is_retried_at_the_same_size_then_fails_with_max_attempts(tmp_path):
    cluster = FakeCluster(lambda t, a: oom())
    eng, run = make_engine(tmp_path, cluster, bins=1,
                           overrides=["na.memory=1Gi", "engine.max_attempts=2"])
    summary = eng.run_all()
    assert summary["task_status"] == {"failed": 1} and summary["attempts"] == 2
    rows = lines(run, "attempts.jsonl")
    assert [(r["attempt"], r["status"], r["applied_memory_bytes"]) for r in rows] == [
        (1, "oom", 1024 * MIB), (2, "oom", 1024 * MIB)]
    assert [r["task_status"] for r in rows] == [None, "failed"]
    assert [r["failure_reason"] for r in rows] == [None, "max_attempts"]
    o = classify(rows[0])
    assert o.censored and o.target_censor_bound_bytes == 1024 * MIB and o.target_anon_peak_bytes is None


def test_oom_then_success_on_the_retry(tmp_path):
    cluster = FakeCluster(lambda t, a: oom() if a == 1 else ok())
    bump = lambda t: max(int(t.attempts[-1].applied_memory_bytes * 1.2),  # noqa: E731
                         t.attempts[-1].applied_memory_bytes + 100 * MIB)
    eng, run = make_engine(tmp_path, cluster, bins=1, strategy=Fixed(1, 1024 * MIB, bump))
    summary = eng.run_all()
    assert summary["task_status"] == {"succeeded": 1}
    rows = lines(run, "attempts.jsonl")
    assert [r["applied_memory_bytes"] // MIB for r in rows] == [1024, 1228]
    assert rows[1]["enqueued_at"] is not None and rows[1]["task_status"] == "succeeded"


def test_bump_above_allocatable_fails_the_task_without_a_pod(tmp_path):
    cluster = FakeCluster(lambda t, a: oom())
    eng, run = make_engine(tmp_path, cluster, bins=1, strategy=Fixed(1, 1024 * MIB, lambda t: 9000 * MIB))
    summary = eng.run_all()
    assert summary["task_status"] == {"failed": 1}
    rows = lines(run, "attempts.jsonl")
    assert [r["status"] for r in rows] == ["oom", "failed"]
    assert rows[1]["pod_uid"] is None and rows[1]["failure_reason"] == "bump_exceeds_allocatable"
    assert len(cluster.created) == 1
    assert lines(run, "decisions.jsonl")[-1]["action"] == "failed_bump"


@pytest.mark.parametrize("script,status,reason", [
    (lambda t, a: err(), "failed", "error"),
    (lambda t, a: {"reason": "Error", "exit": 137, "log": "", "pod_reason": "DeadlineExceeded"},
     "timeout", "timeout"),
    (lambda t, a: {"reason": None, "exit": None, "log": "", "pod_reason": "Evicted"}, "evicted", "evicted"),
])
def test_other_failures_are_not_retried(tmp_path, script, status, reason):
    cluster = FakeCluster(script)
    eng, run = make_engine(tmp_path, cluster, bins=1)
    eng.run_all()
    rows = lines(run, "attempts.jsonl")
    assert len(rows) == 1 and rows[0]["status"] == status
    assert rows[0]["task_status"] == "failed" and rows[0]["failure_reason"] == reason


def test_failed_task_skips_all_transitive_dependents_and_the_loop_ends(tmp_path):
    cluster = FakeCluster(lambda t, a: err())
    eng, run = make_engine(tmp_path, cluster, workload="dummy")      # small -> medium, large
    summary = eng.run_all()
    assert summary["task_status"] == {"failed": 1, "skipped_upstream_failed": 2}
    rows = lines(run, "attempts.jsonl")
    assert [(r["task_id"], r["status"]) for r in rows[:1]] == [("small", "failed")]
    assert {(r["task_id"], r["status"]) for r in rows[1:]} == {
        ("medium", "skipped_upstream_failed"), ("large", "skipped_upstream_failed")}
    assert all(r["pod_uid"] is None and r["task_status"] == "skipped_upstream_failed" for r in rows[1:])
    assert len(cluster.created) == 1


def test_dependencies_run_in_order_on_the_dummy_workflow(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, workload="dummy")
    eng.run_all()
    rounds = {}
    for r in lines(run, "attempts.jsonl"):
        rounds[r["task_id"]] = r["round"]
    assert rounds == {"small": 1, "medium": 2, "large": 2}


def test_empty_plan_with_ready_tasks_is_an_engine_error(tmp_path):
    class Empty(Fixed):
        def plan_round(self, ctx):
            return RoundPlan(1, ())
    eng, _ = make_engine(tmp_path, FakeCluster(lambda t, a: ok()), strategy=Empty(1, 1))
    with pytest.raises(EngineError, match="empty plan"):
        eng.run_all()


def test_decision_for_a_task_that_is_not_ready_is_an_engine_error(tmp_path):
    class Wrong(Fixed):
        def plan_round(self, ctx):
            return RoundPlan(1, (Decision("nope", 1000, MIB, "x"),))
    eng, _ = make_engine(tmp_path, FakeCluster(lambda t, a: ok()), strategy=Wrong(1, 1))
    with pytest.raises(EngineError, match="not ready"):
        eng.run_all()


def test_na_uses_resolved_resources_and_overrides(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, workload="dummy")
    eng.run_all()
    mem = {r["task_id"]: r["decided_memory_bytes"] // MIB for r in lines(run, "attempts.jsonl")}
    assert mem == {"small": 512, "medium": 512, "large": 768}       # defaults, task override
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, workload="dummy", overrides=["na.memory=300Mi", "na.cpu=500m"])
    eng.run_all()
    rows = lines(run, "attempts.jsonl")
    assert {r["decided_memory_bytes"] for r in rows} == {300 * MIB}
    assert {r["decided_cpu_millis"] for r in rows} == {500}


# ------------------------------------------------------------------------------ barrier deadline


def test_pod_still_running_at_the_barrier_deadline_is_a_timeout_and_not_retried(tmp_path):
    cluster = FakeCluster(lambda t, a: None if t.endswith("b0") else ok())
    eng, run = make_engine(tmp_path, cluster, bins=2)
    cluster.hung_logs.add(pod_name(run.run_id, "assess-b0", 1))
    summary = eng.run_all()
    rows = {r["task_id"]: r for r in lines(run, "attempts.jsonl")}
    assert rows["assess-b0"]["status"] == "timeout" and rows["assess-b0"]["pod_reason"] == "BarrierTimeout"
    assert rows["assess-b0"]["task_status"] == "failed" and rows["assess-b0"]["failure_reason"] == "timeout"
    assert rows["assess-b0"]["wrapper_peak_anon_max"] == 700000000      # log read from the live Pod
    assert rows["assess-b1"]["status"] == "succeeded"
    assert summary["task_status"] == {"failed": 1, "succeeded": 1}
    assert len(rows) == 2 and len(cluster.deleted) == 2                  # the hung Pod is deleted
    o = classify(rows["assess-b0"])
    assert o.status == "timeout" and not o.censored and o.target_anon_peak_bytes is None


# ------------------------------------------------------------------------------ input_group default


def test_input_group_defaults_to_the_input_sha256_and_the_hook_overrides(tmp_path):
    f = tmp_path / "a.fa"
    f.write_text(">c\nACGT\n")
    wf = load_workflow(ROOT / "workloads" / "checkm2")
    data = tmp_path / "data"
    (data / "checkm2" / "bins").mkdir(parents=True)
    (data / "checkm2" / "bins" / "a.fa").write_text(">c\nACGT\n")
    inst = expand(wf, data)
    view, row = task_views(inst, features=None, input_group=None)["assess-a"]
    assert view.input_group == view.input_sha256 == row["input_group"] == row["sha256"]
    assert len(view.input_sha256) == 64
    view2, _ = task_views(inst, features=None, input_group=lambda p: "g1")["assess-a"]
    assert view2.input_group == "g1" and view2.input_sha256 == view.input_sha256


# ------------------------------------------------------------------------------ warm-up


def test_warmup_runs_before_round_one_and_is_recorded(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, bins=2, db_bytes=3 * MIB)
    eng.run_all()
    first = cluster.created[0]
    assert first[0] == "warmup" and first[1] == 0 and len(cluster.created) == 3
    c = first[2]["spec"]["containers"][0]
    assert c["resources"]["limits"] == c["resources"]["requests"]
    assert parse_memory(c["resources"]["limits"]["memory"]) >= 3 * MIB + 10 + 256 * MIB   # files + margin
    assert "find /database -type f -exec cat {} + > /dev/null" in c["command"][-1]
    w = run.record["warmup"]
    assert w["status"] == "succeeded" and w["pod_uid"] == "uid-0"
    assert w["bytes"] == 3 * MIB + 10 and w["duration_s"] == 290.0
    assert json.loads((run.dir / "run.json").read_text())["warmup"] == w
    assert cluster.deleted[0] == first[2]["metadata"]["name"]
    # the warm-up is not a task: no attempt row
    assert [r["task_id"] for r in lines(run, "attempts.jsonl")] == ["assess-b0", "assess-b1"]


def test_warmup_failure_aborts_the_run_before_any_task_pod(tmp_path):
    cluster = FakeCluster(lambda t, a: err() if t == "warmup" else ok())
    eng, run = make_engine(tmp_path, cluster, bins=2, db_bytes=MIB)
    with pytest.raises(EngineError, match="warm-up failed"):
        eng.run_all()
    assert len(cluster.created) == 1 and run.record["warmup"]["status"] == "failed"
    assert not lines(run, "attempts.jsonl")


def test_warmup_that_does_not_fit_free_allocatable_aborts(tmp_path):
    cluster = FakeCluster(lambda t, a: ok(), free_mem=2 * MIB)
    eng, _ = make_engine(tmp_path, cluster, db_bytes=MIB)
    with pytest.raises(EngineError, match="warm-up needs"):
        eng.run_all()
    assert not cluster.created


def test_warmup_never_runs_for_a_workload_without_the_hook(tmp_path):
    cluster = FakeCluster(lambda t, a: ok())
    eng, run = make_engine(tmp_path, cluster, workload="dummy")
    eng.run_all()
    assert run.record["warmup"] is None and all(t != "warmup" for t, _, _ in cluster.created)
