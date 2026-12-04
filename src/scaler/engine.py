"""Round-based engine: plan a round, admit and launch its Pods, wait for all of them (barrier),
observe, update the strategy, repeat until no task is ready or waiting for a retry.

Workload-agnostic: everything about a workload comes from the Workflow, its task instances and
the optional features hook. The engine decides what fits (strategies only propose), never lowers
a decided size, and records raw facts; `measurement.classify` derives every status.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from scaler import pods as podmod
from scaler.measurement import BARRIER_TIMEOUT, classify, parse_wrapper_output
from scaler.runrecord import Run, iso, utcnow
from scaler.spec import TaskInstance, Workflow
from scaler.strategy import Decision, RoundContext, RoundPlan, Strategy, TaskResult, TaskView
from scaler.units import parse_cpu_millis, parse_memory

log = logging.getLogger(__name__)

RETRIED = {"oom"}                       # the only status that is retried (Dataset contract)
FAILURE_REASON = {"oom": "max_attempts", "evicted": "evicted", "timeout": "timeout", "failed": "error"}


class EngineError(RuntimeError):
    pass


class Cluster(Protocol):
    def capacity(self) -> tuple[int, int, int, int]: ...
    def create_pod(self, manifest: dict) -> dict: ...
    def wait(self, names: set[str], timeout: float) -> tuple[dict[str, dict], set[str]]: ...
    def logs(self, name: str, container: str) -> str: ...
    def delete_pod(self, name: str) -> None: ...
    def memory_pressure(self) -> bool: ...
    def cleanup(self) -> None: ...


@dataclass
class TaskState:
    instance: TaskInstance
    view: TaskView
    attempts: list[TaskResult] = field(default_factory=list)
    final: str | None = None            # succeeded / failed / unschedulable / skipped_upstream_failed
    failure_reason: str | None = None
    enqueued_at: dt.datetime | None = None

    @property
    def done(self) -> bool:
        return self.final is not None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def task_views(
    instances: list[TaskInstance],
    *,
    features: Callable[[Path], dict] | None,
    input_group: Callable[[Path], str] | None,
) -> dict[str, tuple[TaskView, dict]]:
    """TaskView and the tasks.jsonl row of every instance. Feature errors abort the run."""
    out = {}
    for inst in instances:
        feats: dict = {}
        sha = group = path = None
        row: dict = {"task_id": inst.id, "path": None, "host_path": None, "sha256": None,
                     "size_bytes": None, "features": {}, "input_group": None}
        if inst.item is not None:
            host = inst.item.host_path
            sha = sha256_file(host)
            feats = features(host) if features else {}
            group = input_group(host) if input_group else sha
            path = inst.item.path
            row.update(path=path, host_path=str(host), sha256=sha, size_bytes=host.stat().st_size,
                       features=feats, input_group=group)
        view = TaskView(id=inst.id, task=inst.task, input_path=path, input_sha256=sha, input_group=group,
                        features=feats, resolved_cpu_millis=parse_cpu_millis(inst.resources["cpu"]),
                        resolved_memory_bytes=parse_memory(inst.resources["memory"]))
        out[inst.id] = (view, row)
    return out


class Engine:
    def __init__(self, *, workflow: Workflow, instances: list[TaskInstance], views: dict[str, TaskView],
                 strategy: Strategy, config: dict, cluster: Cluster, run: Run, namespace: str,
                 node_label: tuple[str, str], data_node_dir: str, data_dir: Path | None = None,
                 clock: Callable[[], dt.datetime] = utcnow):
        self.workflow, self.strategy, self.config = workflow, strategy, config
        self.cluster, self.run, self.namespace = cluster, run, namespace
        self.node_label, self.data_node_dir, self.clock = node_label, data_node_dir, clock
        self.data_dir = data_dir            # host side of WORKLOAD_DATA_DIR (warm-up file sizes)
        self.states = {i.id: TaskState(i, views[i.id]) for i in instances}
        self.order = [i.id for i in instances]
        self.dependents: dict[str, list[str]] = {i.id: [] for i in instances}
        for i in instances:
            for d in i.dependencies:
                self.dependents[d].append(i.id)
        self.history: list[TaskResult] = []
        self.round = 0
        self.max_attempts = int(config["engine"]["max_attempts"])
        self.grace = int(config["engine"]["barrier_grace_seconds"])
        now = self.clock()
        for s in self.states.values():
            if not s.instance.dependencies:
                s.enqueued_at = now

    # ------------------------------------------------------------------ queue

    def ready(self) -> list[TaskState]:
        return [self.states[t] for t in self.order
                if not self.states[t].done
                and all(self.states[d].final == "succeeded" for d in self.states[t].instance.dependencies)]

    def _view(self, s: TaskState) -> TaskView:
        return TaskView(**{**s.view.__dict__, "attempts": tuple(s.attempts)})

    def _record(self, result: TaskResult, s: TaskState) -> None:
        """Write the attempt record; task_status / failure_reason only on the task's last record."""
        rec = dict(result.raw)
        last = s.done
        rec["task_status"] = s.final if last else None
        rec["failure_reason"] = s.failure_reason if last else None
        self.run.add_attempt(rec)
        self.history.append(result)

    def _no_pod_result(self, s: TaskState, status: str, attempt: int,
                       decision: Decision | None) -> TaskResult:
        now = self.clock()
        raw = self._identity(s, attempt, decision)
        raw.update(status=status, pod_name=None, pod_uid=None, applied_cpu_millis=None,
                   applied_memory_bytes=None, enqueued_at=iso(s.enqueued_at), submitted_at=None,
                   scheduled_at=None, started_at=None, finished_at=iso(now))
        return self._result(s, raw, status, None, now)

    def _identity(self, s: TaskState, attempt: int, d: Decision | None) -> dict:
        v = s.view
        return {"run_id": self.run.run_id, "strategy": self.strategy.name, "task_id": s.instance.id,
                "task": s.instance.task, "attempt": attempt, "round": self.round,
                "input_path": v.input_path, "input_sha256": v.input_sha256,
                "input_group": v.input_group, "features": v.features,
                "decided_cpu_millis": d.cpu_millis if d else None,
                "decided_memory_bytes": d.memory_bytes if d else None}

    def _result(self, s: TaskState, raw: dict, status: str, outcome,
                finished: dt.datetime | None) -> TaskResult:
        def when(key: str) -> dt.datetime | None:
            v = raw.get(key)
            return None if v is None else dt.datetime.fromisoformat(v)
        return TaskResult(
            run_id=self.run.run_id, task_id=s.instance.id, attempt=raw["attempt"], round=self.round,
            status=status, decided_cpu_millis=raw["decided_cpu_millis"],
            decided_memory_bytes=raw["decided_memory_bytes"], applied_cpu_millis=raw["applied_cpu_millis"],
            applied_memory_bytes=raw["applied_memory_bytes"], pod_name=raw["pod_name"],
            pod_uid=raw["pod_uid"], outcome=outcome, enqueued_at=when("enqueued_at"),
            submitted_at=when("submitted_at"), scheduled_at=when("scheduled_at"),
            started_at=when("started_at"), finished_at=finished or when("finished_at"),
            features=s.view.features, raw=raw)

    def _after_final(self, s: TaskState) -> None:
        """Called after the task's last record is written: wake or skip its dependents."""
        if s.final != "succeeded":
            self._skip_dependents(s.instance.id)
            return
        for dep in self.dependents[s.instance.id]:
            d = self.states[dep]
            if d.enqueued_at is None and all(self.states[x].final == "succeeded"
                                             for x in d.instance.dependencies):
                d.enqueued_at = self.clock()

    def _skip_dependents(self, task_id: str) -> None:
        for dep in self.dependents[task_id]:
            d = self.states[dep]
            if d.done:
                continue
            d.final = "skipped_upstream_failed"
            self._record(self._no_pod_result(d, "skipped_upstream_failed", 1, None), d)
            self._skip_dependents(dep)

    # ------------------------------------------------------------------ admission

    def _log_decision(self, d: Decision, s: TaskState, action: str, latency_ms: float) -> None:
        self.run.append("decisions.jsonl", {
            "round": self.round, "task": d.task_id, "attempt": len(s.attempts) + 1,
            "cpu": d.cpu_millis, "memory_bytes": d.memory_bytes, "reason": d.reason,
            "predicted_memory_bytes": d.predicted_bytes,
            "latency_ms": round(latency_ms, 3), "action": action})

    def admit(self, plan: RoundPlan, ready: list[TaskState], capacity: tuple[int, int, int, int],
              latency_ms: float) -> list[tuple[Decision, TaskState]]:
        """Pods to create this round. Unschedulable / bump-too-large tasks are finished here."""
        _, _, free_cpu, free_mem = capacity
        by_id = {s.instance.id: s for s in ready}
        seen: set[str] = set()
        for d in plan.decisions:
            if d.task_id not in by_id or d.task_id in seen:
                raise EngineError(f"strategy {self.strategy.name!r} returned a decision for "
                                  f"{d.task_id!r}, which is not ready or is listed twice")
            if d.cpu_millis <= 0 or d.memory_bytes <= 0:
                raise EngineError(f"decision for {d.task_id!r} has a non-positive size: {d}")
            seen.add(d.task_id)
        left_cpu, left_mem = free_cpu, free_mem
        admitted: list[tuple[Decision, TaskState]] = []
        stopped = False
        limit = max(1, plan.parallelism)
        for d in plan.decisions:
            s = by_id[d.task_id]
            if d.cpu_millis > free_cpu or d.memory_bytes > free_mem:
                attempt = len(s.attempts) + 1
                if attempt == 1:
                    action, final, reason = "unschedulable", "unschedulable", None
                else:
                    action, final, reason = "failed_bump", "failed", "bump_exceeds_allocatable"
                self._log_decision(d, s, action, latency_ms)
                s.final, s.failure_reason = final, reason
                self._record(self._no_pod_result(s, "unschedulable" if attempt == 1 else "failed",
                                                 attempt, d), s)
                self._after_final(s)
                continue
            fits = d.cpu_millis <= left_cpu and d.memory_bytes <= left_mem
            if stopped or not fits or len(admitted) >= limit:
                stopped = True
                self._log_decision(d, s, "deferred", latency_ms)
                continue
            left_cpu -= d.cpu_millis
            left_mem -= d.memory_bytes
            admitted.append((d, s))
            self._log_decision(d, s, "launched", latency_ms)
        return admitted

    # ------------------------------------------------------------------ one round

    def _launch(self, admitted: list[tuple[Decision, TaskState]]
                ) -> dict[str, tuple[Decision, TaskState, dict, dt.datetime]]:
        launched = {}
        timeout = self.workflow.timeout_seconds
        for d, s in admitted:
            attempt = len(s.attempts) + 1
            manifest = podmod.build_pod(
                self.workflow, s.instance, run_id=self.run.run_id, strategy=self.strategy.name,
                attempt=attempt, cpu_millis=d.cpu_millis, memory_bytes=d.memory_bytes,
                namespace=self.namespace, node_label=self.node_label,
                data_node_dir=self.data_node_dir, timeout_seconds=timeout)
            submitted = self.clock()
            created = self.cluster.create_pod(manifest)
            launched[created["metadata"]["name"]] = (d, s, created, submitted)
            log.info("round %d: launched %s attempt %d (cpu %dm, memory %d MiB)", self.round,
                     s.instance.id, attempt, d.cpu_millis, d.memory_bytes // 2**20)
        return launched

    def _observe(self, name: str, d: Decision, s: TaskState, created: dict, submitted: dt.datetime,
                 pod: dict | None) -> TaskResult:
        from scaler import kube
        attempt = len(s.attempts) + 1
        spec_res = created["spec"]["containers"][0]["resources"]["limits"]
        raw = self._identity(s, attempt, d)
        raw.update(
            pod_name=name, pod_uid=created["metadata"]["uid"],
            applied_cpu_millis=parse_cpu_millis(spec_res["cpu"]),
            applied_memory_bytes=parse_memory(spec_res["memory"]),
            enqueued_at=iso(s.enqueued_at), submitted_at=iso(submitted))
        # Also for a Pod still running at the barrier deadline: its progress lines are kept.
        log_text = self.cluster.logs(name, podmod.CONTAINER)
        (self.run.logs_dir / f"{name}.log").write_text(log_text)
        wrapper = parse_wrapper_output(log_text)
        if pod is not None:
            term = kube.container_termination(pod, podmod.CONTAINER)
            raw.update(node=term["node"], image=term["image"], image_id=term["image_id"],
                       scheduled_at=iso(term["scheduled_at"]), started_at=iso(term["started_at"]),
                       finished_at=iso(term["finished_at"]), pod_phase=term["phase"],
                       pod_reason=term["pod_reason"], termination_reason=term["reason"],
                       exit_code=term["exit_code"])
        else:  # barrier deadline passed: nothing but the Pod's existence is known
            raw.update(pod_phase=None, pod_reason=BARRIER_TIMEOUT, termination_reason=None,
                       exit_code=None, scheduled_at=None, started_at=None, finished_at=iso(self.clock()))
        raw.update(wrapper_final=wrapper.final, wrapper_peak_anon_max=wrapper.progress_anon_max,
                   wrapper_malformed_lines=wrapper.malformed_lines, prom_cpu_seconds=None)
        outcome = classify(raw)
        raw["status"] = outcome.status
        return self._result(s, raw, outcome.status, outcome, None)

    def _settle(self, s: TaskState, result: TaskResult) -> None:
        s.attempts.append(result)
        attempt = result.attempt
        if result.status == "succeeded":
            s.final = "succeeded"
        elif result.status in RETRIED and attempt < self.max_attempts:
            s.enqueued_at = result.finished_at or self.clock()
        else:
            s.final, s.failure_reason = "failed", FAILURE_REASON.get(result.status, "error")
        self._record(result, s)
        if s.done:
            self._after_final(s)

    def run_round(self) -> None:
        ready = self.ready()
        self.round += 1
        free = self.cluster.capacity()
        ctx = RoundContext(
            round=self.round, ready=tuple(self._view(s) for s in ready), free_cpu_millis=free[2],
            free_memory_bytes=free[3], allocatable_cpu_millis=free[0], allocatable_memory_bytes=free[1],
            history=tuple(self.history), params=self.config.get(self.strategy.name, {}))
        t0 = time.perf_counter()
        plan = self.strategy.plan_round(ctx)
        latency_ms = (time.perf_counter() - t0) * 1000
        if not plan.decisions:
            raise EngineError(f"strategy {self.strategy.name!r} returned an empty plan while "
                              f"{len(ready)} task(s) are ready")
        admitted = self.admit(plan, ready, free, latency_ms)
        if not admitted:
            return  # every decision was finished as unschedulable / failed_bump (the first one that
            # fits alone is always admitted, so this cannot be a stall)
        launched = self._launch(admitted)
        deadline = self.workflow.timeout_seconds + self.grace
        done, missing = self.cluster.wait(set(launched), deadline)
        results = []
        for name, (d, s, created, submitted) in launched.items():
            result = self._observe(name, d, s, created, submitted, done.get(name))
            self._settle(s, result)
            results.append(result)
            self.cluster.delete_pod(name)
            log.info("round %d: %s attempt %d -> %s", self.round, s.instance.id, result.attempt,
                     result.status)
        if missing:
            log.warning("round %d: %d Pod(s) passed the barrier deadline", self.round, len(missing))
        if self.cluster.memory_pressure():
            self.run.append("events.jsonl", {"at": iso(self.clock()), "round": self.round,
                                             "event": "MemoryPressure", "status": "True"})
        for r in results:
            if r.status == "evicted":
                self.run.append("events.jsonl", {"at": iso(self.clock()), "round": self.round,
                                                 "event": "Evicted", "pod": r.pod_name})
        self.strategy.observe(results)

    # ------------------------------------------------------------------ warm-up

    def warmup_bytes(self) -> int:
        """Total size of the files under the workflow's warm-up volumes (host side)."""
        if self.data_dir is None:
            raise EngineError("the workflow has a warm-up but the engine was given no data dir")
        total = 0
        for name in self.workflow.warmup_volumes:
            root = Path(self.data_dir) / self.workflow.volumes[name].data_path
            total += sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
        return total

    def warmup(self) -> None:
        """Read the warm-up volumes into the page cache before round 1; abort the run on failure.

        The Pod is terminal (and deleted) before round 1, so it never counts against free
        Allocatable. Result: run.json `warmup` = {duration_s, bytes, pod_uid, status}.
        """
        from scaler import kube
        size = self.warmup_bytes()
        limit = size + parse_memory(self.config["engine"]["warmup_margin"])
        free = self.cluster.capacity()
        record = {"duration_s": None, "bytes": size, "pod_uid": None, "status": "failed"}
        self.run.record["warmup"] = record
        if limit > free[3]:
            self.run.save()
            raise EngineError(f"warm-up needs {limit // 2**20} MiB but only {free[3] // 2**20} MiB "
                              "of Allocatable is free")
        manifest = podmod.build_warmup_pod(
            self.workflow, run_id=self.run.run_id, strategy=self.strategy.name, memory_bytes=limit,
            namespace=self.namespace, node_label=self.node_label, data_node_dir=self.data_node_dir,
            timeout_seconds=self.workflow.timeout_seconds)
        submitted = self.clock()
        created = self.cluster.create_pod(manifest)
        name = created["metadata"]["name"]
        record["pod_uid"] = created["metadata"]["uid"]
        log.info("warm-up: reading %d MiB (Pod %s)", size // 2**20, name)
        done, _ = self.cluster.wait({name}, self.workflow.timeout_seconds + self.grace)
        pod = done.get(name)
        if pod is not None:
            term = kube.container_termination(pod, podmod.WARMUP_CONTAINER)
            start, end = term["started_at"] or submitted, term["finished_at"] or self.clock()
            record["duration_s"] = round((end - start).total_seconds(), 3)
            record["status"] = ("succeeded" if term["exit_code"] == 0 and term["reason"] == "Completed"
                                else "failed")
            record["detail"] = {"reason": term["reason"], "exit_code": term["exit_code"],
                                "pod_reason": term["pod_reason"]}
        else:
            record["status"] = "timeout"
        self.cluster.delete_pod(name)
        self.run.save()
        if record["status"] != "succeeded":
            raise EngineError(f"warm-up {record['status']}: {record.get('detail')}")

    def run_all(self) -> dict:
        if self.workflow.warmup_volumes:
            self.warmup()
        while self.ready():
            self.run_round()
        counts: dict[str, int] = {}
        for s in self.states.values():
            counts[s.final or "unfinished"] = counts.get(s.final or "unfinished", 0) + 1
        return {"rounds": self.round, "tasks": len(self.states), "task_status": counts,
                "attempts": len(self.history)}
