# Task: Phase 1 — run a real workload through our own engine and collect a trustworthy first dataset

> **Revision 3 (2026-11-12, after the rev 2 review and Steps 1–2).** Applies the action items of
> `docs/reviews/2026-11-10-phase1-spec-rev2/consolidated_review_report.md` (A1–A14 here; A15–A17
> and the nits are listed under Step 6) and the owner's decisions on SELinux and the VPA
> criterion. Where the Step 1–2 code was the better design, the text now describes the code.
> Changes from revision 2 are marked **[r3]**, changes from revision 1 **[r2]**. Decisions after the
> rev 3 review are marked **[r3.1]** (raw-fact attempt records, `<section>.<key>` params, engine-only
> admission, Step 3 split). Decisions after the Step 5 gate run are marked **[r3.2]** (synthetic
> range moved to 0.5–4.5 Mbp, `events.jsonl` written only on events, `agent-memstat.sh`).
> Step 0 numbers: `docs/methodology/step0-findings.md`.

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
Measured on the 4 real bins with plain `docker run`, `--lowmem`, 4 GiB limit, 1 CPU, warm page
cache, one run each:

| Bin | Predicted proteins¹ | Anon peak | CPU time |
|---|---|---|---|
| semibin2_rice_medium_bin1 | 509 | 1417 MiB | 194 s |
| semibin2_rice_medium_bin2 | 595 [r3] | 1439 MiB | 197 s |
| metabat2_rice_ce1_bin1 | 2,005 | 1994 MiB | 258 s |
| metabat2_rice_medium_bin1 | 2,338 [r3] | 2074 MiB | 304 s |

¹ CheckM2's `Total_Coding_Sequences`, a post-hoc output: never a model input.

- CheckM2 default mode needs more than 5600 MiB (5.47 GiB) per task (OOM at a 5600 MiB limit) [r3]
  → does not fit the 6g agent. `--lowmem` fits: 1417–2074 MiB (1.38–2.03 GiB) anon [r3].
- Inside the real-bin range, a two-point fit gives anon peak ≈ 1234 MiB (1.21 GiB) + 0.36 MiB per
  predicted protein and CPU time ≈ 163 s + 0.06 s/protein [r3]. Resource use **does** depend on
  the input, so the proposal's hypothesis is testable.
- **Memory saturates above the real-bin range [r3].** The 6.0 Mbp merge (7,663 predicted
  proteins) peaked at 2209 MiB anon, CPU 676 s; the linear fit would predict ≈ 3990 MiB. Do not
  extrapolate the fit.
- `memory.peak` includes page cache from reading the 2.87 GiB database [r3] and reached the limit
  on the largest bin (2449–4096 MiB on the 4 bins). It does not reflect need. **The sizing target
  is anon peak** (exact definition: Dataset contract).
- Single-threaded and CPU-bound: CPU time ≈ wall time, throttling negligible at 1 CPU.
- Only 4 distinct inputs exist. The 100 *copy bins* (`synthetic_bins_for_scaling/`) are byte
  copies, 25 per real bin, in two size clusters. The largest real bin is 1.84 Mbp (file size
  1.88 MB = 1.79 MiB) [r3]. Not enough input variety to train or validate a model.
- Under Docker the OOM killer killed DIAMOND, not the wrapper, so "wrapper line missing" is not a
  valid OOM signal.
- The host is native Fedora with SELinux enforcing; plain Docker containers cannot read the data
  folders without a label change or `label=disable`.

## Environment [r2]
- **Dev/collection host: native Fedora Linux**, 8 cores, 15.4 GiB RAM, 8 GiB zram swap, cgroup v2,
  **SELinux enforcing**, Docker Engine. `host_spec.is_wsl=false`.
- Cluster sizing unchanged: `SERVER_MEMORY=3g`, `AGENT_MEMORY=6g` (desktop needs the rest).
  Agent Allocatable = 5691.5 MiB; node-exporter requests 32 MiB of it.
- Scripts must still work unchanged on WSL and on a plain cloud Linux VM (with or without SELinux).
- Same pinned tools as Phase 0. **Never use `sudo`** [r3] (the SELinux relabel exception of rev 2
  is gone; see Hard constraints).

## Decisions already made (do not change without asking)
- **Loop = round-based Iterative Predict–Execute Loop with a barrier**, as in the proposal:
  plan a round → launch its Pods → wait until all of them are terminal → observe → update
  strategy state → next round, until no task is ready, running or waiting for a retry [r3].
- **Reference workload = CheckM2 1.0.2, DIAMOND 2.0.4, Python 3.8 (inside the image), always with
  `--lowmem`** [r2]. One bin = one task, no dependencies (flat DAG). The engine must still support
  `dependencies`.
- **requests == limits for every strategy** (Guaranteed QoS), so a container OOM is caused only by
  the decided values. Document this as a deliberate deviation from real VPA. Node-level effects
  (eviction, agent OOM) are not excluded by this; they are detected (Step 3) and checked by the
  gate run (Step 5) [r3].
- **Sizing target = anon peak** sampled from `memory.stat` [r2], defined in the Dataset contract
  [r3]. `memory.peak` is kept as a diagnostic column but never used for sizing.
- **CPU = 1 core per task** in Phase 1 (the workload is single-threaded) [r2]; strategies size
  memory only. CPU time is still recorded for Phase 2.
- The CheckM2 database is NOT baked into the image (O19); it is mounted read-only from the host.
- **Warm page cache at run start; residency recorded** [r3, replaces the rev 2 policy]: every run
  starts with a warm-up that reads the database into the page cache (Step 3), so all strategies
  start from the same state. Whether it *stays* cached is not controlled: 2 tasks of ≈2 GiB anon
  leave less cache room than the 2.87 GiB database, and this differs with parallelism. The wrapper
  records per-attempt I/O counters (Step 1 follow-ups) so wall/CPU-time differences can be
  attributed. Cache state does not affect the anon target.
- **Workflow `defaults.resources` = NA baseline = VPA cold start** [r3] (see Configuration).

## Hard constraints (carried over from Phase 0, plus new ones)
- All tunables in config/env or workload files; pinned versions in `cluster/versions.env`
  (Python pins in `pyproject.toml`, the CheckM2 environment in its conda lock).
- Idempotent `up`/`down`; `set -euo pipefail`; clear error messages.
- Python ≥3.12 in `.venv` only. New Python dependencies are allowed **inside `.venv`**:
  the official `kubernetes` client, `pyyaml`, `pandas`/`pyarrow`. Pin them.
- Workload-agnostic: the engine core must not contain the word "checkm2" (any case). A workload is
  a directory; adding a new one must not require editing `src/scaler/`.
- Measurement must not require modifying the workload image.
- **SELinux [r3, replaces "no label=disable"]:** We add no SELinux bypass of our own. k3d runs its
  nodes as privileged Docker containers, which SELinux does not confine; Pods read the data mount
  through the node. `make check` detects SELinux and the privileged node, host-spec records both,
  and the README and measurement.md state this as a deviation. No relabel, no sudo. Hosts without
  SELinux (e.g. the Phase 3 cloud VM) are unaffected.
- **No target leakage** [r2, r3]: the model features are exactly the dataset's `pre_*` columns
  (= the workload's `features.FEATURE_NAMES`), computable from the input file *before* the task
  runs. Every other column (ids, decided/applied resources, measurements, CheckM2 outputs) is
  never a model input. See the column roles below.

## Dataset contract [r3]
One dataset row = one **attempt** of one task (a task is one input file; a run is one
`make run`). Memory is in **bytes** and CPU in **millicores** everywhere in code and data;
Kubernetes quantity strings (`2560Mi`) appear only in config and Pod manifests.

**Target.**
- `target_anon_peak_bytes` = the maximum of the workload container's cgroup `memory.stat` `anon`,
  sampled every 0.5 s by the wrapper. It is a **lower bound** of the true peak even when
  uncensored (sampling), and it excludes shmem and kernel memory. It is **valid only when
  `status == succeeded`**, and then its `anon_peak_source` must be `wrapper` (final line).
- OOM rows: `censored = true`, `target_anon_peak_bytes = null`, and
  `target_censor_bound_bytes` = the **applied** memory limit of that attempt (the true need is at
  least this). The sampled or progress-line anon of an OOM row is kept only as
  `diag_anon_sampled_bytes`, with `anon_peak_source` `wrapper` / `wrapper_progress` / null.
- Every other status: target null, censor bound null, `censored = false`. These rows are not
  training rows.

**Attempt statuses** (column `status`; precedence top to bottom):

| status | rule | Pod? | retried? |
|---|---|---|---|
| `skipped_upstream_failed` | a dependency ended not `succeeded` | no | no |
| `unschedulable` | first attempt's decision exceeds free Allocatable (Step 3) | no | no |
| `oom` | `memory.events oom_kill > 0` **or** container reason `OOMKilled` | yes | yes |
| `evicted` | Pod `status.reason == Evicted` | yes | no |
| `timeout` | Pod `status.reason == DeadlineExceeded` (`activeDeadlineSeconds`) | yes | no |
| `succeeded` | exit code 0, reason `Completed`, no signal above | yes | — |
| `failed` | anything else terminal (non-zero exit, init/image error) | yes | no |

Each task also gets a final `task_status` (`succeeded` / `failed` / `unschedulable` /
`skipped_upstream_failed`) and, when failed, `failure_reason` (`max_attempts` / `evicted` /
`timeout` / `error` / `bump_exceeds_allocatable`). **[r3.1]** `task_status` is written on a task's
last attempt record only; `failure_reason` is null unless the task failed, and either may be null
for a succeeded task (the attempt `status` already says it).

**Attempt records store raw facts [r3.1].** `attempts.jsonl` holds what was observed, not derived
labels: wrapper final JSON, last `CAPSTONE_PEAK`, container termination (reason, exit code),
Pod phase and `status.reason`, decided and applied resources, timestamps. ONE function,
`measurement.classify(raw)`, maps them to `status`, `censored`, the target and the censor bound;
the engine and `make dataset` both call it, so they cannot disagree.

**Column roles by prefix.**
- `pre_*` — pre-run input features, exactly `features.FEATURE_NAMES` prefixed. The **only**
  allowed model inputs.
- `target_*` — `target_anon_peak_bytes`, `target_censor_bound_bytes`.
- `diag_*` — every other measurement: sampled anon, `memory.peak`, `memory.max`, swap peak, OOM
  counters, exit code, termination and Pod reasons, CPU time, throttling, wall time, I/O counters,
  Prometheus maxima, generator manifest columns (`diag_manifest_*`).
- `posthoc_*` — workload outputs parsed by the `posthoc:` hook (succeeded rows only).
- No prefix — identity and run design: `run_id`, `strategy`, `task_id`, `attempt`, `round`,
  `status`, `task_status`, `failure_reason`, `censored`, `input_path`, `input_sha256`,
  `input_group`, `host_spec_id`, `pod_name`, `pod_uid`, decided and applied cpu/memory
  (`applied_memory_bytes`), `anon_peak_source`, `cpu_source`, timestamps.
- `input_group` — the leakage group of the input: the generator's `source_bins` for generated
  bins, the real-bin name for real and copy bins (matched by sha256), else `input_sha256`. It
  comes from an optional workload hook `input_group(path) -> str` in `features.py` (default:
  sha256: byte-identical files then always share a group, so they cannot straddle a train/test
  split, and without a hook nothing else is known about how inputs relate). Phase 2 must split train/test by it (enforcement is Phase 2).

**Allowed nulls** (any other null fails `make dataset`):
- `target_anon_peak_bytes`: when `status != succeeded`. `target_censor_bound_bytes`: when
  `status != oom`.
- No Pod (`unschedulable`, `skipped_upstream_failed`): every Pod, applied, timestamp-after-submit
  and `diag_*` column.
- No wrapper final line (normal for in-cluster OOM: the container is killed as a group, and for
  evictions): every wrapper-only `diag_*` column (`memory.peak`, `memory.max`, swap peak,
  `oom_kill`, cgroup CPU stats, I/O counters, wrapper wall time). `diag_anon_sampled_bytes` and
  `anon_peak_source` are additionally null when no progress line was printed either.
- `diag_cpu_seconds`: when neither the wrapper nor the Prometheus export has it (`cpu_source`
  says which one was used).
- `diag_termination_reason` / `diag_exit_code`: when the container never terminated (evicted
  before start).
- `failure_reason`: unless the task failed; `task_status`: on attempt records that are not the
  task's last [r3.1].
- `posthoc_*`: when `status != succeeded`. `diag_manifest_*`: inputs not listed in a generator
  `manifest.csv` (real and copy bins).
- `pre_*`: never null (feature errors abort the run at start); absent when the workload has no
  features file (dummy).

## Deliverables

### Step 0 — Bring up CheckM2 — **DONE** (commits 77e3c73, 6b1c5ce, d426d1a)
The O6 pins were done in Step 2. The bin provenance TODO moved to Step 6 [r3].

### Step 1 — Measurement layer — **DONE** (commit d25d72f) [r3]
What exists (this text now describes the code):
- **Run ID + run record:** `runs/<run-id>/run.json` (run-id `YYYYMMDDtHHMMSSz-xxxx`, start/end,
  git commit + dirty flag (`null` if unknown, O9), strategy + params, workload config, image
  records, config snapshot, host-spec, warm-up result) and `attempts.jsonl`. Pod labels
  `capstone/run-id`, `capstone/task-id`, `capstone/attempt`, `capstone/strategy`.
- **Image identity (O6):** at build time `cluster/image_record.py` writes
  `runs/images/<image>.json` with the Docker image ID and the agent's containerd image ID (no
  registry is used, so there is no registry digest). Run records copy it.
- **Wrapper:** `src/scaler/measure.sh` (POSIX sh). `measurement.inject_wrapper` adds an init
  container that writes the script (passed in an env var, via `printf`) into an `emptyDir`, and
  sets the workload command to `/capstone/measure.sh -- <command>`. The init container has
  requests == limits (100m/32Mi), so the Pod stays Guaranteed. The wrapper samples `memory.stat`
  `anon` every 0.5 s, prints `CAPSTONE_PEAK {"anon_bytes":N}` each time the maximum grows by
  16 MiB, and at exit one line `CAPSTONE_MEASURE {...}` with keys `version, exit_code, wall_ns,
  anon_peak_bytes, samples, interval_s, memory_peak_bytes, swap_peak_bytes, memory_max, oom,
  oom_kill, usage_usec, user_usec, system_usec, nr_periods, nr_throttled, throttled_usec`.
- **OOM rule:** OOM if `oom_kill > 0` **or** reason `OOMKilled`. In the cluster the kernel kills the
  whole container (the kubelet sets `memory.oom.group` on cgroup v2), so the final line is lost and
  `OOMKilled` is the signal; anon then comes from the last `CAPSTONE_PEAK` line (up to 16 MiB
  below the sampled max; diagnostic only), CPU from Prometheus (`cpu_source = prometheus`).
- **Per-run export (F4):** `query_range` over the run window, selected by pod uid, saved as Parquet
  in `runs/<run-id>/metrics/`.
- **Smoke test (O1, O5):** run-id label, series by pod uid within the Pod's lifetime, swap == 0.

**Follow-ups [r3, r3.1] — all done (classify in 3a, the rest in 3b):**
- Wrapper: also record at exit `io.stat` `rbytes` (summed over devices) and `memory.stat`
  `pgmajfault` and `workingset_refault_file` (warm-cache residency, A10); `null` where the kernel does not expose a counter. Added to the
  final line as `io_rbytes`, `pgmajfault`, `workingset_refault_file`.
- Export: add `container_memory_rss` to `EXPORT_METRICS` (Prometheus check, Step 5).
- `run.json`: record at run start the CPU frequency governor (distinct values of
  `/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor`, null if absent) and `/proc/loadavg`
  (`run.json` keys `cpu_governor` (sorted list), `loadavg` (string)).
- `classify`: implement the status table of the Dataset contract (read the Pod-level
  `status.reason` for `Evicted` / `DeadlineExceeded`), and set the censor bound from the applied
  limit. **[r3.1] Done in 3a.**

### Step 2 — Workload spec, data mounts, input variety — **DONE** (commit a9124d4) [r3]
```
workloads/<name>/
  Dockerfile
  workflow.yaml      # tasks, command templates, dependencies, volumes, default resources, hooks
  features.py        # optional: input file → feature dict (no workload execution)
  posthoc.py         # optional [r3]: container log → post-hoc output dict
  tools/             # optional: workload-specific helpers (e.g. input generators)
  README.md
```
What exists (this text now describes the code):
- `workflow.yaml` uses an Argo-like shape but is OUR schema (`src/scaler/spec.py`), validated on
  load; unknown keys are errors. Volumes are data volumes (`data_path` under `WORKLOAD_DATA_DIR`,
  mounted read-only) or scratch (`emptyDir`). Fan-out is `for_each: {volume, glob}`: the glob is
  relative to that volume's `data_path`, without `..`. CheckM2's `--lowmem` is in its template.
- **Data mount:** k3d mounts `WORKLOAD_DATA_DIR` read-only (`:ro`, no `:z`) into the agent only at
  `WORKLOAD_DATA_NODE_DIR`; Pods use read-only `hostPath` volumes below it.
- **SELinux [r3]:** `make check` prints the SELinux mode (`getenforce`; hosts without it skip).
  When the cluster exists, `check_agent_data_access` (`cluster/lib.sh`) verifies the agent can
  read the data dir and, when SELinux is enforcing, that the agent node container is privileged
  with `label=disable` (set by Docker for privileged containers, not by us); otherwise it fails
  and says why. Host-spec records `host.selinux` and the node container's privileged flag,
  security options and the SELinux labels of k3s and of `docker exec`. Nothing is relabelled.
- `make build WORKLOAD=<name>` builds and streams the image into the **agent only** with
  `docker save | ctr -n k8s.io images import` (the pinned k3d v5.9 has no `image import --nodes`),
  after checking the agent's free disk against twice the image size + the 5 % `imagefs` eviction
  threshold + 1 GiB; then records the image identity (Step 1).
- `features.py` for CheckM2 (pure Python, FASTA only): `file_size_bytes, n_contigs, total_length,
  gc_content, n50, longest_contig`. A pre-run Prodigal step (protein count) stays a Phase 2 option.
- **Synthetic input generator** `workloads/checkm2/tools/make_synthetic.py`, stdlib, deterministic
  (`--seed`; each output bin has its own RNG seeded with `"<seed>:<key>"`):
  - `set` (the default set): `--count` target total lengths spread evenly over
    `[--min-bp, --max-bp]`; targets up to the largest real bin are subsamples of one bin to the
    target bp, larger ones are merges of 2–4 bins;
  - `subsample`: keep a random fraction of a bin's contigs (`--fraction` = contig fraction);
  - `merge`: pool 2–4 bins, shuffle, take contigs until `--target-bp`; if the pool is too short,
    more shuffled passes are added with headers suffixed `__copyK` (content repeats);
  - `manifest.csv` columns: `file, method, source_bins, fraction, target_bp, total_bp, n_contigs,
    copies, seed, key, sha256`; the manifest `fraction` is the **bp** fraction of the source bin.
  - **[r3.2] Default set `generated_bins/default/`: 60 bins, 0.5–3.4 Mbp, seed 42** (generator
    defaults `--count 60 --min-bp 500000 --max-bp 3400000`; 3.4 Mbp = unique-sequence pool of the 4 real bins, 3,400,184 bp, the largest size without repeated contigs; merges pool contigs by sequence hash because the two semibin2 bins are contained in metabat2_rice_medium_bin1). The r3.1 set (0.2–6.0 Mbp) is
    recoverable with `--min-bp 200000 --max-bp 6000000` or from git (f189e21); its command is kept in
    `DATA.md`. Reason: gate run 20261112t212009z-5b68 (10 bins of 5.1–6.0 Mbp) gave anon peak
    2202–2215 MiB for CDS 6455–7595 (≈ flat), against 1416–2075 MiB for the 4 real bins
    (CDS 509–2338): peak saturates above ≈ 2.3k CDS, so large bins carry no signal. The new
    range reaches 3.4 Mbp, so no generated bin repeats a contig (the first draft, 0.5–4.5 Mbp, repeated contigs above 4.29 Mbp, and its identical-sequence contigs started at 1.88 Mbp). Pilot
    (8 bins; peak rises to 3.9 Mbp, then falls back to the plateau at 4.5 Mbp, where contigs repeat) results: `docs/methodology/synthetic-range-pilot.md`. The old set text below
    (17 subsamples, 43 merges, 18 repeated) describes the r3.1 set only.
  - These bins are not biologically realistic; they are valid only for studying resource use.

### Step 3 — Engine core (F6, F10, F12) — split in two [r3.1]
**3a and 3b are DONE.** **3a** = configuration, Pod builder, engine loop, admission, retries, run files, NA strategy,
CLI. **3b** = warm-up and post-hoc hooks (and their `spec.py` validation), the Step 1
follow-ups except `classify`. 3a runs without warm-up (`run.json` `warmup: null`).
Package `src/scaler/`. Python `kubernetes` client; **watch** Pods, no polling via `kubectl`.

**Configuration [r3] (A6).** One source for engine and strategy settings:
`config/strategies.yaml` (in git, defaults below), overridden by `--param <section>.<key>=v`
(repeatable) or `make run PARAMS="engine.max_attempts=1 na.memory=3Gi"` **[r3.1]**. Keys are
checked: an unknown key is an error. The resolved values
are snapshotted in `run.json` (`config.engine`, `strategy.params`).
```yaml
engine:
  max_attempts: 3              # total attempts per task, first one included
  warmup_margin: 256Mi         # warm-up Pod limit = sum of volume file sizes + margin
  barrier_grace_seconds: 120   # added to the largest task timeout of a round
na:
  parallelism: 2
  cpu: null                    # null = the task's resolved workflow resources [r3.1]
  memory: null
vpa:
  percentile: 0.90
  margin: 0.15
  half_life_hours: 24
  min_samples: 5
  oom_bump_factor: 1.2
  oom_bump_min: 100Mi
  max_parallelism: 8
  initial_memory: null         # null = resolved workflow resources [r3.1]
checks:
  prom_rss_tolerance: {abs: 128Mi, rel: 0.05}
```
A task's *resolved resources* = its `resources:` in `workflow.yaml`, else `defaults.resources`
(CheckM2: 1 CPU, 2560Mi; per-task timeout = `defaults.timeout_seconds`, 1800 s). This is the NA
baseline and the VPA cold start. Params `na.cpu`, `na.memory` (NA) and `vpa.initial_memory`
(VPA) override it for every task.

**Workflow hooks [r3] (A5),** optional, workload-agnostic, validated by `spec.py`:
```yaml
warmup: {volumes: [database]}   # data volumes to read fully at run start
posthoc: posthoc.py             # module with parse(log: str) -> dict, like features:
```
- **Warm-up (3b, as built):** `spec.py` validates `warmup.volumes` (non-empty, no duplicates,
  data volumes only) and `posthoc` (file exists, defines `parse`; `spec.load_posthoc`).
  Before round 1, one Pod on the agent (workload image, 1 CPU, Guaranteed, limit =
  total file size under the listed volumes + `warmup_margin`, so its own limit does not evict
  what it reads) runs `find <mount> -type f -exec cat {} + > /dev/null` for each volume. Record in
  `run.json` `warmup: {duration_s, bytes, pod_uid, status, detail}` (`duration_s` = container
  start to finish; `bytes` is measured on the host side). The Pod is `<run-id>-warmup`
  (label `capstone/task-id=warmup`, attempt 0), is not a task and has no attempt row. A warm-up that does not succeed
  aborts the run (also when it does not fit free Allocatable). The Pod is terminal before round 1 and is not counted against free Allocatable.
- **Post-hoc (3b: hook and CheckM2 parser built; `make dataset` calls it in Step 5):** for succeeded attempts, `make dataset` calls `parse(log)` on the saved log; keys
  become `posthoc_<key>` columns. CheckM2's `posthoc.py` parses the `CHECKM2_REPORT\t` lines of
  `process_one_bin.sh`.

**Data structures [r3] (A12)** (`src/scaler/engine.py`, `strategy.py`; frozen dataclasses):
- `TaskView`: `id, task, input_path, input_sha256, input_group, features: dict,
  resolved_cpu_millis, resolved_memory_bytes, attempts: list[TaskResult]` (previous attempts).
- `RoundContext`: `round, ready: list[TaskView]` (in task order), `free_cpu_millis,
  free_memory_bytes, allocatable_cpu_millis, allocatable_memory_bytes,
  history: list[TaskResult]` (every finished attempt of this run), `params: dict`.
- `Decision`: `task_id, cpu_millis, memory_bytes, reason: str`.
- `RoundPlan`: `parallelism: int, decisions: list[Decision]` (launch order).
- `TaskResult`: `run_id, task_id, attempt, round, status, decided_* and applied_* cpu/memory,
  pod_name, pod_uid`, the `AttemptOutcome` fields, timestamps, and `features`.

**Run files [r3]** in `runs/<run-id>/`, the only inputs of `make dataset`:
- `run.json` (above); `tasks.jsonl` — one line per task instance at run start:
  `task_id, path, host_path, sha256, size_bytes, features, input_group`;
- `decisions.jsonl` — one line per decision or engine action: `round, task, attempt, cpu,
  memory_bytes, reason, latency_ms` (of the `plan_round` call), `action` (`launched` / `deferred` /
  `unschedulable` / `failed_bump`);
- `attempts.jsonl` — one `TaskResult` per attempt, including no-Pod records;
- `events.jsonl` — agent `MemoryPressure` condition changes and `Evicted` events seen during the
  run (watched); `logs/<pod-name>.log`; `metrics/*.parquet`.

**Task order:** the order of `spec.expand()`: topological, fan-out files sorted
lexicographically by path (`bin_synth_1, bin_synth_10, bin_synth_100, …`). Strategies receive
`ready` in this order.

**Pods [r3]:** a generic builder (`src/scaler/pods.py`) makes every Pod from the workflow, the
task instance and the decision: name `<run-id>-<sha256(task_id)[:10]>-a<attempt>` (DNS-1123 safe;
the raw task id only in the `capstone/task-id` label), container `task`, `restartPolicy: Never`,
`imagePullPolicy: Never`, agent nodeSelector + toleration, data volumes as read-only `hostPath`,
scratch as `emptyDir`, requests == limits = the decision, `activeDeadlineSeconds` = task timeout,
then `inject_wrapper`. The log and status are saved before the Pod is deleted. Reuse
`pod_labels`, `inject_wrapper` and the `kube.*` helpers. Move `cluster/kube_units.py` to
`src/scaler/units.py` (cluster scripts import it from there).

**Round loop.**
1. `ready` = tasks whose dependencies succeeded and that are not running or finished, plus OOM
   tasks waiting for their next attempt.
2. `plan = strategy.plan_round(ctx)`; measure its latency. **[r3.1]** The plan is ordered
   decisions plus a *requested* parallelism; only the engine decides what fits. An empty plan while tasks are ready
   is an engine error (the run aborts; it never spins).
3. **Admission [r3] (A4)** against **free** Allocatable = agent Allocatable − requests of all
   non-terminal Pods on the agent (node-exporter, a running warm-up Pod, anything else). The engine
   admits decisions in plan order, up to the requested `parallelism`, while they fit:
   - a decision larger than free Allocatable on its own → first attempt: `unschedulable`, no Pod;
     a retry: task `failed` with `failure_reason = bump_exceeds_allocatable`, no Pod;
   - a decision that fits alone but not in what is left of this round → **deferred** to the next
     round in plan order (it stays ready; `enqueued_at` unchanged);
   - the engine **never lowers a decided size.** Every action is logged in `decisions.jsonl`.
4. Create the Pods.
5. Barrier: watch until every Pod of the round is terminal (deadline = largest task timeout +
   `barrier_grace_seconds`; Pod-level `activeDeadlineSeconds` does the per-task timeout).
   **[r3.1]** A Pod still running at the barrier deadline gets the engine-made `pod_reason`
   `BarrierTimeout`, which `classify` maps to `timeout` (not retried); its log is still saved and
   the Pod is deleted.
6. Observe: one `TaskResult` per attempt (status from the Dataset contract table).
7. **Retries [r3] (A3):** only `oom` is retried, as attempt `n+1`, while `n < max_attempts`; the
   strategy sizes the retry (NA: the same size; VPA: the bump). An `oom` on the last attempt →
   task `failed` (`max_attempts`). When a task ends not succeeded, all its transitive dependents
   get one `skipped_upstream_failed` record and leave the queue, so the loop always ends.
8. `strategy.observe(results)`.

Timestamps per attempt: `enqueued_at` (task became ready, or OOM observed for a retry),
`submitted_at`, `scheduled_at` (PodScheduled), `started_at` (workload container start, not the
init container), `finished_at`. Queueing delay = `started_at − enqueued_at`.

**CLI [r3]:** `make run WORKLOAD=... STRATEGY=na|vpa [INPUT='<glob>'] [PARAMS="k=v ..."]` →
`cluster/run.sh`, which sources `lib.sh` (cluster.env + versions.env), requires the cluster, and
calls `.venv/bin/python -m scaler run --workload <w> --strategy <s> [--input <glob>]
[--param k=v ...]`. The CLI fails with a clear message if the env vars it needs
(`KUBE_CONTEXT`, `WORKLOAD_DATA_DIR`, `WORKLOAD_DATA_NODE_DIR`, the agent node label, …) are
missing, instead of recording a null host-spec. `--input` is a glob relative to the `for_each`
volume's `data_path`; it replaces the glob of every fan-out task and must match ≥ 1 file. Quote it.

### Step 4 — Strategies (F11): definitions for all four, implementation for two
Interface (one file, used by every strategy):
```python
class Strategy(Protocol):
    name: str   # registry names: "na", "vpa"
    def plan_round(self, ctx: RoundContext) -> RoundPlan: ...
    def observe(self, results: list[TaskResult]) -> None: ...
```
Strategies never call Kubernetes themselves. **[r3.1] A-10:** the VPA-analog reads only
`ctx.history` (one source of truth, no private state; its `observe` is a no-op), so a strategy
object can be rebuilt at any round and tests only need a history. History is per run (no state across runs) in Phase 1.

Implement now:
- **NA (No Autoscaling):** each task's resolved resources (CheckM2: `cpu=1`, `memory=2560Mi`),
  `parallelism=2` [r2, r3]; 2 × 2560 MiB fits in the 5659.5 MiB free Allocatable. Retries at the
  same size. Control group.
- **VPA-analog v1:** memory target = P90 of a decaying weighted histogram (exponential buckets as
  in the VPA recommender: first bucket 10^7 bytes, ratio 1.05) of the anon peaks of **succeeded**
  attempts only (censored rows excluded), weight halving every `half_life_hours` of `finished_at`
  time (default 24 h, as in the proposal; in a few-hour run decay barely matters, deferred to
  Phase 2) × (1 + `margin`, default 0.15, as in the VPA recommender), rounded up to whole MiB.
  Cold start (fewer than `min_samples`, default 5, uncensored results): the resolved resources or
  `initial_memory`. On OOM, for that task's next attempt only: `new = max(prev × 1.2, prev +
  100Mi)`, rounded up to whole MiB, with `prev` = the applied limit of the OOM attempt (VPA's OOM
  bump defaults).
  Parallelism = as many tasks as fit in free Allocatable at the decided size, capped by
  `max_parallelism`, free CPU and the number of ready tasks [r3]. Expected on the copy bins:
  P90 ≈ 2074 MiB × 1.15 ≈ 2385 MiB → parallelism 2; the benefit shown is a smaller decided size.
Write definitions only (implemented in Phase 2), in `docs/methodology/strategies.md`:
- **HPA-analog:** HPA formula `desired = ceil(current × metric / target)` with
  metric = ready tasks per running slot, tolerance 0.1, bounded by free Allocatable.
- **Predictive:** model trained on `pre_*` features → anon peak (and CPU time) from previous
  rounds; cold start = NA; must not use any non-`pre_*` column. This is the strategy that sizes
  **per input**: Step 0 suggests 3 small tasks (≈1.4 GiB) fit where NA fits 2 [r3, moved from VPA].
For each strategy: inputs, formula, parameters with defaults, and where it deviates from the
real Kubernetes autoscaler.

### Step 5 — Dataset (F15) + quality checks
`make dataset RUN=<id>` writes `runs/<id>/dataset.parquet` + CSV, one row per attempt record in
`attempts.jsonl`, with the columns of the Dataset contract. `RUNS="<id> <id> ..."` (space
separated) merges runs into `runs/datasets/<OUT>.parquet`. `host_spec_id` = first 12 hex of the
sha256 of the run's canonical host-spec JSON without `generated_at`, git fields and load [r3.1]. `diag_throttled_ratio = nr_throttled / nr_periods`.

Automatic checks (each failure names the rows and the rule; `make dataset` exits non-zero) [r3]:
- Row count == records in `attempts.jsonl`; rows with a `pod_uid` == `launched` lines in
  `decisions.jsonl`; every task in `tasks.jsonl` has rows; attempts are 1..n without gaps.
- Nulls only where the Dataset contract allows them.
- `status` and `censored` are **re-derived from the raw signals** (`diag_oom_kill`,
  `diag_termination_reason`, `diag_pod_reason`, exit code) and must equal the stored values.
- `succeeded` rows have `anon_peak_source = wrapper` and exit code 0.
- `target_anon_peak_bytes ≤ diag_memory_peak_bytes`; `diag_memory_max == applied_memory_bytes`;
  `applied == decided` (the engine never lowers a size).
- Per row: `diag_swap_peak_bytes ∈ {0, null}` (the host has 8 GiB zram; swapped anon would vanish
  from the target).
- Feature columns == `pre_*` == the workload's `FEATURE_NAMES`.
- **Prometheus consistency [r3] (A8),** on the per-run Parquet export, not live Prometheus
  (storage is an emptyDir with 24 h retention): an rss and a working-set series exist for every
  `pod_uid`; for succeeded rows, max `container_memory_rss` of container `task` ≤
  `target_anon_peak_bytes` + max(128 MiB, 5 %) (one-sided: cAdvisor samples less often than the
  wrapper, so it must not see a higher peak; tolerance from `checks.prom_rss_tolerance`). Working
  set is exported as a diagnostic only (it includes page cache).
- The run has no `Evicted` event and no `MemoryPressure=True` in `events.jsonl`. **[r3.2]** The
  engine appends to `events.jsonl` only when an event happens, so the file is **absent** in a clean
  run; absence passes this check.

**Gate run [r3] (A9), before collection run 1:**
`make run WORKLOAD=checkm2 STRATEGY=na INPUT='generated_bins/default/syn_05*.fa'` (the 10 largest
generated bins of the **[r3.2]** default set, `syn_050`–`syn_059`, 2.96–3.40 Mbp, no repeated contigs; NA, 2 Pods, warm-up on; ≈ 1 h, to be confirmed by the run). The earlier gate run 20261112t212009z-5b68 used the r3.1 set (up to 6.0 Mbp) and is no longer valid, with
`cluster/agent-memstat.sh <run-id>` alongside (**[r3.2]** written; stops when `run.json` has `finished_at`; counters are cumulative since node start, so compare first and last sample), sampling the agent node container's cgroup
`memory.stat` from the host every 5 s (no sudo) into `runs/<run-id>/agent_memstat.jsonl`.
Pass: every task succeeded, no eviction, `MemoryPressure` never true, `make dataset` passes.
**Any eviction blocks collection:** stop and report options (e.g. a larger eviction margin or a
lower NA parallelism).

**First collection [r2, r3]** (each run fits in one evening/night):
1. NA over the 100 copy bins (`INPUT='synthetic_bins_for_scaling/*.fa'`) → 25 repeats per real
   bin = run-to-run variation (~3.5 h at ~200–310 s per task).
2. NA over the 60 generated bins (`INPUT='generated_bins/default/syn_*.fa'`) at `memory=2560Mi`
   (the NA default), parallelism 2, `PARAMS="engine.max_attempts=1"` so an OOM is not repeated at the same
   size. Bins that OOM are re-run once, in a second run over just those bins with
   `PARAMS="na.memory=3Gi engine.max_attempts=1"`. Estimate ~3.6 h (up to 676 s per task) [r3].
3. VPA-analog over the 100 copy bins, to show the strategy working end to end.

### Step 6 — Docs
Update README (new targets, workload format and hooks, data setup, the SELinux deviation,
measurement method) and add `docs/methodology/measurement.md` explaining: anon peak vs
`memory.peak` and page cache, the warm-at-start policy and the I/O counters, OOM detection and
censoring (Dataset contract), the SELinux deviation, and the synthetic-input limitation. These feed
the progress report.
Also, deferred here from the rev 2 review [r3]:
- A15: fill the bin provenance TODO in `workloads/checkm2/DATA.md`.
- A17: state that "predicted proteins" is post-hoc wherever it is used; use "features" only for
  model inputs; define "run" vs "attempt" (as in the Dataset contract).
- A glossary: `O#` / `F#`, "the proposal", "bin", "copy bin", HPA `current` / slot.
- Nits from the consolidated report: hard-coded tunables in `src/` (0.5 s, 16 MiB, 100m/32Mi,
  1Gi/3600 s fallback), unpinned apt packages and k3d; the image contract (`/bin/sh`,
  `date +%s%N`, fractional `sleep`; the template repeats the ENTRYPOINT); an OOM with exit 0 is
  classified `oom`; the `inputs` volume also exposes the database, and the default data dir the
  repo; `measure.sh` comment "does not fork"; Ctrl-C/abort behaviour; spell out the O1 test.

## Acceptance criteria
- `make down && make up && make build WORKLOAD=checkm2` from scratch works twice on this SELinux
  host [r3]: `make check` reports SELinux enforcing and the privileged agent node, host-spec records
  both, and no relabel, sudo or SELinux bypass of our own is used.
- `make smoke` still passes; the O1 scenario (re-run within 30 min) no longer passes falsely.
- The gate run passes (Step 5) [r3]; every task appears exactly once per attempt; the decision log
  has a reason for every decision.
- Forced OOM [r3]: `make run WORKLOAD=checkm2 STRATEGY=vpa PARAMS="vpa.initial_memory=1Gi"
  INPUT='bins/semibin2_*.fa'` → attempt 1 is `oom` (detected by the Step 1 rule), its row is
  censored with bound 1 GiB, attempt 2 is sized `max(1.2 × 1024, 1024 + 100)` → 1229 MiB, and
  the run ends within `max_attempts`. The same with `STRATEGY=na PARAMS="na.memory=1Gi
  engine.max_attempts=2"` → two `oom` rows at 1 GiB, task `failed` (`max_attempts`).
- `STRATEGY=vpa` run (collection run 3) completes; after `min_samples` uncensored results, its
  decided memory is below NA's, and parallelism equals the number of tasks that fit in free
  Allocatable at the decided size [r3].
- `make_synthetic.py` with the same seed twice → identical sha256 for every file.
- `make dataset` passes all checks on the gate run, the forced-OOM runs and the collection runs.
- The dummy workload also runs through `make run` (proves the engine is workload-agnostic; its
  DAG has dependencies).
- `make test` and `make lint` pass; new unit tests cover the spec loader (incl. hooks), admission
  (unschedulable, defer, bump above Allocatable), the status table and skip propagation,
  VPA-analog math, OOM bump, censoring, Pod naming, synthetic generator determinism and dataset
  checks using fixture data (no cluster needed).

## Out of scope — do not do these
- HPA-analog and Predictive implementations, ML training, metric/comparison reports (Phase 2).
- Pre-run Prodigal feature step (Phase 2 option).
- Statistical tests, Grafana dashboards, API service or web UI, CI, cloud VM runs (Phase 3+).
- CPU pinning/isolation (O3/F7). Running CheckM2 without `--lowmem`.
- **Phase 2 list [r3]** (keep, do not do now): grouped train/test split enforcement by
  `input_group`; the `file_size_bytes` generator artefact (80-column lines, longer headers);
  a test of whether the anon peak depends on the limit (rows are pooled across limits);
  sampling non-anon memory (shmem, kernel); VPA decay semantics and history across runs;
  HPA-analog details; the choice of XGBoost vs PyTorch for the Predictive model.

## How to work
- Small steps, verify each, commit after each working deliverable, stop and report after each Step.
- If a requirement can't be met, stop and explain options instead of silently changing the design.
- If time runs short, cut in this order (and drop the matching acceptance criteria): collection
  run 3 → VPA-analog implementation becomes definition only (drops the VPA and VPA forced-OOM
  criteria) → per-run Parquet export becomes CSV. Never cut the measurement wrapper, the input
  generator, the dataset checks or the gate run.

## Suggested schedule (from 2026-11-12 to 2026-11-24) [r3]
| Days | Work |
|---|---|
| 9–11 Nov | Steps 0–2 — done |
| 12 Nov | Spec revision 3 (this), test fix |
| 13–15 Nov | Step 3: engine, config, hooks, warm-up, Pod builder, NA; Step 1 follow-ups |
| 16 Nov | Step 4: VPA-analog, `strategies.md`; forced-OOM tests |
| 17 Nov | Step 5: dataset + checks; gate run (evening) |
| 18–20 Nov | Collection runs 1, 2 (+ OOM re-run), 3 — one per night |
| 21 Nov | Buffer: re-runs, dataset fixes |
| 22–23 Nov | Step 6 docs |
| 24 Nov | Progress report #1 |
