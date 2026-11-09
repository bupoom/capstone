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
