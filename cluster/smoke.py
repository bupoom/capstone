"""Smoke test of the cluster and the measurement layer: three dummy Pods on the agent node.

  ok        within limits            -> must succeed; wrapper line present
  oom       memory above its limit   -> must be detected as OOM (Step 1 rule) and censored
  throttle  CPU-bound, 500m limit    -> must complete; CFS throttling > 0 (wrapper and Prometheus)

Every smoke run is a real run: runs/<run-id>/ with run.json, attempts.jsonl, logs/ and a
Prometheus export in metrics/. Pod names contain the run id and Prometheus series are selected
by Pod uid within each Pod's lifetime, so a re-run can never pick up an earlier run's series
(O1). Runs with the project .venv (needs the kubernetes client); configuration comes from the
environment exported by cluster/lib.sh.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from scaler import kube
from scaler.measurement import classify_attempt, inject_wrapper, parse_wrapper_output
from scaler.prometheus import (
    Prometheus,
    container_selector,
    export_run_metrics,
    parse_duration_seconds,
)
from scaler.runrecord import Run, pod_labels
from scaler.spec import load_workflow
from scaler.units import parse_memory

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "stress"
STRATEGY = "smoke"
STRESS_COMMAND = ["python", "/app/stress.py"]
DUMMY_IMAGE = load_workflow(ROOT / "workloads" / "dummy").image
# cAdvisor refreshes every ~5-8 s; give Prometheus time to scrape a Pod's last sample.
METRICS_WAIT_SECONDS = 90
WINDOW_SLACK = dt.timedelta(seconds=30)
# Before the run export, wait this long after the last Pod finished, so Prometheus has
# scraped cAdvisor's final samples (housekeeping 5 s + jitter + scrape interval).
EXPORT_SETTLE = dt.timedelta(seconds=20)


@dataclass
class Case:
    name: str
    args: list[str]
    cpu_limit: str
    memory_limit: str
    expect_status: str
    result: dict = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)


CASES = [
    Case("ok", ["--mem-mb", "200", "--cpu-seconds", "10", "--hold-seconds", "20"],
         cpu_limit="1", memory_limit="400Mi", expect_status="succeeded"),
    # Ramps towards 512 MiB over 60 s, so it crosses the 256Mi limit after ~30 s.
    Case("oom", ["--mem-mb", "512", "--ramp-seconds", "60"],
         cpu_limit="1", memory_limit="256Mi", expect_status="oom"),
    # 15 CPU-seconds on one worker under a 500m limit: ~30 s wall, throttled throughout.
    Case("throttle", ["--cpu-seconds", "15", "--cpu-workers", "1"],
         cpu_limit="500m", memory_limit="128Mi", expect_status="succeeded"),
]


def pod_name(case: Case, run_id: str) -> str:
    return f"smoke-{case.name}-{run_id}"


def pod_manifest(case: Case, run_id: str, namespace: str, label_key: str, label_value: str) -> dict:
    resources = {"cpu": case.cpu_limit, "memory": case.memory_limit}
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": pod_name(case, run_id), "namespace": namespace,
            "labels": {"app": "smoke", **pod_labels(run_id, case.name, 1, STRATEGY)},
        },
        "spec": {
            "restartPolicy": "Never",
            "nodeSelector": {label_key: label_value},
            "tolerations": [
                {"key": label_key, "operator": "Equal", "value": label_value, "effect": "NoSchedule"}
            ],
            "containers": [{
                "name": CONTAINER,
                "image": DUMMY_IMAGE,
                "imagePullPolicy": "Never",
                # requests == limits: Guaranteed QoS (the init container matches it).
                "resources": {"requests": resources, "limits": resources},
            }],
        },
    }
    return inject_wrapper(pod, CONTAINER, [*STRESS_COMMAND, *case.args])


def stress_result(log: str) -> dict | None:
    """The dummy's own JSON line (the last line that is a JSON object)."""
    for line in reversed(log.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                return None
    return None


def wait_window_series(prom: Prometheus, metric: str, selector: str, start: dt.datetime,
                       end: dt.datetime, step: float) -> tuple[float | None, set[str]]:
    deadline = time.monotonic() + METRICS_WAIT_SECONDS
    while True:
        now = dt.datetime.now(dt.UTC)
        value, uids = prom.max_over_window(metric, selector, start, min(end, now), step)
        if value is not None or time.monotonic() >= deadline:
            return value, uids
        time.sleep(3)


def evaluate(case: Case, pod: dict, *, api, prom: Prometheus, run: Run, namespace: str,
             agent_node: str, step: float, image_record: dict | None) -> None:
    name = pod["metadata"]["name"]
    term = kube.container_termination(pod, CONTAINER)
    log = kube.pod_logs(api, namespace, name, CONTAINER)
    (run.logs_dir / f"{name}.log").write_text(log)
    wrapper = parse_wrapper_output(log)

    start = (term["started_at"] or term["created_at"]) - dt.timedelta(seconds=5)
    end = (term["finished_at"] or dt.datetime.now(dt.UTC)) + WINDOW_SLACK
    sel = container_selector(namespace, name, term["uid"], CONTAINER)

    prom_cpu = None
    if wrapper.final is None:  # flagged fallback: final counters are under-reported here
        prom_cpu, _ = wait_window_series(prom, "container_cpu_usage_seconds_total", sel, start, end, step)
    outcome = classify_attempt(termination_reason=term["reason"], exit_code=term["exit_code"],
                               wrapper=wrapper, prometheus_cpu_seconds=prom_cpu)

    working_set, ws_uids = wait_window_series(
        prom, "container_memory_working_set_bytes", sel, start, end, step)
    swap, _ = prom.max_over_window("container_memory_swap", sel, start, end, step)
    prom_throttled, _ = prom.max_over_window(
        "container_cpu_cfs_throttled_periods_total", sel, start, end, step)
    stress = stress_result(log)
    limit = parse_memory(case.memory_limit)

    case.result = {
        "pod": name, "uid": term["uid"], "phase": term["phase"], "reason": term["reason"],
        "node": term["node"], "outcome": outcome, "limit": limit, "stress": stress,
        "prom_working_set": working_set, "prom_swap": swap, "prom_throttled": prom_throttled,
        "memory_max": (wrapper.final or {}).get("memory_max"), "finished_at": term["finished_at"],
    }
    run.add_attempt({
        "task_id": case.name, "attempt": 1, "pod": name, "uid": term["uid"],
        "node": term["node"], "image": term["image"], "image_id": term["image_id"],
        "memory_limit_bytes": limit, "cpu_limit": case.cpu_limit,
        "created_at": kube_iso(term["created_at"]), "scheduled_at": kube_iso(term["scheduled_at"]),
        "started_at": kube_iso(term["started_at"]), "finished_at": kube_iso(term["finished_at"]),
        "wrapper": wrapper.final, "wrapper_progress_anon_max": wrapper.progress_anon_max,
        **outcome.to_dict(),
    })

    f = case.failures
    if outcome.status != case.expect_status:
        f.append(f"status {outcome.status} (reason {term['reason']}, exit {outcome.exit_code}), "
                 f"expected {case.expect_status}")
    if term["node"] != agent_node:
        f.append(f"ran on {term['node']}, expected {agent_node}")
    if image_record and term["image_id"]:
        known = [image_record.get("agent_image_id"), *image_record.get("agent_repo_digests", [])]
        if not any(k and (k in term["image_id"] or term["image_id"] in k) for k in known):
            f.append(f"Pod ran image {term['image_id']}, recorded import was {known}")
    if working_set is None:
        f.append("Prometheus has no container_memory_working_set_bytes series for this Pod uid")
    elif ws_uids != {term["uid"]}:
        f.append(f"Prometheus series from other Pod instances matched: {sorted(ws_uids)}")
    if swap is None:
        f.append("Prometheus has no container_memory_swap series for this Pod uid")
    elif swap != 0:
        f.append(f"container used swap: {swap:.0f} bytes (O5)")
    if outcome.swap_peak_bytes not in (None, 0):
        f.append(f"wrapper reports memory.swap.peak = {outcome.swap_peak_bytes}")
    if outcome.anon_peak_bytes is None:
        f.append("no anon peak (no wrapper line and no CAPSTONE_PEAK line)")
    elif outcome.anon_peak_bytes > limit:
        f.append(f"anon peak {outcome.anon_peak_bytes} above the limit {limit}")

    if case.expect_status == "succeeded":
        if not outcome.wrapper_line:
            f.append("no CAPSTONE_MEASURE line for a successful Pod")
        if case.result["memory_max"] != limit:
            f.append(f"wrapper read memory.max {case.result['memory_max']}, expected the container "
                     f"limit {limit}: it is not reading the container's own cgroup")
        if stress is None:
            f.append("no JSON result line from the dummy")
    if case.name == "ok" and (outcome.anon_peak_bytes or 0) < 200 * 2**20:
        f.append(f"anon peak {outcome.anon_peak_bytes} below the 200 MiB the dummy allocated")
    if case.name == "oom" and not outcome.censored:
        f.append("OOM attempt is not censored")
    if case.name == "throttle":
        if not outcome.nr_throttled:
            f.append("wrapper reports no CFS throttling for a CPU-limited busy loop")
        if not prom_throttled:
            f.append("Prometheus reports no CFS throttling for a CPU-limited busy loop")


def kube_iso(t: dt.datetime | None) -> str | None:
    return None if t is None else t.isoformat()


def mib(value: float | int | None) -> str:
    return "-" if value is None else f"{value / 2**20:.1f}"


def print_summary(cases: list[Case]) -> None:
    header = (f"{'CASE':<9} {'STATUS':<10} {'REASON':<10} {'OOM BY':<20} {'CENS':<5} {'LINE':<5} "
              f"{'ANON MiB':>9} {'MEM.PEAK':>9} {'PROM WS':>8} {'CPU s':>7} {'CPU SRC':<10} RESULT")
    print()
    print(header)
    print("-" * len(header))
    for case in cases:
        r = case.result
        o = r.get("outcome")
        if o is None:
            print(f"{case.name:<9} {'-':<10} {'-':<10} {'-':<20} {'-':<5} {'-':<5} {'-':>9} {'-':>9} "
                  f"{'-':>8} {'-':>7} {'-':<10} FAIL")
            continue
        cpu = "-" if o.cpu_usage_seconds is None else f"{o.cpu_usage_seconds:.2f}"
        print(f"{case.name:<9} {o.status:<10} {r['reason'] or '-':<10} "
              f"{','.join(o.oom_signals) or '-':<20} {str(o.censored):<5} {str(o.wrapper_line):<5} "
              f"{mib(o.anon_peak_bytes):>9} {mib(o.memory_peak_bytes):>9} {mib(r['prom_working_set']):>8} "
              f"{cpu:>7} {o.cpu_source or '-':<10} {'FAIL' if case.failures else 'PASS'}")
    for case in cases:
        o = case.result.get("outcome")
        if case.name == "throttle" and o is not None:
            print(f"throttle CFS throttling: wrapper {o.nr_throttled} of {o.nr_periods} periods "
                  f"({o.throttled_seconds} s); Prometheus last sample {case.result['prom_throttled']}")
        if case.name == "oom" and o is not None:
            print(f"oom: anon peak source {o.anon_peak_source} (lower bound), oom_kill={o.oom_kill}")
    for case in cases:
        for failure in case.failures:
            print(f"FAIL {case.name}: {failure}", file=sys.stderr)


def main() -> int:
    namespace = os.environ["EXPERIMENTS_NAMESPACE"]
    agent_node = os.environ["AGENT_NODE"]
    label_key, label_value = os.environ["EXPERIMENT_NODE_LABEL"].split("=", 1)
    timeout = int(os.environ["SMOKE_POD_TIMEOUT_SECONDS"])
    step = parse_duration_seconds(os.environ["PROM_SCRAPE_INTERVAL"])
    image = DUMMY_IMAGE

    api = kube.api_client(os.environ["KUBE_CONTEXT"])
    prom = Prometheus(api, os.environ["MONITORING_NAMESPACE"], os.environ["PROM_SERVICE"])
    run = Run.start(ROOT, kind="smoke", workload="dummy", strategy=STRATEGY,
                    strategy_params={c.name: {"cpu": c.cpu_limit, "memory": c.memory_limit,
                                              "args": c.args} for c in CASES},
                    images=[image])
    image_record = run.record["images"].get(image)
    if image_record is None:
        print(f"WARNING: no import record for {image} (run 'make build-dummy')", file=sys.stderr)
    print(f"==> run {run.run_id} -> {run.dir.relative_to(ROOT)}")
    selector = f"capstone/run-id={run.run_id}"
    started = dt.datetime.now(dt.UTC)
    names = {pod_name(c, run.run_id): c for c in CASES}
    status, failed = "failed", ["aborted"]
    try:
        for case in CASES:
            kube.create_pod(api, namespace, pod_manifest(case, run.run_id, namespace, label_key, label_value))
            print(f"==> started {pod_name(case, run.run_id)}: {' '.join(case.args)} "
                  f"(limits cpu={case.cpu_limit}, memory={case.memory_limit})")
        done, missing = kube.wait_for_terminal(api, namespace, selector, set(names), timeout)
        for name in sorted(missing):
            names[name].failures.append(f"did not finish within {timeout}s")
        for name, pod in sorted(done.items()):
            case = names[name]
            try:
                evaluate(case, pod, api=api, prom=prom, run=run, namespace=namespace,
                         agent_node=agent_node, step=step, image_record=image_record)
            except Exception as exc:  # report every case, then fail
                case.failures.append(f"evaluation error: {exc!r}")
            print(f"==> {name}: {case.result.get('outcome').status if case.result.get('outcome') else '?'}")

        finished = [t for c in CASES if (t := c.result.get("finished_at"))]
        if finished:
            wait = (max(finished) + EXPORT_SETTLE - dt.datetime.now(dt.UTC)).total_seconds()
            if wait > 0:
                time.sleep(wait)
        ended = dt.datetime.now(dt.UTC)
        uids = {c.result["uid"] for c in CASES if c.result.get("uid")}
        export_failures = []
        try:
            export = export_run_metrics(prom, run_id=run.run_id, namespace=namespace,
                                        start=started - dt.timedelta(seconds=5), end=ended, step_s=step,
                                        out_dir=run.metrics_dir, expected_uids=uids)
        except Exception as exc:
            export = {"error": repr(exc), "expected_pods_missing": [],
                      "metrics": {"container_memory_working_set_bytes": {"pods": len(uids)}}}
            export_failures.append(f"export error: {exc!r}")
        run.record["metrics_export"] = export
        if export["expected_pods_missing"]:
            export_failures.append(
                f"kube_pod_labels has no series for uids {export['expected_pods_missing']}")
        ws = export["metrics"]["container_memory_working_set_bytes"]
        if ws["pods"] != len(uids):
            export_failures.append(f"export has working-set series for {ws['pods']} of {len(uids)} Pods")
        print_summary(CASES)
        print(f"metrics export: {json.dumps({m: v.get('rows') for m, v in export['metrics'].items()})}")
        for failure in export_failures:
            print(f"FAIL export: {failure}", file=sys.stderr)
        failed = [c.name for c in CASES if c.failures] + (["export"] if export_failures else [])
        status = "failed" if failed else "passed"
    finally:
        kube.delete_pods(api, namespace, selector)
        run.finish(status)
        print(f"==> smoke Pods deleted; run record {run.dir.relative_to(ROOT)}/run.json ({status})")

    if status != "passed":
        print(f"ERROR: smoke test failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("smoke test passed (3/3 + export)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
