"""Print a JSON description of the host, tool versions and cluster nodes.

Stdlib only; configuration comes from the environment exported by cluster/lib.sh.
"""

import datetime
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

# Tunables recorded with every run. GRAFANA_ADMIN_PASSWORD is deliberately absent.
RECORDED_CONFIG = [
    "CLUSTER_NAME", "SERVER_MEMORY", "AGENT_MEMORY", "AGENT_KUBE_RESERVED_MEMORY",
    "AGENT_EVICTION_HARD_MEMORY", "AGENT_CADVISOR_HOUSEKEEPING_INTERVAL", "EXPERIMENT_NODE_LABEL",
    "PROM_SCRAPE_INTERVAL", "PROM_RETENTION", "WORKLOAD_DATA_DIR", "WORKLOAD_DATA_NODE_DIR",
]


def run(*cmd: str) -> str | None:
    """Return stripped stdout, or None if the command is missing or fails."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def run_json(*cmd: str) -> dict | None:
    out = run(*cmd)
    try:
        return json.loads(out) if out else None
    except ValueError:
        return None


def cpu_model() -> str | None:
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return None


def mem_total_bytes() -> int | None:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            return int(line.split()[1]) * 1024
    return None


def cgroup_version() -> int:
    return 2 if Path("/sys/fs/cgroup/cgroup.controllers").exists() else 1


def selinux_mode() -> str:
    """'Enforcing' / 'Permissive' / 'Disabled', or 'absent' without SELinux tooling."""
    return run("getenforce") or "absent"


def node_security(name: str) -> dict | None:
    """How the k3d node container is confined: privileged flag, Docker security options, and
    the SELinux labels of its init process (k3s) and of a process started with `docker exec`
    (container_runtime_t / spc_t on an SELinux host: unconfined, because k3d nodes are
    privileged and Docker sets label=disable)."""
    inspect = run_json("docker", "inspect", "--format",
                       '{"privileged": {{json .HostConfig.Privileged}}, '
                       '"security_opt": {{json .HostConfig.SecurityOpt}}}', name)
    if inspect is None:
        return None
    init_label = run("docker", "exec", name, "cat", "/proc/1/attr/current")
    exec_label = run("docker", "exec", name, "cat", "/proc/self/attr/current")
    inspect["selinux_init_label"] = init_label.strip("\x00").strip() if init_label else None
    inspect["selinux_exec_label"] = exec_label.strip("\x00").strip() if exec_label else None
    return inspect


def tool_versions() -> dict:
    kubectl = run_json("kubectl", "version", "--client", "-o", "json") or {}
    k3d = run("k3d", "version") or ""
    return {
        "docker_client": run("docker", "version", "--format", "{{.Client.Version}}"),
        "docker_server": run("docker", "version", "--format", "{{.Server.Version}}"),
        "k3d": next((ln.split()[-1] for ln in k3d.splitlines() if ln.startswith("k3d version")), None),
        "kubectl": kubectl.get("clientVersion", {}).get("gitVersion"),
        "helm": run("helm", "version", "--template", "{{.Version}}"),
        "python": platform.python_version(),
    }


def cluster_nodes() -> list[dict] | None:
    nodes = run_json("kubectl", "--context", os.environ["KUBE_CONTEXT"], "get", "nodes", "-o", "json")
    if nodes is None:
        return None
    return [
        {
            "name": node["metadata"]["name"],
            "roles": sorted(
                key.removeprefix("node-role.kubernetes.io/")
                for key in node["metadata"]["labels"]
                if key.startswith("node-role.kubernetes.io/")
            ),
            "kubelet_version": node["status"]["nodeInfo"]["kubeletVersion"],
            "container_runtime": node["status"]["nodeInfo"]["containerRuntimeVersion"],
            "taints": node["spec"].get("taints", []),
            "capacity": {k: node["status"]["capacity"][k] for k in ("cpu", "memory")},
            "allocatable": {k: node["status"]["allocatable"][k] for k in ("cpu", "memory")},
            "security": node_security(node["metadata"]["name"]),
        }
        for node in nodes["items"]
    ]


def main() -> int:
    kernel = platform.release()
    nodes = cluster_nodes()
    root = Path(__file__).resolve().parent.parent
    # None (null) when git cannot tell, never a misleading False (O9).
    porcelain = run("git", "-C", str(root), "status", "--porcelain")
    spec = {
        "generated_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "git_commit": run("git", "-C", str(root), "rev-parse", "HEAD"),
        "git_dirty": None if porcelain is None else bool(porcelain),
        "host": {
            "hostname": platform.node(),
            "cpu_model": cpu_model(),
            "cpu_cores": os.cpu_count(),
            "memory_total_bytes": mem_total_bytes(),
            "kernel": kernel,
            "architecture": platform.machine(),
            "cgroup_version": cgroup_version(),
            "is_wsl": "microsoft" in kernel.lower(),
            "selinux": selinux_mode(),
        },
        "tools": tool_versions(),
        "pinned": {
            "k3s_image": os.environ["K3S_IMAGE"],
            "charts": {"kube-prometheus-stack": os.environ["KUBE_PROMETHEUS_STACK_CHART_VERSION"]},
            "python_base_image": os.environ["PYTHON_BASE_IMAGE"],
        },
        "config": {name: os.environ.get(name) for name in RECORDED_CONFIG},
        "cluster_running": nodes is not None,
        "nodes": nodes,
    }
    json.dump(spec, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
