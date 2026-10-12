# capstone — batch-workload resource controller on Kubernetes

A single application that will run batch (run-to-completion) workloads on
Kubernetes with its own DAG engine and decision layer, creating Pods directly
through the Kubernetes API, in order to compare resource strategies (fixed,
HPA-like, VPA-like, ML-predicted).

**Phase 0 (this repo state) is only the foundation:** a reproducible local
cluster, monitoring, and a dummy workload with known resource usage. There is
no application logic yet.

## Quick start

Requirements on the host: `bash`, `docker` (Docker Engine, not Docker Desktop),
`kubectl`, `helm`, `k3d`, `python3` (>= 3.12). Nothing else is installed on the
host, and nothing needs `sudo`.

```bash
make check          # first run creates cluster/cluster.env and fails: no Grafana password yet
$EDITOR cluster/cluster.env     # set GRAFANA_ADMIN_PASSWORD (required, no default)
make up             # cluster + monitoring, prints Capacity/Allocatable per node
make smoke          # builds the dummy image, runs 3 Pods, checks Prometheus
make grafana        # http://localhost:3000   (foreground, Ctrl-C to stop)
make prometheus     # http://localhost:9090
make down           # delete everything
```

The scripts always use the kubectl context `k3d-<CLUSTER_NAME>` explicitly, so
they never act on another cluster. For manual use:
`kubectl --context k3d-capstone get pods -A`.

## Make targets

| Target | What it does |
|---|---|
| `make venv` | Create `.venv` and install the dev dependencies (pytest, ruff) into it. |
| `make check` | Verify tools and minimum versions, Docker Engine, cgroup v2, memory budget, required config. Warns on WSL and on Docker Desktop. |
| `make up` | `check` → create the k3d cluster → namespaces → kube-prometheus-stack → wait until every Prometheus target is up → print node Capacity/Allocatable. Safe to run again. |
| `make down` | Delete the cluster and any leftover k3d containers, volumes and network. Safe to run again. |
| `make build-dummy` | Build the dummy workload image and `k3d image import` it. |
| `make smoke` | `build-dummy`, then run the three smoke Pods (see below) and clean them up. |
| `make host-spec` | Write a JSON description of host + cluster to `runs/host-spec.json` (`OUT=path` to change). |
| `make test` | Run pytest in `.venv`. |
| `make lint` | Run ruff in `.venv`. |
| `make prometheus` / `make grafana` | `kubectl port-forward` to localhost, in the foreground. |

## Layout

```
cluster/        k3d config, versions.env, Helm values, scripts (+ stdlib-only Python helpers)
config/         cluster.env.example (copied to cluster/cluster.env on first use)
workloads/dummy stress.py, Dockerfile, README
src/scaler/     empty package for later phases (only logging.py)
tests/          pytest
runs/           outputs (gitignored)
docs/prompts/   task prompts
```

## Configuration

- `cluster/versions.env` — every pinned version (k3s image, chart, Python base
  image, minimum tool versions). Tracked in git.
- `cluster/cluster.env` — every tunable (names, node memory, reservations,
  scrape interval, ports, timeouts, Grafana password). Gitignored; created from
  `config/cluster.env.example`. The file wins over variables in your shell.

Node settings (memory, kubelet arguments, k3s image) are applied when the
cluster is created. To change them: edit `cluster/cluster.env`, `make down`,
`make up`.

| Pinned | Version |
|---|---|
| k3s | `rancher/k3s:v1.36.5-k3s1` |
| kube-prometheus-stack chart | `92.3.0` |
| Dummy workload base image | `python:3.14.8-slim-bookworm` |
| Dev tools | `pytest==9.1.1`, `ruff==0.17.0` (in `pyproject.toml`) |

## Cluster

| Node | Docker memory limit | Role |
|---|---|---|
| `k3d-capstone-server-0` | `SERVER_MEMORY` (3g) | control plane, CoreDNS, metrics-server, all monitoring |
| `k3d-capstone-agent-0` | `AGENT_MEMORY` (6g) | experiment Pods only |

The agent is labeled `workload=experiment` and tainted
`workload=experiment:NoSchedule`. An experiment Pod needs both:

```yaml
nodeSelector:
  workload: experiment
tolerations:
  - key: workload
    operator: Equal
    value: experiment
    effect: NoSchedule
```

The only other Pod on the agent is the node-exporter DaemonSet.

Namespaces: `monitoring` (Prometheus, Grafana, exporters) and `experiments`
(workload Pods).

## Smoke test

`make smoke` runs three Pods in `experiments` on the agent node:

| Case | Arguments | Limits | Must end |
|---|---|---|---|
| `ok` | 200 MiB, 10 CPU-seconds, hold 20 s | 1 CPU, 400Mi | `Succeeded` |
| `oom` | ramp to 512 MiB over 60 s | 1 CPU, 256Mi | `OOMKilled` |
| `throttle` | 15 CPU-seconds, 1 worker | 500m, 128Mi | `Succeeded`, with CFS throttling > 0 in Prometheus |

For each Pod it asserts the phase and termination reason, that it ran on the
agent node, and that Prometheus has a `container_memory_working_set_bytes`
series for it. It prints a summary table and deletes the Pods.

## Design decisions

- **k3d on Docker Engine.** A real k3s in containers: the same scripts run on
  WSL and on any Linux VM, with no cloud features.
- **One file for versions, one for tunables.** Scripts and the k3d config
  contain no literals; k3d expands `${VAR}` in `cluster/k3d-config.yaml` itself.
- **Dedicated, tainted agent node.** Experiment Pods never share a node's
  memory accounting with system or monitoring Pods.
- **Explicit kubelet reservations on the agent.** k3d applies none by default
  (Allocatable == Capacity), so `kube-reserved` and `eviction-hard` are set from
  env (the kube-reserved default is sized for the k3d memory over-report, see
  Known limitations). Setting `eviction-hard` replaces k3s's defaults, so its disk thresholds
  (`nodefs`/`imagefs` < 5%) are repeated.
- **No k3d load balancer, no Traefik.** No `LoadBalancer` Services are used; the
  API port maps straight to the server node on `127.0.0.1:${API_PORT}`. UIs are
  reached with `kubectl port-forward` bound to localhost.
- **Explicit kube context everywhere.** k3d adds the `k3d-<name>` context to
  your kubeconfig but does not switch to it; scripts pass `--context`.
- **Monitoring trimmed to what is measurable on k3s.** Alertmanager is off;
  etcd, controller-manager, scheduler and kube-proxy monitors are off (k3s does
  not expose them), so every target is `up`. `make up` fails if one is not.
- **cAdvisor scraped at `PROM_SCRAPE_INTERVAL`.** The chart otherwise scrapes it
  at a fixed 10s regardless of the global interval.
- **Throttling and swap metrics kept.** The chart drops
  `container_cpu_cfs_throttled_seconds_total`, `container_cpu_{user,system}_seconds_total`
  and `container_memory_swap` by default; they are kept here.
- **Prometheus storage is ephemeral** (emptyDir, `PROM_RETENTION`): no
  StorageClass dependency. Metrics disappear on `make down`.
- **Prometheus is queried through the API server's service proxy** by the
  scripts (`cluster/prom.py`), so no port-forward or extra tool (curl, jq) is
  needed.
- **Grafana gets a 1Gi memory limit.** It uses 350–500 MiB; with a 256Mi limit it
  burned ~5 cores in garbage collection and stopped answering. `make up` now
  waits for Grafana's health endpoint, not just Pod readiness.
- **Grafana password via a Secret** created from `cluster.env`, not via Helm
  values, so it is not stored in the Helm release.
- **Helper scripts are stdlib-only Python** run by the host `python3`; nothing
  is installed into the system Python. `.venv` is only for pytest and ruff.
- **Dummy image is imported, not pulled** (`imagePullPolicy: Never`): no
  registry needed.
- **`host-spec` records the host with every run**, including `is_wsl`, so runs
  from different hosts can never be mixed unnoticed.

## Known limitations

- **k3d over-reports node memory by ~2.4%.** With `AGENT_MEMORY=6g` (6144 MiB)
  the agent reports Capacity 6442450Ki (6291.5 MiB): k3d divides bytes by 1000
  instead of 1024. The kubelet computes everything from that figure:

  | | MiB |
  |---|---|
  | Docker limit (`AGENT_MEMORY`) | 6144.0 |
  | Reported Capacity | 6291.5 |
  | Allocatable = Capacity − 400Mi − 200Mi | 5691.5 |
  | Limit of the Pods' cgroup = Capacity − 400Mi | 5891.5 |

  The default `AGENT_KUBE_RESERVED_MEMORY=400Mi` is 256Mi plus ~2.4% of
  `AGENT_MEMORY`, to absorb the error: Allocatable ends up 452.5 MiB below the
  real limit, and ~252 MiB is really left for the kubelet and containerd inside
  the node container. With a plain 256Mi it would be only ~108 MiB. If you
  change `AGENT_MEMORY`, scale the reservation accordingly. `make up` prints
  this comparison every time.
- **CPU is not isolated.** Both nodes see all host cores and share them with
  each other and with monitoring. CPU measurements include that noise.
- **Measurements taken on WSL are for development only.** `make check` warns,
  and `host-spec` records `is_wsl`.
- **Container metrics are coarser than the scrape interval.** cAdvisor refreshes
  per-container stats every `AGENT_CADVISOR_HOUSEKEEPING_INTERVAL` (default here
  5s; the kubelet default is 10s), with jitter, so Prometheus gets a new
  container sample every ~5–8 s (every ~10–15 s at 10s). The last sample of a
  container can be several seconds before it exits, so final counter values
  (CPU, throttling) are under-reported, and Pods that live less than ~10 s may
  have no series at all.
- **Prometheus must not be the source of peak memory for the dataset.**
  Container memory metrics from cAdvisor are sampled, so they under-report short
  peaks: in the `oom` smoke case the highest `container_memory_working_set_bytes`
  sample was 186–198 MiB for a container that was OOM-killed at its 256 MiB
  limit (5s housekeeping; 146–167 MiB at 10s). Take peak memory from the
  kernel's high-water mark instead (`memory.peak` of the container's cgroup,
  which is what `stress.py` reports).
- **The host has swap.** The node containers may use host swap; Pods do not
  (kubelet `NoSwap`), and the `oom` smoke case confirms limits are enforced.
- **`memory.peak` is only meaningful inside a container** (see
  `workloads/dummy/README.md`).
- **`make down` does not remove** the locally built dummy image or pulled
  images from Docker's image store, only the cluster's resources.
