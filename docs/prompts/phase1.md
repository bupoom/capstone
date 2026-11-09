# Task: Phase 1 — run a real workload through our own engine and collect a trustworthy first dataset

> **Revision 2 (2026-11-09, after Step 0).** Step 0 is done; its findings changed several
> requirements below. Changes from revision 1 are marked **[r2]**. Full Step 0 numbers:
> `docs/methodology/step0-findings.md`.

## Context
Phase 0 is done: reproducible k3d cluster (server 3g + tainted agent 6g), kube-prometheus-stack,
dummy workload, smoke test, host-spec. See `README.md`, `docs/prompts/phase0.md` and the review in
`docs/explained/99-observations.md` (issue ids `O#` and feature ids `F#` below refer to that file).

The application is still the same design: ONE program with its own DAG engine and decision layer
that creates Pods directly through the Kubernetes API. Argo Workflows is NOT used (this differs
from the original proposal; the HPA/VPA-analog rationale still holds because bare Pods created by
our engine have no scale subresource / targetRef either).

**Deadline driver:** Progress report #1 is due **2026-11-24**. It must show:
1. complete infrastructure (cluster + workflow engine + monitoring) with install scripts and a manual,
2. a dataset that can be used to train the prediction model,
3. definitions and an initial implementation of the autoscaling strategies.

Phase 1 delivers exactly that. Everything else waits for Phase 2.

Measurement accuracy still beats features (Phase 0 principle P1). The dataset is the input to the
VPA-analog and Predictive strategies; wrong numbers here invalidate every later result.

## Step 0 findings that drive this revision [r2]
Measured on the 4 real bins, `--lowmem`, 4g limit, 1 CPU, warm page cache, one run each:

| Bin | Predicted proteins | Anon peak | CPU time |
|---|---|---|---|
| semibin2_rice_medium_bin1 | 509 | 1417 MiB | 194 s |
| semibin2_rice_medium_bin2 | ~560 | 1439 MiB | 197 s |
| metabat2_rice_ce1_bin1 | 2,005 | 1994 MiB | 258 s |
| metabat2_rice_medium_bin1 | ~2,300 | 2074 MiB | 304 s |

- CheckM2 default mode needs > 5.5 GiB per task (OOM at 5600m) → does not fit the 6g agent.
  `--lowmem` fits: 1.4–2.1 GiB anon.
- Anon peak ≈ 1.23 GiB fixed + ~0.36 MiB per predicted protein; CPU time ≈ 163 s + ~0.06 s/protein.
  Resource use **does** depend on the input, so the proposal's hypothesis is testable.
- `memory.peak` always reaches the limit (page cache from reading the 2.9 GB database).
  It does not reflect need. **The sizing target is anon peak.**
- Single-threaded and CPU-bound: CPU time ≈ wall time, throttling negligible at 1 CPU.
- Only 4 distinct inputs exist (the 100 synthetic bins are byte copies, 25 per real bin), in two
  clusters, max 1.88 MB. Not enough input variety to train or validate a model.
- Under Docker the OOM killer killed DIAMOND, not the wrapper, so "wrapper line missing" is not a
  valid OOM signal.
- The host is native Fedora with SELinux enforcing; containers cannot read the data folders
  without a container label.

## Environment [r2]
- **Dev/collection host: native Fedora Linux**, 8 cores, 15.4 GiB RAM, cgroup v2,
  **SELinux enforcing**, Docker Engine. `host_spec.is_wsl=false`.
- Cluster sizing unchanged: `SERVER_MEMORY=3g`, `AGENT_MEMORY=6g` (desktop needs the rest).
- Scripts must still work unchanged on WSL and on a plain cloud Linux VM (with or without SELinux).
- Same pinned tools as Phase 0. Never use `sudo` without asking; the only expected exception is
  the one-time SELinux relabel in Step 2, which must be documented and asked for.

## Decisions already made (do not change without asking)
- **Loop = round-based Iterative Predict–Execute Loop with a barrier**, as in the proposal:
  plan a round → launch its Pods → wait until all of them are terminal → observe → update
  strategy state → next round, until the queue is empty.
- **Reference workload = CheckM2 1.0.2, DIAMOND 2.0.4, Python 3.8, always with `--lowmem`** [r2].
  One bin = one task, no dependencies (flat DAG). The engine must still support `dependencies`.
- **requests == limits for every strategy** (Guaranteed QoS), so OOM and throttling are caused
  only by the decided values. Document this as a deliberate deviation from real VPA.
- **Sizing target = anon peak** sampled from `memory.stat` [r2]. `memory.peak` is kept as a column
  but never used for sizing.
- **CPU = 1 core per task** in Phase 1 (the workload is single-threaded) [r2]; strategies size
  memory only. CPU time is still recorded for Phase 2.
- The CheckM2 database is NOT baked into the image (O19); it is mounted read-only from the host.
- **Warm page cache policy** [r2]: every run starts with the database already in the page cache
  (warm-up step in Step 3), so all strategies start from the same state.

## Hard constraints (carried over from Phase 0, plus new ones)
- All tunables in config/env or workload files; pinned versions in `cluster/versions.env`.
- Idempotent `up`/`down`; `set -euo pipefail`; clear error messages.
- Python ≥3.12 in `.venv` only. New Python dependencies are allowed **inside `.venv`**:
  the official `kubernetes` client, `pyyaml`, `pandas`/`pyarrow`. Pin them.
- Workload-agnostic: the engine core must not contain the word "checkm2". A workload is a
  directory; adding a new one must not require editing `src/scaler/`.
- Measurement must not require modifying the workload image.
- **No `label=disable` / SELinux bypass in the cluster path** [r2]; that was acceptable only for
  the Step 0 test containers.
- **No target leakage** [r2]: model features must be computable from the input file *before* the
  task runs. CheckM2 outputs (e.g. `Total_Coding_Sequences`, completeness) may be stored for
  analysis but must be flagged as post-hoc columns and never used as inputs.

## Deliverables

### Step 0 — Bring up CheckM2 — **DONE** (commits 77e3c73, 6b1c5ce, d426d1a)
Left over, do during Step 2: pin the base image and the Miniforge download by digest/checksum
(O6), and fill in the bin provenance TODO in `workloads/checkm2/DATA.md`.

### Step 1 — Measurement layer (F1, F3, F4; fixes O1, O6, O9, O10)
- **Run ID + run record:** every engine run creates `runs/<run-id>/` with:
  `run.json` (run-id, start/end, git commit + dirty flag (`null` if unknown, O9), strategy + its
  parameters, workload name, image **digest**, snapshot of cluster.env/workload config, host-spec,
  warm-up result). Every Pod gets labels `capstone/run-id`, `capstone/task-id`, `capstone/attempt`,
  `capstone/strategy`.
- **Image identity (O6):** record image ID/digest at import time.
- **In-container measurement, injected by the engine:** an init container copies a small POSIX-sh
  wrapper (the image's `/bin/sh` is dash: no bashisms) into an `emptyDir`; the engine sets the
  workload container's command to `/capstone/measure.sh -- <workload command>`. The wrapper samples
  `memory.stat` anon every 0.5 s, runs the command, then prints one line prefixed
  `CAPSTONE_MEASURE ` with JSON: exit code, max sampled anon, `memory.peak`, `memory.events`
  (`oom`, `oom_kill`), `cpu.stat` (usage_usec, nr_periods, nr_throttled, throttled_usec).
  Reuse the Step 0 draft wrapper (scratchpad `step0/`), moved into the repo.
- **OOM detection [r2]:** a task attempt is OOM if `memory.events oom_kill > 0` **or** the
  Kubernetes termination reason is `OOMKilled`. On cgroup v2 the kubelet may kill the whole
  container (wrapper included), so the wrapper line may be missing; then use the Kubernetes reason,
  and take CPU from Prometheus as a flagged fallback.
- **Censoring [r2]:** OOM rows get `censored = true` and `anon_peak` = max sampled value
  (a lower bound of the true need). Never treat it as the true peak.
- **Per-run export (F4):** at run end, `query_range` over the run window for CPU, working set,
  throttling and swap, filtered by `capstone/run-id` (join via kube-state-metrics pod labels or
  pod uid), saved as Parquet in `runs/<run-id>/metrics/`.
- **Smoke test fix (O1):** use a run-id label and select series by pod uid within the Pod's lifetime;
  add the swap == 0 check (O5).

### Step 2 — Workload spec, data mounts, input variety (F5, F9)
```
workloads/<name>/
  Dockerfile
  workflow.yaml      # tasks, command template, dependencies, data mounts, default resources
  features.py        # optional: input file → feature dict (no workload execution)
  tools/             # optional: workload-specific helpers (e.g. input generators)
  README.md
```
- `workflow.yaml` uses an Argo-like shape (task `name`, `template`, `dependencies`) so it reads like
  the proposal, but it is OUR schema, validated on load with clear errors. Fan-out over input files
  (`for_each: <glob>`) must be supported. CheckM2's `--lowmem` lives in its command template.
- **Data mounts:** add a `volumes:` entry to the k3d config mounting `WORKLOAD_DATA_DIR` (new var in
  cluster.env) into the agent only; Pods use read-only `hostPath`.
- **SELinux [r2]:** `make check` detects SELinux (`getenforce`, if present). When enforcing, it
  verifies the data dir carries a container-readable label and, if not, fails with the exact
  one-time command to run (e.g. `sudo chcon -R -t container_file_t <dir>`; prefer a persistent
  `semanage fcontext` rule if available). Hosts without SELinux skip this check. Document it in
  the README. Ask before running any `sudo`.
- `make build WORKLOAD=<name>` builds and imports into the **agent only** (check that the pinned k3d
  supports `image import --nodes`; otherwise use k3d's local registry) and records the digest.
  The image is ~3.1 GB: check free disk against the agent's `imagefs` eviction threshold first.
- `features.py` for CheckM2 (pure Python, FASTA only): file size, number of contigs, total length,
  GC content, N50, longest contig. Predicted protein count is the strongest signal seen in Step 0
  but needs a gene caller: list adding a pre-run Prodigal step as an option for Phase 2; do not
  build it now.
- **Synthetic input generator [r2]** `workloads/checkm2/tools/make_synthetic.py`:
  - *subsample*: from each real bin, keep a random fraction of contigs (e.g. 0.1–1.0);
  - *merge*: concatenate contigs from 2–4 real bins to exceed the current 1.88 MB maximum
    (target up to ~6 MB, then check the anon peak still fits under 4g in a single test run);
  - deterministic: `--seed`; same seed → byte-identical output (verified by sha256);
  - writes `manifest.csv` (file, method, source bins, fraction, seed, sha256) next to the output;
    outputs stay out of git, the manifest and generator command go in `DATA.md`.
  - Methodology note: these bins are not biologically realistic (completeness/contamination become
    meaningless); they are valid only for studying resource use. State this in the docs.
  - Default set: ~60 bins spread evenly over total length.

### Step 3 — Engine core (F6, F10, F12)
Package `src/scaler/`. Python `kubernetes` client; **watch** Pods, no polling via `kubectl`.
Run start: **warm-up** [r2] — one Pod on the agent reads the whole database (`cat > /dev/null`);
record its duration in `run.json`.
Round loop:
1. `ready` = tasks whose dependencies succeeded and that are not running/finished.
2. `plan = strategy.plan_round(ctx)` → parallelism `p` and, for each chosen task, a decision
   `{cpu, memory}` plus a human-readable `reason`. Measure decision latency.
3. **Admission check:** each decision must fit the agent's Allocatable and the round must fit in
   total; otherwise clamp and log the clamp. A task that can never fit is marked `unschedulable`
   and the run continues.
4. Create Pods (nodeSelector + toleration for the agent, as in `smoke.py:pod_manifest`).
5. Barrier: wait until every Pod of the round is terminal; per-task timeout from config.
6. Observe: build one `TaskResult` per attempt (timings below, wrapper JSON, termination reason).
7. OOM (Step 1 rule) → re-queue with `attempt+1`; the strategy decides the new size.
   Stop after `max_attempts` (config, default 3) and mark `failed`. The run never loops forever.
8. `strategy.observe(results)`; append the decision log line (round, task, decision, reason).
Timestamps per attempt: `enqueued_at` (task became ready), `submitted_at`, `scheduled_at`
(PodScheduled), `started_at`, `finished_at`. Queueing delay = `started_at − enqueued_at`.
CLI: `python -m scaler run --workload checkm2 --strategy na --input <glob>` and
`make run WORKLOAD=... STRATEGY=... INPUT=...`.

### Step 4 — Strategies (F11): definitions for all four, implementation for two
Interface (one file, used by every strategy):
```python
class Strategy(Protocol):
    name: str
    def plan_round(self, ctx: RoundContext) -> RoundPlan: ...
    def observe(self, results: list[TaskResult]) -> None: ...
```
`RoundContext` exposes: ready tasks with features and previous attempts, node allocatable,
history of completed results. Strategies never call Kubernetes themselves.

Implement now:
- **NA (No Autoscaling):** fixed `cpu`, `memory`, parallelism from config. Control group.
  Default [r2]: `cpu=1`, `memory=2560Mi`, `parallelism=2` (largest real bin 2074 MiB anon + margin;
  2 × 2560Mi fits in the 5691 MiB Allocatable).
- **VPA-analog v1:** memory target = P90 of a decaying weighted histogram of observed **anon peaks**
  (half-life configurable, default 24 h as in the proposal) × (1 + margin, default 0.15, as in the
  VPA recommender); use NA defaults until `min_samples` uncensored results exist; on OOM:
  `new = max(prev × 1.2, prev + 100Mi)` (VPA's OOM bump defaults). Parallelism = as many tasks as
  fit in Allocatable at the decided size (cap from config). This is what lets per-task sizing show
  its benefit: Step 0 suggests 3 small tasks fit where NA fits 2.
Write definitions only (implemented in Phase 2), in `docs/methodology/strategies.md`:
- **HPA-analog:** HPA formula `desired = ceil(current × metric / target)` with
  metric = ready tasks per running slot, tolerance 0.1, bounded by free Allocatable.
- **Predictive:** model trained on pre-run input features → anon peak (and CPU time) from previous
  rounds; cold start = NA; must not use post-hoc columns.
For each strategy: inputs, formula, parameters with defaults, and where it deviates from the
real Kubernetes autoscaler.

### Step 5 — Dataset (F15) + quality checks
`make dataset RUN=<id>` (and `RUNS=...` to merge) writes `runs/<id>/dataset.parquet` + CSV,
one row per task attempt: run-id, strategy, task-id, attempt, input file sha256, synthetic
provenance (from `manifest.csv`, empty for real bins), pre-run features, decided cpu/memory,
**anon peak (target)**, memory.peak, oom_kill count, censored flag, CPU time, throttled ratio,
wall time, timestamps, termination reason, host-spec id, and post-hoc CheckM2 outputs in columns
prefixed `posthoc_`.
Automatic checks (fail loudly): row count == attempts launched; no nulls except documented ones;
anon peak ≤ limit; uncensored rows have a wrapper line; OOM rows are censored; no `posthoc_`
column is listed as a model feature; Prometheus max working set is consistent with the wrapper
(sanity check against the metrics DB, which the proposal's KPI requires).

**First collection [r2]** (each run fits in one evening/night; estimates assume ~200–310 s per task):
1. NA over the 100 copy bins → 25 repeats per real bin = run-to-run variation (~3.5 h).
2. NA over the ~60 generated bins with `memory=3Gi` (uncensored peaks across a wide input range).
3. VPA-analog over the 100 copy bins, to show the strategy working end to end.

### Step 6 — Docs
Update README (new targets, workload format, data setup, SELinux note, measurement method) and add
`docs/methodology/measurement.md` explaining: anon peak vs `memory.peak` and page cache, the warm
cache policy, OOM detection and censoring, and the synthetic-input limitation. These feed the
progress report.

## Acceptance criteria
- `make down && make up && make build WORKLOAD=checkm2` from scratch works twice, on this SELinux
  host, without any SELinux bypass.
- `make smoke` still passes; the O1 scenario (re-run within 30 min) no longer passes falsely.
- `make run WORKLOAD=checkm2 STRATEGY=na` on ≥10 bins completes; every task appears exactly once
  per attempt; the decision log has a reason for every decision.
- Forced OOM test (e.g. `memory=1Gi`) → OOM detected by the Step 1 rule, rows censored, retries
  follow the bump rule, run ends.
- `STRATEGY=vpa` run completes, its decisions change after `min_samples`, and it runs more than
  2 tasks in at least one round.
- `make_synthetic.py` with the same seed twice → identical sha256 for every file.
- `make dataset` passes all checks on those runs.
- The dummy workload also runs through `make run` (proves the engine is workload-agnostic).
- `make test` and `make lint` pass; new unit tests cover the spec loader, admission check,
  VPA-analog math, OOM bump, OOM/censoring rule, synthetic generator determinism and dataset checks
  using fixture data (no cluster needed).

## Out of scope — do not do these
- HPA-analog and Predictive implementations, ML training, metric/comparison reports (Phase 2).
- Pre-run Prodigal feature step (Phase 2 option).
- Statistical tests, Grafana dashboards, API service or web UI, CI, cloud VM runs (Phase 3+).
- CPU pinning/isolation (O3/F7). Running CheckM2 without `--lowmem`.

## How to work
- Small steps, verify each, commit after each working deliverable, stop and report after each Step.
- If a requirement can't be met, stop and explain options instead of silently changing the design.
- If time runs short, cut in this order: collection run 3 → VPA-analog implementation becomes
  definition only → per-run Parquet export becomes CSV. Never cut the measurement wrapper,
  the input generator or the dataset checks.

## Suggested schedule (to 2026-11-24)
| Days | Work |
|---|---|
| 9 Nov | Step 0 — done |
| 10–11 Nov | Step 1 (run-id, wrapper, OOM rule, export, smoke fix) |
| 12–14 Nov | Step 2 (spec, data mounts + SELinux, build, features, synthetic generator) |
| 15–17 Nov | Step 3 (engine, warm-up, NA) |
| 18–19 Nov | Steps 4–5 (VPA-analog, dataset + checks) |
| 19–22 Nov | Collection runs (overnight) |
| 23–24 Nov | Step 6 docs + progress report |
