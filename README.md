# capstone — batch-workload resource controller on Kubernetes

A single application that will run batch (run-to-completion) workloads on
Kubernetes with its own DAG engine and decision layer, creating Pods directly
through the Kubernetes API, in order to compare resource strategies (fixed,
HPA-like, VPA-like, ML-predicted).

**State: Phase 1 collection done, docs in progress** (`docs/prompts/phase1.md`).
Phase 0 built the foundation: a reproducible local cluster, monitoring, and a dummy
workload with known resource usage. Phase 1 added the measurement layer (run records,
in-container wrapper, OOM/censoring rule, per-run metrics export), a round-based DAG
engine (`make run`), strategies and the dataset builder (`make dataset`). Three collection runs
exist: `docs/methodology/phase1-collection-results.md`.
**Strategies:** NA, the VPA-analog and Predictive (v1: a linear model on total sequence length,
`make ml`) are implemented; HPA-analog is a definition only (`docs/methodology/strategies.md`).
Predictive has been compared with NA once, **in-sample**, with `predictive.margin=200Mi` chosen
after a smoke run in which the model's own 64.2 MiB margin OOM-killed 2 of 2 first attempts
(`docs/reports/predictive-vs-na.md`). Models: `docs/reports/ml-results.md`.
**User guide (Thai): `docs/user-guide.md`.** Result backups: `data/results/`.
**Full guide, start to finish (Thai): [docs/guide/README.md](docs/guide/README.md).**
Acceptance status: `docs/methodology/phase1-acceptance.md`. Terms: `docs/glossary.md`.

## Quick start

Requirements on the host: `bash`, `docker` (Docker Engine, not Docker Desktop),
`kubectl`, `helm`, `k3d`, `python3` (>= 3.12). Nothing else is installed on the
host, and nothing needs `sudo`.

```bash
make check          # first run creates cluster/cluster.env and fails: no Grafana password yet
$EDITOR cluster/cluster.env     # set GRAFANA_ADMIN_PASSWORD (required, no default)
make up             # cluster + monitoring, prints Capacity/Allocatable per node
make smoke          # builds the dummy image, runs 3 Pods, checks Prometheus
make build WORKLOAD=checkm2     # needs the CheckM2 data first: workloads/checkm2/DATA.md
make run WORKLOAD=checkm2 STRATEGY=na INPUT='bins/*.fa'   # one run -> runs/<run-id>/
make dataset RUN=<run-id>       # -> runs/<run-id>/dataset.{parquet,csv,columns.csv}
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
| `make venv` | Create `.venv` and install the `scaler` package with its pinned dependencies (kubernetes, pyyaml, pandas, pyarrow) and the dev tools (pytest, ruff). |
| `make check` | Verify tools and minimum versions, Docker Engine, cgroup v2, memory budget, `WORKLOAD_DATA_DIR`, SELinux (see below), required config. Warns on WSL and on Docker Desktop. |
| `make up` | `check` → create the k3d cluster → namespaces → kube-prometheus-stack → wait until every Prometheus target is up → print node Capacity/Allocatable. Safe to run again. |
| `make down` | Delete the cluster and any leftover k3d containers, volumes and network. Safe to run again. |
| `make build WORKLOAD=<name>` | Build `workloads/<name>/` (tag and build args from its `workflow.yaml`), check the agent's free disk against the `imagefs` eviction threshold, import the image into the **agent node only**, and record its identity in `runs/images/` (O6). |
| `make build-dummy` | `make build WORKLOAD=dummy`. |
| `make run WORKLOAD=<name> STRATEGY=na\|vpa\|predictive [INPUT='<glob>'] [PARAMS="section.key=v ..."]` | Run a workload through the engine: warm-up, rounds with a barrier, retries on OOM. Needs the cluster and the built image. `INPUT` is a quoted glob relative to the fan-out volume's `data_path` and replaces the workflow's glob. `PARAMS` is space-separated `section.key=value` (see "Engine and strategy settings"). Writes `runs/<run-id>/`. |
| `make dataset RUN=<id>` or `RUNS="<id> <id>" [OUT=name]` | Build the dataset of finished runs (one row per attempt) and run the dataset checks; exits non-zero if one fails. One run → `runs/<id>/dataset.*`; several → `runs/datasets/<OUT>.*` (default name `merged`). No cluster needed. Checks: `docs/methodology/measurement.md`, section 6. |
| `make smoke` | `venv` + `build-dummy`, then run the three smoke Pods through the measurement layer (see below), export their metrics and clean them up. Every smoke run is a run with its own `runs/<run-id>/`. |
| `make runs` | List the runs under `runs/` (kind, status, strategy, task count, whether a dataset exists, input glob). |
| `make ml` | Create `.venv-ml` from `ml/requirements.lock`, evaluate the models and refit the saved one. Rewrites `ml/results/`, `ml/models/` and `docs/reports/figures/ml-*.png`. Needs run `20261117t212859z-034a` and the generated bins. No cluster needed. |
| `make host-spec` | Write a JSON description of host + cluster to `runs/host-spec.json` (`OUT=path` to change). |
| `make test` | Run pytest in `.venv` (no cluster needed). |
| `make lint` | Run ruff in `.venv`. |
| `make prometheus` / `make grafana` | `kubectl port-forward` to localhost, in the foreground. |

## Layout

```
cluster/        k3d config, versions.env, Helm values, scripts (+ stdlib-only Python helpers)
config/         cluster.env.example (copied to cluster/cluster.env on first use)
workloads/<name>/  one directory per workload (format below): dummy, checkm2
src/scaler/     workload spec loader (spec.py); engine, Pod builder, strategies (NA, VPA-analog, Predictive),
                config; measurement layer: wrapper (measure.sh), OOM/censoring rule (classify),
                run record, Kubernetes client helpers, Prometheus query + per-run export;
                dataset builder and checks (dataset.py)
tests/          pytest
ml/             model training and evaluation (make ml), saved model, results
data/results/   backup copies of the main runs' datasets and run.json
runs/           outputs (gitignored)
docs/user-guide.md   how to install and use (Thai)
docs/prompts/   task prompts (phase1.md = the Phase 1 spec)
docs/methodology/  measurement method, strategies, Step 0 findings, collection results, acceptance
docs/glossary.md   terms (O#/F#, run vs attempt, bin, copy bin, features, post-hoc, input_group, ...)
docs/reviews/   review reports on the specs, one directory per review
                (<date>-<subject>/, each with a README.md index)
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
| Dummy workload base image | `python:3.14.8-slim-bookworm@sha256:44e000a0…` |
| CheckM2 workload base image | `ubuntu:22.04@sha256:076e7bf8…`, Miniforge `26.9.4-2` (sha256-checked), conda env from `workloads/checkm2/conda-linux-64.lock` |
| Python dependencies | `kubernetes==37.0.2`, `pyyaml==6.0.3`, `pandas==3.1.1`, `pyarrow==26.0.1` (in `pyproject.toml`) |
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

## Workloads

A workload is a directory; adding one never requires editing `src/scaler/`.

```
workloads/<name>/
  Dockerfile        built by `make build WORKLOAD=<name>`
  workflow.yaml     tasks, command templates, dependencies, data mounts, default resources
  features.py       optional: input file -> feature dict (pre-run, no workload execution);
                    FEATURE_NAMES are the only model inputs (`pre_*` dataset columns);
                    optional input_group(path) -> str (train/test leakage group)
  posthoc.py        optional: parse(log) -> dict of workload outputs (`posthoc_*` columns,
                    succeeded attempts only, never model inputs)
  tools/            optional: workload-specific helpers (e.g. input generators)
  README.md
```

Hooks in `workflow.yaml` (validated by `spec.py`):

```yaml
features: features.py
posthoc: posthoc.py
warmup: {volumes: [database]}   # data volumes read fully by a warm-up Pod before round 1
```

The warm-up makes every run start with the same page-cache state (`docs/methodology/measurement.md`,
section 2). `defaults.resources` (CheckM2: 1 CPU, 2560Mi) is the NA setting and the VPA cold start.

`workflow.yaml` reads like an Argo Workflow (tasks with `name`, `template`,
`dependencies`), but it is our own schema (`src/scaler/spec.py`). It is
validated on load, and every problem is reported at once with its location.
A task can fan out over input files (`for_each: {volume, glob}`). Command templates use
`{{item.path}}`, `{{item.name}}`, `{{item.stem}}`, `{{task.id}}` and
`{{params.<key>}}`. `python -m scaler.spec check workloads/<name>` validates a spec.
Examples: `workloads/checkm2/workflow.yaml` (flat fan-out over bins) and
`workloads/dummy/workflow.yaml` (small DAG with dependencies).

## Workload data and SELinux

Large inputs (databases, input files) are not in git and not in images. They live
under `WORKLOAD_DATA_DIR` (`cluster.env`; default `workloads/`, where the data
folders are gitignored). It is mounted **read-only into the agent node only**
at `WORKLOAD_DATA_NODE_DIR` (`/capstone-data`). Pods mount sub-directories of it
with read-only `hostPath` volumes, as declared in `workflow.yaml`. The mount is set
at cluster creation: after changing `WORKLOAD_DATA_DIR`, run `make down && make up`.
Each workload's `DATA.md` says how to obtain and verify its data.

- `WORKLOAD_DATA_DIR` — host directory with the workloads' data (`cluster/cluster.env`; default
  `workloads`, relative paths are taken from the repo root). `make check` requires it to exist.
  Note that the default lives **inside the repository** (the data folders are gitignored).
- `WORKLOAD_DATA_NODE_DIR` — where it appears inside the agent node (default `/capstone-data`).
  `data_path` in `workflow.yaml` is relative to `WORKLOAD_DATA_DIR`; `make run` fails with a clear
  message if either variable is missing.
- Both are read when the cluster is created; after changing them: `make down && make up`.

**SELinux.** On an SELinux-enforcing host (e.g. Fedora), no relabelling and no
`sudo` is needed. That is only because **k3d always runs its node containers
privileged**: Docker then applies `label=disable`, so node processes run in
unconfined domains (k3s as `container_runtime_t`, `docker exec` as `spc_t`) and can
read the bind-mounted data. Ordinary containers could not: in Step 0 a plain
`docker run` got `Permission denied` on the same folders. We add no SELinux bypass of our own.
The rule in `docs/prompts/phase1.md` ("no `label=disable` / SELinux bypass in
the cluster path") refers to bypasses we add, not to k3d's own design.
- `make check` reports the SELinux mode. Once a cluster exists, `make check` and
  `make up` verify that the agent is privileged with `label=disable` (when
  enforcing) and can read the data directory, and fail clearly if not.
- `host-spec` records the SELinux mode and each node's privileged flag, security
  options and SELinux labels, so runs from SELinux and non-SELinux hosts can be told
  apart.
- **This is a deviation from the Phase 0 rule "no `label=disable`":** the isolation SELinux would
  give Pods is not in force on this path, and our measurements depend on k3d's privileged nodes.
  We do not relabel anything, use no `sudo` and add no bypass. Details and what is not verified:
  `docs/methodology/measurement.md`, section 4.
- To run a workload image with plain `docker run` on such a host, add
  `--security-opt label=disable` to that test container yourself.

## Smoke test

`make smoke` runs three Pods in `experiments` on the agent node:

| Case | Arguments | Limits | Must end |
|---|---|---|---|
| `ok` | 200 MiB, 10 CPU-seconds, hold 20 s | 1 CPU, 400Mi | `Succeeded` |
| `oom` | ramp to 512 MiB over 60 s | 1 CPU, 256Mi | `OOMKilled` |
| `throttle` | 15 CPU-seconds, 1 worker | 500m, 128Mi | `Succeeded`, with CFS throttling > 0 in Prometheus |

Each Pod runs under the injected measurement wrapper (see "Run records and
measurement"). For each Pod it asserts:
- the outcome under the OOM rule: `ok` and `throttle` succeed with a wrapper line;
  `oom` is detected as OOM and censored;
- that it ran on the agent node, from the image whose identity was recorded at import;
- that the wrapper read the container's own cgroup (`memory.max` equals the limit);
- that Prometheus has series for **this Pod uid only**, within the Pod's lifetime (O1);
- that swap stayed 0, both in Prometheus and in the wrapper's `memory.swap.peak` (O5);
- for `throttle`, that CFS throttling is > 0 both in the wrapper and in Prometheus.

All Pods share one deadline (`SMOKE_POD_TIMEOUT_SECONDS`). Pod names contain the
run id, so re-running within Prometheus' query window cannot pick up old series.
It prints a summary table, exports the run's metrics, and deletes the Pods.

## Run records and measurement

Every run (`make run` and every smoke run) writes:

```
runs/<run-id>/            run id = <UTC time>-<4 hex>, e.g. 20261109t162459z-af84
  run.json                git commit + dirty flag (null if unknown), strategy, workload, image
                          identity (import record + the imageID each Pod ran), snapshot of
                          versions.env/cluster.env (secrets redacted), host-spec, status
  attempts.jsonl          one line per task attempt: timings, wrapper JSON, outcome
  tasks.jsonl, decisions.jsonl   (`make run`) tasks with features and input_group; one line per
                          decision or engine action (launched / deferred / unschedulable / ...)
  events.jsonl            only if an `Evicted` / `MemoryPressure` event was seen: a clean run has
                          no such file
  dataset.parquet / .csv / .columns.csv   (after `make dataset`)
  logs/<pod>.log          container log
  metrics/<metric>.parquet  Prometheus query_range of the run's Pods (CPU, working set,
                          throttling, swap), selected by run id and Pod uid
```

Pods carry the labels `capstone/run-id`, `capstone/task-id`, `capstone/attempt` and
`capstone/strategy`; kube-state-metrics exposes them on `kube_pod_labels`.

**Measurement wrapper.** An init container (same image as the workload) copies
`src/scaler/measure.sh` (POSIX sh) into an `emptyDir`. The workload then runs as
`/capstone/measure.sh -- <command>`; the image itself is not changed. The wrapper
samples `anon` from the container's own `memory.stat` every 0.5 s. At the end it prints one
`CAPSTONE_MEASURE {...}` line with the exit code, anon peak, `memory.peak`,
`memory.events` (`oom`, `oom_kill`) and `cpu.stat` (exact final counters). While
the command runs it also prints `CAPSTONE_PEAK` lines each time the peak grows by 16 MiB.

**OOM rule.** An attempt is OOM if `oom_kill > 0` or Kubernetes reports
`OOMKilled`. On Kubernetes (cgroup v2) the kernel kills the whole container, so
the final line is missing. The anon peak then comes from the last `CAPSTONE_PEAK`
line, and CPU time from Prometheus (flagged `cpu_source=prometheus`). OOM attempts are
censored: their anon peak is only a lower bound.

**How we measure.** The sizing target is the anon peak, not `memory.peak`; the database is read
into the page cache before round 1; OOM rows are censored. Method, checks and limits:
**`docs/methodology/measurement.md`**.

## Engine and strategy settings

`config/strategies.yaml` holds the defaults (`engine.*`, `na.*`, `vpa.*`, `predictive.*`, `checks.*`). Override per
run with `PARAMS="section.key=value ..."` (or `--param`); an unknown key is an error and the
resolved values are saved in `run.json`. **`max_attempts` is set as `engine.max_attempts`**:
`PARAMS="max_attempts=1"` is rejected (a bare key without a section). Example, as in collection run 2:

```bash
make run WORKLOAD=checkm2 STRATEGY=na INPUT='generated_bins/default/syn_*.fa' PARAMS="engine.max_attempts=1"
```

## Repeating the collection (short)

Needs a cluster with the image built and the data in place. Each run takes 2–3.5 hours; start it
in a terminal that stays open. Run id = the line `==> run <run-id>` that `make run` prints.

```bash
make run WORKLOAD=checkm2 STRATEGY=na  INPUT='synthetic_bins_for_scaling/*.fa'                              # run 1 (100 copy bins)
make run WORKLOAD=checkm2 STRATEGY=na  INPUT='generated_bins/default/syn_*.fa' PARAMS="engine.max_attempts=1" # run 2 (60 generated bins)
make run WORKLOAD=checkm2 STRATEGY=vpa INPUT='synthetic_bins_for_scaling/*.fa'                              # run 3
```

Then `make dataset RUN=<run-id>` for each (or `RUNS="<id1> <id2> <id3>" OUT=collection1`).
The generated bins must exist first (`workloads/checkm2/DATA.md`). Results of the first
collection: `docs/methodology/phase1-collection-results.md`.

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
- **Cluster helper scripts are stdlib-only Python** run by the host `python3`;
  nothing is installed into the system Python. The `scaler` package and
  `make smoke` use `.venv` (official `kubernetes` client, pandas/pyarrow).
- **Workload images are imported into the agent only, not pulled**
  (`imagePullPolicy: Never`): no registry needed. The k3d in use (v5.9; only a minimum version is enforced) has no
  `image import --nodes`, so `make build` streams `docker save` into the
  agent's containerd (`ctr -n k8s.io images import`). The 3 GB CheckM2 image
  never lands on the server node (O19).
- **Image identity is the agent's image ID**, recorded at import and checked
  against the `imageID` each Pod ran. Docker's own image ID changes with every
  rebuild, even when the content is the same (build attestations), so it is
  recorded but not used for the check.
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
  kernel instead: the measurement wrapper samples `anon` from the container's
  own cgroup (the sizing target) and records `memory.peak`. See `docs/methodology/step0-findings.md`
  for why `memory.peak` is not the sizing target for CheckM2 (page cache).
- **The host has swap.** The node containers may use host swap; Pods do not
  (kubelet `NoSwap`), and the `oom` smoke case confirms limits are enforced.
- **`memory.peak` is only meaningful inside a container** (see
  `workloads/dummy/README.md`).
- **`make down` does not remove** the locally built dummy image or pulled
  images from Docker's image store, only the cluster's resources.
