# Stage 6 — Comprehension Test: `docs/prompts/phase1.md` rev 3

Reviewer: `egm-comprehension` (completed). The reviewer read only the spec
(FeatureRange 1-182, DetailedRange 183-529) and its persona file. Owner
decisions (SELinux via k3d privileged nodes; VPA criterion) were not raised.

Result: the reviewer could paraphrase both ranges, so there is no 🔴 Blocker. It found 7 🟡 Major and 7 🟢 Nit. Six of the Majors are in Steps 3-4, and each is a decision the spec leaves to the implementer.

## What this proposes

Phase 1 must deliver three things by 2026-11-24:

- **Engine:** a working, workload-agnostic engine that runs tasks in rounds. It plans a round, creates Kubernetes Pods directly, waits until every Pod is finished (the barrier), then observes the results.
- **Dataset:** a trustworthy per-attempt dataset from the CheckM2 workload (`--lowmem`). The sizing target is the sampled anon memory peak. Training inputs are only the pre-run `pre_*` features. OOM rows are kept as censored rows whose bound is the applied limit.
- **Strategies:** two working strategies, NA (fixed 2560Mi, parallelism 2) and a VPA-analog (P90 of a decaying histogram × 1.15, cold start until 5 samples, OOM bump `max(1.2×, +100Mi)`), plus written definitions of an HPA-analog and a Predictive strategy.

**How Step 3 must be built:**

- `src/scaler/` uses the Python `kubernetes` client and watches Pods.
- Config comes from `config/strategies.yaml`, overridden by `--param` and snapshotted in `run.json`.
- There are two optional workflow hooks: a warm-up Pod that reads the database into page cache before round 1, and a `posthoc` parser.
- The data structures (`TaskView`, `RoundContext`, `Decision`, `RoundPlan`, `TaskResult`) are frozen dataclasses.
- Each run writes these files under `runs/<run-id>/`: `run.json`, `tasks.jsonl`, `decisions.jsonl`, `attempts.jsonl`, `events.jsonl`, logs, and metrics.
- A generic Pod builder sets requests == limits, a hashed Pod name, a hostPath data mount and the wrapper.
- The round loop is: ready set → `plan_round` → admission against free Allocatable (unschedulable / deferred / never shrink) → create Pods → barrier → classify each attempt with the status table → retry only OOMs up to `max_attempts` → skip dependents of failed tasks → `observe`.
- `make run` wraps all of this.

After Step 3, Steps 4-5 add the two strategies, a dataset step with automatic checks, a gate run on the 10 largest generated bins, and three overnight collection runs.

## How the existing system works, per this document

- **Cluster (Phase 0):** a k3d cluster with a 3g server and a tainted 6g agent (Allocatable 5691.5 MiB), Prometheus, a dummy workload and a smoke test.
- **Measurement (Step 1, done):** run IDs and run records, image identity records, and a POSIX-sh wrapper injected through an init container. The wrapper samples cgroup anon every 0.5 s, prints `CAPSTONE_PEAK` progress lines and a final `CAPSTONE_MEASURE` line. It also handles the OOM rule (the container is killed as a group, so `OOMKilled` is the signal) and a per-run Prometheus Parquet export.
- **Workload format (Step 2, done):** a workload is a directory with its own validated `workflow.yaml` schema (volumes, `for_each` fan-out, templates). Data is mounted read-only into the agent only, the image is imported into the agent only, there is a pure-Python FASTA feature extractor, and a deterministic synthetic-bin generator produced 60 bins of 0.2–6.0 Mbp.
- **Inputs:** only 4 real bins exist; the 100 copy bins are byte copies of them.

## Findings

**C-1 🟡 Major: what admission does with plan size, `parallelism` and omitted tasks** (lines 317, 347–356, 324–326)

`RoundPlan` carries both `parallelism` and a list of `decisions`, and admission takes decisions "in plan order up to `parallelism`". Several things are unstated:

- Should a strategy return a decision for every ready task, or only for the ones it wants to launch?
- What happens to decisions beyond `parallelism`: are they deferred, and are they logged as `deferred` in `decisions.jsonl`? With NA over 100 bins, that could mean about 98 `deferred` lines per round.
- What happens to ready tasks the plan leaves out?

The only rule given is that an empty plan aborts the run. Without these answers, two people would build different admission logic and produce different `decisions.jsonl` contents.

**C-2 🟡 Major: no status or record defined for a retry that is too big to admit** (lines 132–146, 166–169, 327, 352–353, 422)

When a retry is larger than free Allocatable, the task fails with `bump_exceeds_allocatable` and no Pod is created. Nothing says whether that attempt gets an `attempts.jsonl` record or which `status` it carries:

- The status table only has `unschedulable` for first attempts, and its `failed` row assumes a Pod exists.
- The allowed-nulls list only covers no-Pod rows for `unschedulable` and `skipped_upstream_failed`.

If a record is written, `make dataset` fails the null check. If no record is written, the decision log has a `failed_bump` line with no matching attempt.

**C-3 🟡 Major: no behaviour defined when the barrier deadline expires** (lines 358–359)

The barrier deadline is the largest task timeout plus `barrier_grace_seconds`, but nothing says what happens when it is hit. Options include aborting the run, deleting Pods, or marking attempts with some status, and none of these appears in the status table.

**C-4 🟡 Major: unclear how `--param` keys map to config sections** (lines 269–294, 452–455, 482–486)

- **Flat keys against a sectioned file:** the YAML has `engine`, `na`, `vpa` and `checks` sections, but params are flat `k=v` (`max_attempts=1`, `memory=3Gi`, `initial_memory=1Gi`).
- **Keys missing from the YAML:** `cpu`, `memory` and `initial_memory` do not appear in it at all, yet "unknown key is an error".
- **Strategy scoping:** nothing says whether `vpa.*` keys are rejected under `STRATEGY=na`.
- **`checks` overrides:** nothing says whether `checks` keys can be overridden or are read at dataset time.

The code that resolves and validates params is part of Step 3, so the builder has to decide this.

**C-5 🟡 Major: collection run 2's OOM re-run can't be expressed with one glob** (lines 376–377, 453–455)

"Bins that OOM are re-run once, in a second run over just those bins", but `--input` accepts a single glob that replaces the fan-out glob. An arbitrary set of OOM'd bins usually cannot be selected with one glob, and the doc gives no list or file option.

**C-6 🟡 Major: some data-structure fields are undefined** (lines 311–319)

- **`AttemptOutcome`:** `TaskResult` includes "the `AttemptOutcome` fields", but `AttemptOutcome` is never defined in the doc.
- **`TaskView.task`:** it sits next to `id`, and its meaning is not given (template name or task object?).
- **`decided_*` vs `applied_*`:** the doc never says where the applied values come from (presumably read back from the Pod spec) or why they could differ.

These are exactly the types Step 3 has to create.

**C-7 🟡 Major: tasks without an input file are not covered** (lines 116–117, 160–163, 311–312, 322–323, 492–493)

The doc says "a task is one input file", and `TaskView` and `tasks.jsonl` require `input_path`, `sha256` and `input_group`. Yet the dummy workload must run through `make run` with a dependency DAG. Nothing says what these fields hold for tasks that have no `for_each` input, and they are not in the allowed-nulls list.

**C-8 🟢 Nit: generated-bin file naming is never stated** (lines 262, 441)

The gate run claims `syn_05*.fa` selects "the 10 largest generated bins". That only holds if the files are zero-padded and numbered in ascending target-size order, and the doc never says so.

**C-9 🟢 Nit: warm-up Pod accounting looks contradictory** (lines 305, 349–350)

The warm-up section says the Pod "is terminal before round 1 and is not counted", while admission lists "a running warm-up Pod" among the Pods it subtracts. One of the two should be reworded.

**C-10 🟢 Nit: domain terms are used without definition or link** (lines 16, 34, 72, 76, 251, 308, 483)

These terms are undefined or unlinked: "bin", CheckM2, DIAMOND, Prodigal, "the proposal", `process_one_bin.sh`, and the `bins/` directory used in the forced-OOM run. The glossary is deferred to Step 6, but this doc is where a new reader starts.

**C-11 🟢 Nit: the acceptance criterion depends on an outside file** (lines 3–8, 13, 211, 479)

The labels `O#`, `F#` and `A#` point to outside files. That is harmless for traceability, but the criterion "the O1 scenario … no longer passes falsely" needs `99-observations.md` to judge. Step 6 already lists "spell out the O1 test" as a nit.

**C-12 🟢 Nit: the VPA formula sentence is hard to parse** (lines 393–397)

The `× (1 + margin)` factor comes after a long parenthetical about decay, so it is unclear what it multiplies. Writing it as a formula would help, e.g. `target = ceil_MiB(P90(hist) × (1 + margin))`.

**C-13 🟢 Nit: dataset-check details are loose** (lines 417, 427, 288–289)

- **Null handling in comparisons:** nothing says whether `diag_memory_max == applied_memory_bytes` and `target ≤ diag_memory_peak_bytes` skip rows where values are allowed to be null, such as OOM rows.
- **`<OUT>`:** the merged-dataset output name is never specified.
- **`checks` settings:** nothing says whether they come from the run snapshot or the current YAML.

**C-14 🟢 Nit: forced-OOM expectations are incomplete** (lines 482–486)

- **Row count:** the NA case says "two `oom` rows at 1 GiB", but the glob matches two semibin2 bins, so this is presumably per task (4 rows in all).
- **VPA outcome:** by the Step 0 numbers (1417–1439 MiB anon), the VPA attempt 2 at 1229 MiB also OOMs, and attempt 3 at 1475 MiB is a tight margin. The criterion doesn't say whether the task is expected to end succeeded or failed.
