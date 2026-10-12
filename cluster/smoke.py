"""Smoke test: three dummy Pods on the agent node, checked against Prometheus.

  ok        within limits            -> must end Succeeded
  oom       memory above its limit   -> must end OOMKilled
  throttle  CPU-bound, 500m limit    -> must complete; report CFS throttling

Stdlib only; configuration comes from the environment exported by cluster/lib.sh.
"""

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field

import prom

CONTAINER = "stress"
# Pods must outlive a few cAdvisor housekeeping rounds (~10-15 s) or Prometheus
# never gets a sample for them; every case below therefore runs for >= ~25 s.
METRICS_WAIT_SECONDS = 90


@dataclass
class Case:
    name: str
    args: list[str]
    cpu_limit: str
    memory_limit: str
    expect_phase: str
    expect_reason: str
    result: dict = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)

    @property
    def pod(self) -> str:
        return f"smoke-{self.name}"


CASES = [
    Case("ok", ["--mem-mb", "200", "--cpu-seconds", "10", "--hold-seconds", "20"],
         cpu_limit="1", memory_limit="400Mi", expect_phase="Succeeded", expect_reason="Completed"),
    # Ramps towards 512 MiB over 60 s, so it crosses the 256Mi limit after ~30 s.
    Case("oom", ["--mem-mb", "512", "--ramp-seconds", "60"],
         cpu_limit="1", memory_limit="256Mi", expect_phase="Failed", expect_reason="OOMKilled"),
    # 15 CPU-seconds on one worker under a 500m limit: ~30 s wall, throttled throughout.
    Case("throttle", ["--cpu-seconds", "15", "--cpu-workers", "1"],
         cpu_limit="500m", memory_limit="128Mi", expect_phase="Succeeded", expect_reason="Completed"),
]


def kubectl(*args: str, stdin: str | None = None, check: bool = True) -> str:
    result = subprocess.run(
        ["kubectl", "--context", os.environ["KUBE_CONTEXT"], *args],
        input=stdin, capture_output=True, text=True, check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def pod_manifest(case: Case, namespace: str, label_key: str, label_value: str) -> dict:
    resources = {"cpu": case.cpu_limit, "memory": case.memory_limit}
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": case.pod, "namespace": namespace, "labels": {"app": "smoke"}},
        "spec": {
            "restartPolicy": "Never",
            "nodeSelector": {label_key: label_value},
            "tolerations": [
                {"key": label_key, "operator": "Equal", "value": label_value, "effect": "NoSchedule"}
            ],
            "containers": [{
                "name": CONTAINER,
                "image": os.environ["DUMMY_IMAGE"],
                "imagePullPolicy": "Never",
                "args": case.args,
                # requests == limits (Guaranteed QoS) keeps the cases independent.
                "resources": {"requests": resources, "limits": resources},
            }],
        },
    }


def wait_for_completion(case: Case, namespace: str, timeout: int) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        pod = json.loads(kubectl("-n", namespace, "get", "pod", case.pod, "-o", "json"))
        if pod["status"].get("phase") in ("Succeeded", "Failed"):
            return pod
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{case.pod} did not finish within {timeout}s "
                               f"(phase {pod['status'].get('phase')})")
        time.sleep(2)


def prom_value(expr: str) -> float | None:
    result = prom.query(expr)
    return float(result[0]["value"][1]) if result else None


def wait_for_series(expr: str, timeout: int) -> float | None:
    deadline = time.monotonic() + timeout
    while True:
        value = prom_value(expr)
        if value is not None or time.monotonic() >= deadline:
            return value
        time.sleep(3)


def evaluate(case: Case, pod: dict, namespace: str, agent_node: str) -> None:
    selector = f'namespace="{namespace}",pod="{case.pod}",container="{CONTAINER}"'
    status = pod["status"]
    terminated = (status.get("containerStatuses") or [{}])[0].get("state", {}).get("terminated", {})
    reason = terminated.get("reason", "?")
    node = pod["spec"].get("nodeName", "?")
    case.result = {"phase": status.get("phase"), "reason": reason, "node": node,
                   "exit_code": terminated.get("exitCode")}

    if status.get("phase") != case.expect_phase:
        case.failures.append(f"phase {status.get('phase')}, expected {case.expect_phase}")
    if reason != case.expect_reason:
        case.failures.append(f"termination reason {reason}, expected {case.expect_reason}")
    if node != agent_node:
        case.failures.append(f"ran on {node}, expected {agent_node}")

    log_lines = kubectl("-n", namespace, "logs", case.pod, check=False).strip().splitlines()
    try:
        case.result["self_peak_mib"] = json.loads(log_lines[-1])["peak_memory_bytes"] / 2**20
        case.result["wall_seconds"] = json.loads(log_lines[-1])["wall_seconds"]
    except (IndexError, ValueError, KeyError):
        if case.expect_phase == "Succeeded":
            case.failures.append("no JSON result line in the Pod log")

    working_set = wait_for_series(
        f"max_over_time(container_memory_working_set_bytes{{{selector}}}[30m])", METRICS_WAIT_SECONDS)
    if working_set is None:
        case.failures.append("Prometheus has no container_memory_working_set_bytes series")
    else:
        case.result["prom_peak_mib"] = working_set / 2**20

    if case.name == "throttle":
        # Two views of the same counters: the container cgroup, and the Pod
        # cgroup (container=""), which outlives the container by a moment and
        # so usually has a later final sample.
        pod_selector = f'namespace="{namespace}",pod="{case.pod}",container=""'
        case.result["throttle"] = {
            scope: tuple(
                prom_value(f"max_over_time({metric}{{{sel}}}[30m])")
                for metric in ("container_cpu_cfs_throttled_periods_total",
                               "container_cpu_cfs_periods_total",
                               "container_cpu_cfs_throttled_seconds_total")
            )
            for scope, sel in (("container", selector), ("pod", pod_selector))
        }
        if not case.result["throttle"]["container"][0]:
            case.failures.append("Prometheus reports no CFS throttling for a CPU-limited busy loop")


def fmt(value: float | None, pattern: str = "{:.1f}") -> str:
    return "-" if value is None else pattern.format(value)


def print_summary(cases: list[Case]) -> None:
    header = (f"{'CASE':<9} {'PHASE':<10} {'REASON':<10} {'NODE':<22} {'WALL s':>7} "
              f"{'SELF PEAK MiB':>13} {'PROM PEAK MiB':>13}  RESULT")
    print()
    print(header)
    print("-" * len(header))
    for case in cases:
        r = case.result
        print(f"{case.name:<9} {r.get('phase') or '-':<10} {r.get('reason') or '-':<10} "
              f"{r.get('node') or '-':<22} {fmt(r.get('wall_seconds')):>7} "
              f"{fmt(r.get('self_peak_mib')):>13} {fmt(r.get('prom_peak_mib')):>13}  "
              f"{'FAIL' if case.failures else 'PASS'}")
    for case in cases:
        for scope, (periods, total, seconds) in case.result.get("throttle", {}).items():
            print(f"{case.name} CFS throttling ({scope + ' cgroup':<16}): {fmt(periods, '{:.0f}')} of "
                  f"{fmt(total, '{:.0f}')} periods throttled, {fmt(seconds, '{:.2f}')} s throttled")
    if any("throttle" in case.result for case in cases):
        print("  (last sample Prometheus got; cAdvisor can miss the final seconds of a container)")
    for case in cases:
        for failure in case.failures:
            print(f"FAIL {case.name}: {failure}", file=sys.stderr)


def main() -> int:
    namespace = os.environ["EXPERIMENTS_NAMESPACE"]
    agent_node = os.environ["AGENT_NODE"]
    label_key, label_value = os.environ["EXPERIMENT_NODE_LABEL"].split("=", 1)
    timeout = int(os.environ["SMOKE_POD_TIMEOUT_SECONDS"])
    pods = [case.pod for case in CASES]

    kubectl("-n", namespace, "delete", "pod", *pods, "--ignore-not-found", "--wait=true")
    try:
        for case in CASES:
            manifest = pod_manifest(case, namespace, label_key, label_value)
            kubectl("apply", "-f", "-", stdin=json.dumps(manifest))
            print(f"==> started {case.pod}: {' '.join(case.args)} "
                  f"(limits cpu={case.cpu_limit}, memory={case.memory_limit})")
        for case in CASES:
            try:
                pod = wait_for_completion(case, namespace, timeout)
                evaluate(case, pod, namespace, agent_node)
            except RuntimeError as exc:
                case.failures.append(str(exc))
            print(f"==> {case.pod}: {case.result.get('phase', '?')} / {case.result.get('reason', '?')}")
        print_summary(CASES)
    finally:
        kubectl("-n", namespace, "delete", "pod", *pods, "--ignore-not-found", "--wait=true", check=False)
        print("==> smoke Pods deleted")

    failed = [case.name for case in CASES if case.failures]
    if failed:
        print(f"ERROR: smoke test failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("smoke test passed (3/3)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
