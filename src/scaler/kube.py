"""Kubernetes access through the official client, always with the project's own context.

Pods are handled as plain dicts in the API's JSON shape (camelCase), like `kubectl -o json`.
"""

from __future__ import annotations

import datetime as dt
import logging
import time

from kubernetes import client, config, watch
from kubernetes.client.exceptions import ApiException

log = logging.getLogger(__name__)

TERMINAL_PHASES = ("Succeeded", "Failed")


def api_client(context: str) -> client.ApiClient:
    return config.new_client_from_config(context=context)


def to_dict(api: client.ApiClient, obj: object) -> dict:
    return api.sanitize_for_serialization(obj)


def create_pod(api: client.ApiClient, namespace: str, manifest: dict) -> dict:
    created = client.CoreV1Api(api).create_namespaced_pod(namespace, manifest)
    return to_dict(api, created)


def delete_pods(api: client.ApiClient, namespace: str, label_selector: str) -> None:
    v1 = client.CoreV1Api(api)
    v1.delete_collection_namespaced_pod(namespace, label_selector=label_selector,
                                        grace_period_seconds=0)


def pod_logs(api: client.ApiClient, namespace: str, name: str, container: str) -> str:
    try:
        return client.CoreV1Api(api).read_namespaced_pod_log(name, namespace, container=container)
    except ApiException as exc:
        log.warning("no logs for %s/%s: %s", name, container, exc.reason)
        return ""


def wait_for_terminal(
    api: client.ApiClient, namespace: str, label_selector: str, names: set[str], timeout: float
) -> tuple[dict[str, dict], set[str]]:
    """Watch Pods until every one in `names` is Succeeded/Failed or the deadline passes.

    One deadline for all Pods (fixes O17). Returns (terminal pods by name, names not terminal).
    """
    v1 = client.CoreV1Api(api)
    deadline = time.monotonic() + timeout
    done: dict[str, dict] = {}

    def consider(pod: dict) -> None:
        name = pod["metadata"]["name"]
        if name in names and pod.get("status", {}).get("phase") in TERMINAL_PHASES:
            done[name] = pod

    while len(done) < len(names):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        listing = v1.list_namespaced_pod(namespace, label_selector=label_selector)
        for item in listing.items:
            consider(to_dict(api, item))
        if len(done) == len(names):
            break
        w = watch.Watch()
        try:
            for event in w.stream(
                v1.list_namespaced_pod, namespace, label_selector=label_selector,
                resource_version=listing.metadata.resource_version,
                timeout_seconds=max(1, min(int(remaining), 300)),
                _request_timeout=min(remaining, 300) + 30,
            ):
                if event["type"] in ("ADDED", "MODIFIED"):
                    consider(to_dict(api, event["object"]))
                if len(done) == len(names) or time.monotonic() >= deadline:
                    break
        except ApiException as exc:
            if exc.status != 410:  # 410 Gone: resourceVersion too old, list again
                raise
        finally:
            w.stop()
    return done, names - set(done)


def _parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def container_termination(pod: dict, container: str) -> dict:
    """Termination facts for one container of a finished Pod."""
    status = pod.get("status", {})
    cs = next((c for c in status.get("containerStatuses") or [] if c["name"] == container), {})
    term = cs.get("state", {}).get("terminated") or {}
    scheduled = next((c.get("lastTransitionTime") for c in status.get("conditions") or []
                      if c["type"] == "PodScheduled" and c.get("status") == "True"), None)
    return {
        "phase": status.get("phase"),
        "pod_reason": status.get("reason"),
        "reason": term.get("reason"),
        "exit_code": term.get("exitCode"),
        "node": pod.get("spec", {}).get("nodeName"),
        "uid": pod["metadata"]["uid"],
        "image": cs.get("image"),
        "image_id": cs.get("imageID"),
        "created_at": _parse_time(pod["metadata"].get("creationTimestamp")),
        "scheduled_at": _parse_time(scheduled),
        "started_at": _parse_time(term.get("startedAt")),
        "finished_at": _parse_time(term.get("finishedAt")),
    }


def get_node(api: client.ApiClient, name: str) -> dict:
    return to_dict(api, client.CoreV1Api(api).read_node(name))


def node_allocatable(node: dict) -> tuple[int, int]:
    """(millicores, bytes) of a node's Allocatable."""
    from scaler.units import parse_cpu_millis, parse_memory
    alloc = node["status"]["allocatable"]
    return parse_cpu_millis(alloc["cpu"]), parse_memory(alloc["memory"])


def node_memory_pressure(node: dict) -> bool:
    return any(c["type"] == "MemoryPressure" and c["status"] == "True"
               for c in node.get("status", {}).get("conditions") or [])


def pod_requests(pod: dict) -> tuple[int, int]:
    """(millicores, bytes) a Pod holds on its node: the larger of sum(containers) and the largest
    init container (the scheduler's rule; Pod overhead is not used here)."""
    from scaler.units import parse_cpu_millis, parse_memory

    def of(c: dict) -> tuple[int, int]:
        req = (c.get("resources") or {}).get("requests") or {}
        return parse_cpu_millis(req.get("cpu", "0")), parse_memory(req.get("memory", "0"))

    spec = pod["spec"]
    cpu = sum(of(c)[0] for c in spec["containers"])
    mem = sum(of(c)[1] for c in spec["containers"])
    for c in spec.get("initContainers") or []:
        cpu, mem = max(cpu, of(c)[0]), max(mem, of(c)[1])
    return cpu, mem


def node_free(api: client.ApiClient, node_name: str) -> tuple[int, int, int, int]:
    """(allocatable cpu, allocatable memory, free cpu, free memory) of the node: Allocatable minus
    the requests of every non-terminal Pod bound to it (any namespace)."""
    node = get_node(api, node_name)
    a_cpu, a_mem = node_allocatable(node)
    pods = client.CoreV1Api(api).list_pod_for_all_namespaces(
        field_selector=f"spec.nodeName={node_name}")
    used_cpu = used_mem = 0
    for item in pods.items:
        pod = to_dict(api, item)
        if pod.get("status", {}).get("phase") in TERMINAL_PHASES:
            continue
        cpu, mem = pod_requests(pod)
        used_cpu += cpu
        used_mem += mem
    return a_cpu, a_mem, a_cpu - used_cpu, a_mem - used_mem


class KubeCluster:
    """What the engine needs from the cluster (the engine's tests use a fake with the same methods)."""

    def __init__(self, api: client.ApiClient, namespace: str, node_name: str, run_id: str):
        self.api, self.namespace, self.node_name = api, namespace, node_name
        self.selector = f"capstone/run-id={run_id}"

    def capacity(self) -> tuple[int, int, int, int]:
        """(allocatable cpu m, allocatable memory B, free cpu m, free memory B) of the agent."""
        return node_free(self.api, self.node_name)

    def create_pod(self, manifest: dict) -> dict:
        return create_pod(self.api, self.namespace, manifest)

    def wait(self, names: set[str], timeout: float) -> tuple[dict[str, dict], set[str]]:
        return wait_for_terminal(self.api, self.namespace, self.selector, names, timeout)

    def logs(self, name: str, container: str) -> str:
        return pod_logs(self.api, self.namespace, name, container)

    def delete_pod(self, name: str) -> None:
        try:
            client.CoreV1Api(self.api).delete_namespaced_pod(name, self.namespace, grace_period_seconds=0)
        except ApiException as exc:
            if exc.status != 404:
                raise

    def memory_pressure(self) -> bool:
        return node_memory_pressure(get_node(self.api, self.node_name))

    def cleanup(self) -> None:
        delete_pods(self.api, self.namespace, self.selector)
