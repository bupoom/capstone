# Task: Phase 1 — run a real workload through our own engine and collect a trustworthy first dataset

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

## Environment
Unchanged from Phase 0 (WSL2, Docker Engine, 11 GiB / 6 cores visible, same pinned tools).
Data collected on WSL is labelled development data (`host_spec.is_wsl=true`); the final dataset
will be re-collected on a cloud Linux VM in a later phase using the same scripts.

## Decisions already made (do not change without asking)
- **Loop = round-based Iterative Predict–Execute Loop with a barrier**, as in the proposal:
  plan a round → launch its Pods → wait until all of them are terminal → observe → update
  strategy state → next round, until the queue is empty.
- **Reference workload = CheckM2**, one bin = one task, no dependencies between tasks (flat DAG).
  The engine must still support `dependencies` in the spec so it is a real DAG engine.
- **requests == limits for every strategy** (Guaranteed QoS) in Phase 1, so OOM and throttling
  are caused only by the decided values. Document this as a deliberate deviation from real VPA.
- **Peak memory comes from the cgroup, not from Prometheus** (README limitation, O2).
- The CheckM2 database is NOT baked into the image (O19); it is mounted read-only from the host.

## Hard constraints (carried over from Phase 0, plus new ones)
- Same scripts must work unchanged on WSL and on a plain cloud Linux VM. No cloud features.
- All tunables in config/env or workload files; pinned versions in `cluster/versions.env`.
- Idempotent `up`/`down`; `set -euo pipefail`; clear error messages.
- Python ≥3.12 in `.venv` only. New Python dependencies are allowed **inside `.venv`**:
  the official `kubernetes` client, `pyyaml`, `pandas`/`pyarrow` (for dataset files). Pin them.
- Workload-agnostic: the engine core must not contain the word "checkm2". A workload is a
  directory; adding a new one must not require editing `src/scaler/`.
- Measurement must not require modifying the workload image.

## Deliverables

### Step 0 — Bring up CheckM2 (gate: stop and report before Step 3 if this fails)
CheckM2 has never been run in this repo.
1. Track the workload code in git (O7): ignore only data folders
   (`checkm2_database/`, `bins/`, `synthetic_bins_for_scaling/`), commit the Dockerfile and scripts,
   and write `workloads/checkm2/DATA.md` with sha256 checksums and how to obtain the data.
2. Build the image without the database. Run ONE bin with plain `docker run`, database mounted
   read-only, under `--memory` and `--cpus` limits. Confirm the output is valid.
3. Measure that run: wall time, CPU time, `memory.peak`, and peak `anon` from `memory.stat`
   (sampled every 0.5 s). Report all four.
   - Reason: page cache from reading the ~2.9 GB database is charged to the container's cgroup,
     so `memory.peak` may approach the limit regardless of real need. Decide (and document) which
     value is the target variable for sizing. Expected: anon peak, with `memory.peak` kept as a column.
4. From the numbers, estimate: max safe parallelism on the agent, runtime of 100 bins, and whether
   `AGENT_MEMORY=6g` is enough. If not, stop and present options.

### Step 1 — Measurement layer (F1, F3, F4; fixes O1, O6, O9, O10)
- **Run ID + run record:** every engine run creates `runs/<run-id>/` with:
  `run.json` (run-id, start/end, git commit + dirty flag (`null` if unknown, O9), strategy + its
  parameters, workload name, image **digest**, snapshot of cluster.env/workload config, host-spec).
  Every Pod gets labels `capstone/run-id`, `capstone/task-id`, `capstone/attempt`, `capstone/strategy`.
- **Image identity (O6):** record image ID/digest at import time; pin base images by `@sha256:`
  in workload Dockerfiles.
- **In-container measurement, injected by the engine:** an init container copies a small POSIX-sh
  wrapper into an `emptyDir`; the engine sets the workload container's command to
  `/capstone/measure.sh -- <workload command>`. The wrapper samples `memory.stat` anon every 0.5 s,
  runs the command, then prints one line prefixed `CAPSTONE_MEASURE ` with JSON:
  exit code, `memory.peak`, max sampled anon, `cpu.stat` (usage_usec, nr_periods, nr_throttled,
  throttled_usec). This also fixes under-reported final CPU/throttling counters.
  If the image has no `/bin/sh`, stop and report.
- **OOM rows are censored:** when the container is OOMKilled the wrapper line is missing; record
  `peak = limit`, `censored = true`, and take CPU from Prometheus as a fallback (flagged).
- **Per-run export (F4):** at run end, `query_range` over the run window for CPU, working set,
  throttling and swap, filtered by `capstone/run-id` (join via kube-state-metrics pod labels or
  pod uid), saved as Parquet in `runs/<run-id>/metrics/`.
- **Smoke test fix (O1):** use a run-id label and select series by pod uid within the Pod's lifetime;
  add the swap == 0 check (O5).

### Step 2 — Workload spec and generic build (F5, F9)
```
workloads/<name>/
  Dockerfile
  workflow.yaml      # tasks, command template, dependencies, data mounts, default resources
  features.py        # optional: input file → feature dict (no workload execution)
  README.md
```
- `workflow.yaml` uses an Argo-like shape (task `name`, `template`, `dependencies`) so it reads like
  the proposal, but it is OUR schema, validated on load with clear errors. Fan-out over input files
  (`for_each: <glob>`) must be supported.
- Data: add a `volumes:` entry to the k3d config mounting `WORKLOAD_DATA_DIR` (new var in
  cluster.env) into the agent only; Pods use read-only `hostPath`.
- `make build WORKLOAD=<name>` builds and imports into the **agent only** (check that the pinned k3d
  supports `image import --nodes`; otherwise use k3d's local registry) and records the digest.
- `features.py` for CheckM2: file size, number of contigs, total length, GC content, N50,
  longest contig. Pure Python, reads FASTA only.

### Step 3 — Engine core (F6, F10, F12)
Package `src/scaler/`. Python `kubernetes` client; **watch** Pods, no polling via `kubectl`.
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
7. OOMKilled → re-queue with `attempt+1`; the strategy decides the new size.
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
- **VPA-analog v1:** per-resource target = P90 of a decaying weighted histogram of observed usage
  (half-life configurable, default 24 h as in the proposal) × (1 + margin, default 0.15, as in the
  VPA recommender); use NA defaults until `min_samples` results exist; on OOM:
  `new = max(prev × 1.2, prev + 100Mi)` (VPA's OOM bump defaults). Parallelism fixed.
Write definitions only (implemented in Phase 2), in `docs/methodology/strategies.md`:
- **HPA-analog:** HPA formula `desired = ceil(current × metric / target)` with
  metric = ready tasks per running slot, tolerance 0.1, bounded by free Allocatable.
- **Predictive:** model trained on features → target usage from previous rounds; cold start = NA.
For each strategy: inputs, formula, parameters with defaults, and where it deviates from the
real Kubernetes autoscaler.

### Step 5 — Dataset (F15) + quality checks
`make dataset RUN=<id>` (and `RUNS=...` to merge) writes `runs/<id>/dataset.parquet` + CSV,
one row per task attempt: run-id, strategy, task-id, attempt, input features, decided cpu/memory,
anon peak, memory.peak, censored flag, CPU time, throttled ratio, wall time, timestamps,
termination reason, host-spec id.
Automatic checks (fail loudly): row count == attempts launched; no nulls except documented ones;
peak ≤ limit; uncensored rows have a wrapper line; Prometheus max working set ≤ wrapper peak
(sanity check against the metrics DB).
First collection on WSL: NA strategy over all bins with generous memory (no OOM, uncensored
peaks) at 2–3 CPU settings. Sizes depend on Step 0 timings.

### Step 6 — Docs
Update README (new targets, workload format, data setup, measurement method) and add
`docs/methodology/measurement.md` explaining why peak memory comes from the cgroup and how
censoring works. These feed the progress report.

## Acceptance criteria
- `make down && make up && make build WORKLOAD=checkm2` from scratch works twice.
- `make smoke` still passes; the O1 scenario (re-run within 30 min) no longer passes falsely.
- `make run WORKLOAD=checkm2 STRATEGY=na` on ≥10 bins completes; every task appears exactly once
  per attempt; the decision log has a reason for every decision.
- Forced OOM test (memory far below need) → retries happen, bump rule applied, run ends.
- `STRATEGY=vpa` run completes and its decisions change after `min_samples`.
- `make dataset` passes all checks on those runs.
- The dummy workload also runs through `make run` (proves the engine is workload-agnostic).
- `make test` and `make lint` pass; new unit tests cover the spec loader, admission check,
  VPA-analog math, OOM bump and dataset checks using fixture data (no cluster needed).

## Out of scope — do not do these
- HPA-analog and Predictive implementations, ML training, metric/comparison reports (Phase 2).
- Statistical tests, Grafana dashboards, API service or web UI, CI, cloud VM runs (Phase 3+).
- CPU pinning/isolation (O3/F7).

## How to work
- Do Step 0 first and report its numbers before writing engine code.
- Small steps, verify each, commit after each working deliverable.
- If a requirement can't be met, stop and explain options instead of silently changing the design.
- If time runs short, cut in this order: VPA-analog implementation → definition only; per-run
  Parquet export → CSV; never cut the measurement wrapper or the dataset checks.

## Suggested schedule (to 2026-11-24)
| Days | Work |
|---|---|
| 10–11 Nov | Step 0 (CheckM2 bring-up + measurements) |
| 12–13 Nov | Step 1 (run-id, wrapper, export, smoke fix) |
| 14–17 Nov | Steps 2–3 (spec, build, engine, NA) |
| 18–19 Nov | Steps 4–5 (VPA-analog, dataset + checks) |
| 20–22 Nov | Dataset collection runs |
| 23–24 Nov | Step 6 docs + progress report |
