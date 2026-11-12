"""Engine loop against a fake cluster: admission, deferral, retries, skip propagation, run files."""

import json
from pathlib import Path

import pytest

from scaler import config as cfg
from scaler.engine import Engine, EngineError, task_views
from scaler.measurement import classify
from scaler.runrecord import Run
from scaler.spec import expand, load_workflow
from scaler.strategy import Decision, NoAutoscaling, RoundPlan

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
            pod = next(p for t, a, p in self.created if p["metadata"]["name"] == name)
            term = {"reason": res["reason"], "exitCode": res["exit"], "startedAt": "2026-11-13T12:00:10Z",
                    "finishedAt": "2026-11-13T12:05:00Z"}
            pod["status"] = {"phase": "Failed" if res["exit"] else "Succeeded", "reason": res["pod_reason"],
                             "conditions": [{"type": "PodScheduled", "status": "True",
                                             "lastTransitionTime": "2026-11-13T12:00:01Z"}],
                             "containerStatuses": [{"name": "task", "image": "i", "imageID": "id",
                                                    "state": {"terminated": term}}]}
            pod["_log"] = res["log"]
            done[name] = pod
        return done, set()

    def logs(self, name, container):
        return next(p["_log"] for t, a, p in self.created if p["metadata"]["name"] == name and "_log" in p)

    def delete_pod(self, name):
        self.deleted.append(name)

    def memory_pressure(self):
        return False

    def cleanup(self):
        pass


def make_engine(tmp_path, cluster, strategy=None, workload="checkm2", bins=4, overrides=()):
    data = tmp_path / "data"
    if workload == "checkm2":
        (data / "checkm2" / "bins").mkdir(parents=True)
        for i in range(bins):
            (data / "checkm2" / "bins" / f"b{i}.fa").write_text(f">c\n{'ACGT' * (i + 1)}\n")
    config = cfg.load(ROOT, list(overrides))
    wf = load_workflow(ROOT / "workloads" / workload)
    instances = expand(wf, data)
    views = {i: v for i, (v, _) in task_views(instances, features=None, input_group=None).items()}
    run = Run.start(tmp_path, kind="run", workload=workload, strategy="test", collect_host_spec=False)
    strategy = strategy or NoAutoscaling(config["na"])
    return Engine(workflow=wf, instances=instances, views=views, strategy=strategy, config=config,
                  cluster=cluster, run=run, namespace="experiments", node_label=("workload", "experiment"),
                  data_node_dir="/capstone-data"), run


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
