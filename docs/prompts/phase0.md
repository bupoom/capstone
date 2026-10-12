# Task: Phase 0 — foundation for a batch-workload resource controller on Kubernetes

## Context
I'm building a single application that runs batch (run-to-completion) workloads on
Kubernetes. It will have its own DAG engine and decision layer, and will create Pods
directly through the Kubernetes API. Argo Workflows is NOT used. Later phases will compare
resource strategies (fixed, HPA-like, VPA-like, ML-predicted), so measurement accuracy
and reproducibility matter more than features.

This task is ONLY the foundation: repo skeleton, a reproducible local cluster,
monitoring, and a dummy workload with known resource usage. Do not build the app itself.

## Environment
- Dev host: WSL2 (Ubuntu) on Windows, systemd enabled, cgroup v2.
- Docker Engine is installed inside WSL (`/usr/bin/docker`). Docker Desktop is NOT used.
- Memory visible to WSL: ~11 GiB. CPU: 6 cores.
- Already installed and verified manually: Docker 29.9.0, kubectl v1.37.1,
  Helm v3.22.0, k3d v5.9.0 (default k3s v1.35.5-k3s1), Python 3.14.
- The repo lives in the WSL filesystem (`~/projects/capstone`), not under `/mnt/c`.
- Do not run anything with `sudo` without asking me first. Host tooling is already
  installed; this task should not need to install system packages.

## Hard constraints
- Target platform: Linux + Docker Engine. The same scripts must work unchanged on this
  WSL host and on any plain cloud Linux VM.
- Allowed host dependencies only: bash, docker, kubectl, helm, k3d, python3 (>=3.12).
- No cloud-specific features: no LoadBalancer Services, no cloud StorageClasses.
  Access UIs via `kubectl port-forward`.
- Pin every version (k3s image, Helm chart versions) in one file: `cluster/versions.env`.
  Look up current stable versions and pin them explicitly; never rely on "latest".
- All tunables (node memory, reservations, scrape interval, ports, names) live in
  config/env files, not hard-coded in scripts.
- Scripts must be idempotent: running `up` twice is safe; `down` removes everything.
- Use `set -euo pipefail` in bash scripts and fail with clear error messages.
- Python: set `requires-python = ">=3.12"` in pyproject and use a project virtual
  environment (`.venv`). Never install packages into the system Python.

## Known facts from a manual k3d test on this machine
- With `--agents-memory 4g`, the agent reported Capacity = Allocatable = 4294967Ki.
  That is ~98 MiB above a true 4 GiB (likely a /1000 vs /1024 conversion in k3d), and
  no kube-reserved, system-reserved, or eviction threshold was applied.
- CPU is not isolated: the agent sees all host cores, shared with the server node and
  monitoring. Do not try to fix this now (see "Known limitations" below).

## Deliverables

### 1. Repo skeleton
```
cluster/        k3d config, versions.env, helm values, scripts
workloads/
  dummy/        Dockerfile, stress.py, README
src/scaler/     empty Python package (placeholder for later phases)
tests/          pytest, with one passing test for stress.py argument parsing
config/         example env files (cluster.env.example)
docs/prompts/   (already exists; leave as is)
runs/           output directory (gitignored)
```
- `pyproject.toml` with pytest and ruff configured; Python logging set up in
  `src/scaler/logging.py`.
- `Makefile` targets: `venv`, `check`, `up`, `down`, `smoke`, `build-dummy`,
  `host-spec`, `test`, `lint`.
- `.gitignore` (include `.venv/`, `runs/`, local env files), keep the existing
  `.gitattributes`.
- `README.md` with: quick start, every make target, a "Design decisions" section, and a
  "Known limitations" section.

### 2. Cluster (`cluster/`)
- `cluster.env` (generated from `config/cluster.env.example` if missing) holds tunables.
  Defaults sized for this 11 GiB WSL host:
  - `SERVER_MEMORY=3g`, `AGENT_MEMORY=6g`
  - `AGENT_KUBE_RESERVED_MEMORY=256Mi`, `AGENT_EVICTION_HARD_MEMORY=200Mi`
  - `PROM_SCRAPE_INTERVAL=5s`, `GRAFANA_ADMIN_PASSWORD` (no default; required)
- `check-requirements.sh`:
  - Verify tools and minimum versions, Docker Engine reachable, cgroup v2.
  - Warn if `docker` resolves to a path under `/mnt/` (Docker Desktop leaking in).
  - Detect WSL and print a warning that measurements on this host are for development
    only.
  - Check that SERVER_MEMORY + AGENT_MEMORY + ~1.5 GiB headroom fits within the memory
    visible to the host; fail with a clear message if not.
- k3d config file (`apiVersion: k3d.io/v1alpha5`):
  - 1 server, 1 agent; node memory limits from env.
  - Agent node labeled `workload=experiment` and tainted
    `workload=experiment:NoSchedule`, so only experiment Pods (with a matching
    toleration + nodeSelector) run there. System components stay on the server.
  - On the agent, pass kubelet args via `--kubelet-arg=...@agent:*` to set
    `kube-reserved` memory and `eviction-hard=memory.available<...` from env.
  - Disable Traefik.
- `up.sh`: check requirements → create cluster → create namespaces `monitoring` and
  `experiments` → install monitoring → wait for readiness → print Capacity and
  Allocatable (CPU and memory) for every node → print access instructions.
- `down.sh`: delete the cluster and any k3d resources this project created.
- `host-spec.sh`: write JSON to a given path with: CPU model, cores, RAM, kernel,
  cgroup version, whether the host is WSL, Docker/k3d/kubectl/Helm versions, k3s image,
  chart versions, and each node's Capacity/Allocatable. Every future run will store
  this, so runs from WSL can never be mixed with runs from native Linux or cloud VMs.

### 3. Monitoring
- Install `kube-prometheus-stack` into namespace `monitoring` with a minimal values file:
  - Alertmanager disabled.
  - Scrape interval from env (default 5s).
  - Disable monitors for components unreachable on k3s (etcd, controller-manager,
    scheduler, kube-proxy) so there are no permanently-down targets.
  - Keep kubelet/cAdvisor, kube-state-metrics, node-exporter enabled.
  - node-exporter must tolerate the agent taint and run on both nodes.
  - Small resource requests suitable for a 3 GiB server node.
  - Grafana admin password read from env.
- Scripts `port-forward-prometheus.sh` and `port-forward-grafana.sh`
  (bind to localhost so the Windows browser can reach them).

### 4. Dummy workload (`workloads/dummy/`)
- `stress.py` with args: `--mem-mb`, `--cpu-seconds`, `--cpu-workers`, `--hold-seconds`,
  `--ramp-seconds`.
  - Memory: allocate and write to every page so RSS really grows (no lazy allocation).
  - CPU: busy-loop for the requested CPU time across N workers.
  - On exit, print one JSON line: requested values, wall time, and self-measured peak
    memory (read `/sys/fs/cgroup/memory.peak` if present, else `getrusage` maxrss).
- Slim Python Dockerfile, non-root user.
- `make build-dummy` builds the image and imports it into the cluster with
  `k3d image import`.

### 5. Smoke test (`make smoke`)
Run three Pods in namespace `experiments` with toleration + nodeSelector for the agent:
1. Within limits (e.g. 200 MB, 10 CPU-seconds) → must end `Succeeded`.
2. Memory above its limit → must end with termination reason `OOMKilled`.
3. CPU-bound with a CPU limit of 500m → must complete; report its throttling counter
   from Prometheus.

For each Pod, assert it ran on the agent node and that Prometheus returns
`container_memory_working_set_bytes` series for it. Print a summary table, then
clean up the Pods.

## Known limitations (must appear in README)
- k3d reports agent memory with a small unit-conversion error (~2.4% high); mitigated
  by kube-reserved + eviction threshold, but documented.
- CPU is not isolated between the agent node, the server node, and monitoring.
- Measurements taken on WSL are for development only.

## Acceptance criteria (run these yourself before finishing)
- `make down && make up` succeeds twice in a row from scratch.
- On the agent node, Allocatable memory is below AGENT_MEMORY by roughly
  kube-reserved + eviction threshold, and is not the host's total RAM. If it doesn't
  match, stop and report; do not work around it silently.
- No system Pods are scheduled on the agent except DaemonSets (node-exporter, etc.).
- All Prometheus targets are `up`.
- `make smoke` passes all three cases.
- `make test` and `make lint` pass.

## Out of scope — do not do these
- No Argo or any other workflow engine.
- No application logic: no DAG engine, scheduler, strategies, or collector.
- No CheckM2 or genomics tooling yet.
- No CI pipeline, web UI, or cloud deployment.

## How to work
- Work in small steps and verify each step before moving on.
- Commit to git after each deliverable is working, with a clear message.
- If a requirement can't be met or a pinned version misbehaves, stop and explain the
  options instead of silently changing the design.
- When done, report: what was built, the exact pinned versions, the output of
  `make up` (Capacity/Allocatable section), `make smoke` output, and any deviations from
  this spec with reasons.
