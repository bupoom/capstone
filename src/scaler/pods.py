"""Generic Pod builder: every task Pod is made from the workflow, the task instance and a decision.

Nothing here knows about a particular workload. Pod names are `<run-id>-<sha256(task id)[:10]>-
a<attempt>` (DNS-1123 safe); the raw task id is only in the `capstone/task-id` label.
"""

from __future__ import annotations

import hashlib
import re

from scaler.measurement import inject_wrapper
from scaler.runrecord import pod_labels
from scaler.spec import TaskInstance, Workflow
from scaler.units import format_cpu, format_memory

CONTAINER = "task"
LABEL_VALUE_RE = re.compile(r"^[A-Za-z0-9]([-A-Za-z0-9_.]*[A-Za-z0-9])?$")


def pod_name(run_id: str, task_id: str, attempt: int) -> str:
    return f"{run_id}-{hashlib.sha256(task_id.encode()).hexdigest()[:10]}-a{attempt}"


def build_pod(
    workflow: Workflow,
    instance: TaskInstance,
    *,
    run_id: str,
    strategy: str,
    attempt: int,
    cpu_millis: int,
    memory_bytes: int,
    namespace: str,
    node_label: tuple[str, str],
    data_node_dir: str,
    timeout_seconds: int,
) -> dict:
    """The Pod manifest of one attempt: Guaranteed QoS (requests == limits == the decision)."""
    if not LABEL_VALUE_RE.match(instance.id) or len(instance.id) > 63:
        raise ValueError(f"task id {instance.id!r} is not a valid label value")
    resources = {"cpu": format_cpu(cpu_millis), "memory": format_memory(memory_bytes)}
    volumes, mounts = [], []
    for vol in workflow.volumes.values():
        if vol.scratch:
            volumes.append({"name": vol.name, "emptyDir": {}})
            mounts.append({"name": vol.name, "mountPath": vol.mount_path})
        else:
            host = f"{data_node_dir.rstrip('/')}/{vol.data_path}"
            volumes.append({"name": vol.name, "hostPath": {"path": host, "type": "Directory"}})
            mounts.append({"name": vol.name, "mountPath": vol.mount_path, "readOnly": True})
    key, value = node_label
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": pod_name(run_id, instance.id, attempt),
            "namespace": namespace,
            "labels": pod_labels(run_id, instance.id, attempt, strategy),
        },
        "spec": {
            "restartPolicy": "Never",
            "activeDeadlineSeconds": timeout_seconds,
            "nodeSelector": {key: value},
            "tolerations": [{"key": key, "operator": "Equal", "value": value, "effect": "NoSchedule"}],
            "volumes": volumes,
            "containers": [{
                "name": CONTAINER,
                "image": workflow.image,
                "imagePullPolicy": "Never",
                "resources": {"requests": dict(resources), "limits": dict(resources)},
                "volumeMounts": mounts,
            }],
        },
    }
    return inject_wrapper(pod, CONTAINER, list(instance.command))


WARMUP_CONTAINER = "warmup"
WARMUP_TASK_ID = "warmup"


def warmup_pod_name(run_id: str) -> str:
    return f"{run_id}-warmup"


def build_warmup_pod(
    workflow: Workflow,
    *,
    run_id: str,
    strategy: str,
    memory_bytes: int,
    namespace: str,
    node_label: tuple[str, str],
    data_node_dir: str,
    timeout_seconds: int,
    cpu_millis: int = 1000,
) -> dict:
    """The warm-up Pod: reads every file of the workflow's warm-up volumes once (page cache).

    Guaranteed QoS like every task Pod; `memory_bytes` is the files' total size plus a margin,
    so the Pod's own limit does not evict what it reads. No measurement wrapper.
    """
    if not workflow.warmup_volumes:
        raise ValueError(f"workflow {workflow.name!r} has no warmup volumes")
    resources = {"cpu": format_cpu(cpu_millis), "memory": format_memory(memory_bytes)}
    volumes, mounts, script = [], [], []
    for name in workflow.warmup_volumes:
        vol = workflow.volumes[name]
        host = f"{data_node_dir.rstrip('/')}/{vol.data_path}"
        volumes.append({"name": vol.name, "hostPath": {"path": host, "type": "Directory"}})
        mounts.append({"name": vol.name, "mountPath": vol.mount_path, "readOnly": True})
        script.append(f"find {vol.mount_path} -type f -exec cat {{}} + > /dev/null")
    key, value = node_label
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": warmup_pod_name(run_id),
            "namespace": namespace,
            "labels": pod_labels(run_id, WARMUP_TASK_ID, 0, strategy),
        },
        "spec": {
            "restartPolicy": "Never",
            "activeDeadlineSeconds": timeout_seconds,
            "nodeSelector": {key: value},
            "tolerations": [{"key": key, "operator": "Equal", "value": value, "effect": "NoSchedule"}],
            "volumes": volumes,
            "containers": [{
                "name": WARMUP_CONTAINER,
                "image": workflow.image,
                "imagePullPolicy": "Never",
                "command": ["/bin/sh", "-c", " && ".join(script)],
                "resources": {"requests": dict(resources), "limits": dict(resources)},
                "volumeMounts": mounts,
            }],
        },
    }
