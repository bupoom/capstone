# Goldfish Review Report: Stage 8, Intermediate Zoom Out

**Target:** `/home/bluzpoom/Documents/capstone/docs/prompts/phase1.md` (revision 3, lines 1-529)

**Inputs:**
- Earlier-stage reports: `zoom_out_report.md` (Z-#), `comprehension_report.md` (C-#), `critic_report.md` (K-#), and the rev 2 review in `docs/reviews/2026-11-10-phase1-spec-rev2/`.
- `docs/methodology/step0-findings.md`.
- Code on branch `phase1`.

**Owner decisions not reopened:** SELinux relies on k3d privileged nodes. The VPA criterion is that decided memory falls below NA after `min_samples`.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` (persona `agents/zoom_out.md`, standard `zoom-out-standard.md`) | completed (first attempt) |

The context-sufficiency check passes: the objective and the deadline are stated at lines 20-28.

**Severity breakdown:** 3 Blocker (M-1 to M-3), 4 Major (M-4 to M-7), 1 Nit group (M-8).

The synthesizer checked the K-1 verification against lines 144-181 of rev 3 and confirms it.

---

## Prioritized Findings (Blockers -> Major -> Nits)

### M-1: Step 3 records derived fields, not raw facts - Severity: 🔴 Blocker

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 152-159, 165-181, 318-319, 327, 424-427
- **Cross-references:**
  - Subsumes Z-4, K-2, K-3, K-10 (the naming part), C-6 and K-21.
  - Related to K-1 and Z-13.

**Discrepancy.** `TaskResult` is defined as ids plus "the `AttemptOutcome` fields" plus timestamps (318-319). `AttemptOutcome` (`src/scaler/measurement.py:125-142`) has none of these:
- `memory_max`, which the check at 427 needs;
- `wall_ns`, `user_usec` and `system_usec`;
- the I/O counters (214-215);
- the Pod-level `status.reason`. `kube.container_termination` does not read it (`src/scaler/kube.py:98-117`).

Because Step 3 would write already-flattened fields, every column name, unit and null rule (K-1, K-2, K-3) has to be settled before Step 3 is built. A row written under a wrong rule cannot be re-derived later. That defeats the A11 rule at 424-425, which says to re-derive from raw signals.

**Recommendation.** Copy the existing pattern in `cluster/smoke.py:158-166`, which already writes these into `attempts.jsonl`:
- the raw wrapper dict;
- `wrapper_progress_anon_max`;
- the termination facts;
- the outcome.

Define each `attempts.jsonl` record as:
- identity, round, decided and applied cpu/memory, and timestamps;
- `wrapper`: the raw `CAPSTONE_MEASURE` dict, or null;
- `wrapper_progress_anon_max`;
- `container`: `reason`, `exit_code`, `started_at`, `finished_at`;
- `pod`: `phase`, `reason`, `message`;
- the classified `status`.

State that `make dataset` derives every column from these records:
- `pre_*` comes from `tasks.jsonl` only, so drop `features` from `TaskResult`;
- the Prometheus maxima are computed at dataset time from `metrics/*.parquet`.

With this change, K-1, K-2 and K-4 must be settled before Step 5 (17 Nov), not before Step 3.

### M-2: The parameter namespace contradicts itself - Severity: 🔴 Blocker

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 269-294, 371-374, 453-455, 482-486
- **Cross-references:** subsumes Z-1, C-4, C-13 (the `checks` source), K-8 (the "warm-up on" part) and K-27.

**Discrepancy.**
- Line 271 says "an unknown key is an error".
- The YAML at 273-290 has no `cpu`, `memory` or `initial_memory` key, and it nests `max_attempts` under `engine`.
- Both forced-OOM commands (482-486) and run 2 (453-455) pass these as flat keys.

A literal implementation therefore fails two acceptance criteria.

**Recommendation** (about 4 lines):
- Add `na: {parallelism: 2, cpu: null, memory: null}` and `vpa.initial_memory: null`. Null means "use the resolved resources".
- Lookup rule: a bare `--param` key is looked up in `engine`, then in the selected strategy's section. A key found in neither is an error. That includes a key that belongs only to the other strategy.
- `checks.*` cannot be overridden by `--param`. `make dataset` reads it from the run's `run.json` snapshot.
- Flatten the tolerance to `prom_rss_tolerance_abs` and `prom_rss_tolerance_rel`, with the relative tolerance multiplied by `target_anon_peak_bytes` (K-24).

### M-3: Admission has no algorithm, and the fit decision has two owners - Severity: 🔴 Blocker

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 137, 146, 313-317, 331-333, 349-356, 402-403, 488-489
- **Cross-references:**
  - Subsumes Z-3, C-1, K-6, K-7, C-2, Z-9 and C-9.
  - Related to Z-22 and K-17.

**Discrepancy.** The spec leaves these questions open:
- whether `plan_round` returns all ready tasks or only the ones to launch;
- whether `parallelism` is a cap or a target;
- whether a deferral leads to backfill or to head-of-line blocking;
- whether the fit test compares CPU, memory or both;
- what record a rejected bump produces. Line 327 says `attempts.jsonl` includes no-Pod records, but those records need a status, and the table row at 137 covers only first attempts.

Each choice changes `decisions.jsonl`, the queueing delay (369) and which tasks share the node. These are collected data, so this is a Blocker.

**Simplification.** Because of the barrier, every Pod of the previous round is terminal when the next round is planned. Free Allocatable at round start is therefore effectively constant: agent Allocatable minus node-exporter, about 5659.5 MiB. Two consequences:
- the "running warm-up Pod" at line 350 cannot occur;
- Z-22 applies only to foreign Pods on the tainted node.

**Recommendation** (about 6 lines):
- The strategy returns one decision per ready task, in launch-priority order, plus `parallelism` as an upper cap.
- The engine walks the list in order:
  - A decision larger than free Allocatable at round start, in CPU or in memory, produces an `unschedulable` attempt record with no Pod. This applies to any attempt. If the attempt number is greater than 1, the task becomes `failed` with reason `bump_exceeds_allocatable`. Reword row 137 to "the attempt's decision exceeds free Allocatable".
  - Otherwise, if the decision fits the remaining round budget in both CPU and memory and the launch count is below the cap, launch it.
  - Otherwise, stop. This decision and every later one are `deferred` (head-of-line, no backfill).
- Pass `ready` ordered by (`enqueued_at`, task order), so deferred tasks and retries come first in the next round. No new `TaskView` fields are needed.
- VPA returns `parallelism = max_parallelism`, and the engine does the fit test.
  - Delete the duplicate fit rule at 402-403.
  - Reword 488-489 to "launched = what admission fits, capped by `max_parallelism`".
- Write one `decisions.jsonl` line per decision, with an `action` field.
- Use a single name for the bump event. The spec currently uses both `failed_bump` and `bump_exceeds_allocatable` (K-4).
- Delete "a running warm-up Pod" at 350.

### M-4: Exceptional paths have no owner (barrier expiry, abort, missing image) - Severity: 🟡 Major

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 305, 338-340, 358-359, 473
- **Cross-references:**
  - Subsumes Z-2, C-3 and Z-19.
  - Related to Z-20, K-17 and Z-18.

**Discrepancy.** The spec does not say what happens when:
- the barrier deadline expires;
- the run is aborted;
- the image is missing.

**Why Major, not Blocker.**
- For any Pod the kubelet has accepted, `activeDeadlineSeconds` counts from `status.startTime`. This includes a Pod waiting on `ErrImageNeverPull`, so such a Pod ends as `DeadlineExceeded` and the barrier does end.
- Only a Pod that was never scheduled can hang the barrier, and admission (M-3) makes that unlikely.
- `kube.wait_for_terminal` already returns the non-terminal set (`src/scaler/kube.py:47-89`).

So this needs one rule, not a design.

**Recommendation** (about 3 lines; copy `cluster/smoke.py:271-321`):
- Any engine error aborts the run. Engine errors are:
  - the barrier deadline;
  - an empty plan;
  - Ctrl-C;
  - a container waiting with `ErrImageNeverPull` or `CreateContainerConfigError`.
- On abort, the engine:
  - saves the status and log of each non-terminal Pod;
  - deletes all Pods with the run label;
  - finishes `run.json` with status `aborted` (`runrecord.Run.finish`).
- `make dataset` refuses runs whose status is not `completed`.
- The warm-up Pod uses `imagePullPolicy: Never` and the run labels, so a missing image aborts a CheckM2 run before round 1.

### M-5: The workload contract is scattered, and `input_group` is speculative - Severity: 🟡 Major

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 110-113, 149, 160-163, 178-180, 228, 296-308, 431
- **Cross-references:** subsumes K-5, Z-10, C-7, Z-7, K-18, K-10 (the input fields) and Z-13 (the input nulls).

**Discrepancy.**
- `FEATURE_NAMES` is required (112, 431), but `spec.load_features` loads only `features` (`src/scaler/spec.py:407-420`).
- `features()` can return `gc_content=None` (`workloads/checkm2/features.py:64`), but line 180 says `pre_*` is never null.
- Tasks without `for_each` have no input: `TaskInstance.item` is None for them (`spec.py:376-379`). The spec does not say what the `input_*` columns hold for such tasks.

**`input_group` is not needed in Phase 1.** All generated bins derive from the same 4 roots, and the merges of all 4 roots share contigs with the subsamples (`workloads/checkm2/DATA.md:97-125`). Grouping by source overlap therefore collapses to a single group.

The column also brings a hook, a `manifest.csv` convention and extra null rules. Phase 2 has to design the split anyway. `input_sha256` plus the generator manifest (which has a `sha256` column) lets Phase 2 compute any grouping later.

**Recommendation.** Add a "Workload contract" bullet list under "Workflow hooks":
- When `features:` is set, `FEATURE_NAMES` is required and must equal the keys that `features(path)` returns.
- A `None` feature value aborts the run at start.
- Tasks without `for_each` have null `input_*` columns.

Also:
- Drop the `input_group` hook and column, and the `diag_manifest_*` columns, from Phase 1. This deletes lines 160-163 and part of 178-179.
- Move "group definition" to the Phase 2 list at line 504.

### M-6: Step 3 scope is too large for its 3-day slot - Severity: 🟡 Major

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 213-221, 266-377, 513-516, 523
- **Cross-references:**
  - Subsumes Z-8.
  - Related to Z-23, Z-25, K-16 and Z-26.

**Recommendation.** Make Step 3 smaller:
- Drop `input_group` (M-5).
- Replace the concurrent event watch with a read of node conditions and `Evicted` events after each barrier (Z-23). A round lasts at most 32 min, which is inside the 1 h event TTL.
- Move the `posthoc:` parser to Step 5. Logs are saved, so `make dataset` can parse them later. Step 3 only needs `spec.py` to accept the key.

Do not add these now:
- per-round Prometheus exports (K-16);
- a wrapper config block (Z-25).

Extend the cut order at 513-516 so these items are cut before "VPA becomes definition only":
1. the `RUNS=` merge;
2. the governor and loadavg capture;
3. collection run 3, shortened to about 20 bins (Z-26).

### M-7: The allowed-null list and the `task_status` derivation (Step 5 prerequisite) - Severity: 🟡 Major

- **Reviewer lens:** `egm-zoom-out`
- **Affected scope:** lines 144-146, 157, 165-181, 418, 425, 433
- **Cross-references:** subsumes K-1, K-4, Z-13, C-13 (null-skipping in comparisons), K-20 and K-21.

**Discrepancy.** See the K-1 verification below. The list of allowed nulls fails rows that the spec intends to be valid.

**Recommendation.** Replace lines 165-181 with one column table that has the headings `column | source field in attempts.jsonl | non-null when`. Key the "non-null when" conditions on:
- the status;
- whether a Pod exists;
- whether the container started;
- whether the wrapper printed a final line.

Add the K-4 mapping:
- `task_status` and `failure_reason` are derived from the task's last record and repeated on every row of that task;
- `failure_reason` is null unless `task_status = failed`.

After M-1, this is Step 5 work, but it must be written before 17 Nov.

### M-8: Small text conflicts to fix in the same edit - Severity: 🟢 Nit

- **Reviewer lens:** `egm-zoom-out`
- **Line 94 vs 291:** the NA baseline is the *resolved* resources (K-11).
- **Line 81:** "detected (Step 3)" overstates what is detected. Eviction and MemoryPressure are detected, but an agent-level OOM is not told apart from a task OOM (Z-6).
- **Line 89:** say "workloads that declare `warmup:`" (K-8).
- **Lines 4-5:** A16 was applied inline, not deferred to Step 6 (K-12).
- **Line 404:** the P90 estimate ignores the bucket's upper edge, and "uncensored" should read "succeeded" (Z-11).
- **Lines 482-486:** write out the expected forced-OOM sequence (Z-24, C-14). With semibin2 anon at 1417-1439 MiB:
  - VPA attempt 2 at 1229 MiB also OOMs;
  - VPA attempt 3 runs at 1475 MiB;
  - the NA case produces 4 rows.
- **Line 417:** `OUT` collides with the variable at `Makefile:12` (Z-12).
- **Line 342:** `cluster/node_report.py:11` imports `kube_units` under the host `python3` (`cluster/node-report.sh:7`). Keep a re-export shim or set `PYTHONPATH=src`. `src/scaler/__init__.py` is empty, so a stdlib-only `units.py` is safe to import (Z-15).

---

## K-1 verification (requested)

**Claim:** as written, every succeeded row fails `make dataset` because `failure_reason` is null.

**Spec text:**
- Lines 144-146: "Each task also gets a final `task_status` (...) and, when failed, `failure_reason` (...)".
- Lines 156-157: `task_status` and `failure_reason` are listed as no-prefix columns.
- Line 165: "**Allowed nulls** (any other null fails `make dataset`)".
- Lines 166-181 list the allowed nulls. They never name:
  - `failure_reason`;
  - `task_status`;
  - the decided resources;
  - `round`;
  - `enqueued_at`;
  - `cpu_source`;
  - `diag_pod_reason`.

**Verdict:** the claim holds, and it is broader than stated. The synthesizer re-read lines 144-181 and confirms this.

`failure_reason` is null on every row of every task whose `task_status` is not `failed`. That covers:
- succeeded tasks, including their earlier OOM attempts;
- `unschedulable` tasks;
- `skipped_upstream_failed` tasks.

None of these nulls is allowed. The intent ("when failed") is clear, so this is a text defect, not a missing decision. Major remains the right severity because the checker is specified to enforce the list literally.

**Sub-claims:**

| Sub-claim | Verdict | Reason |
| --- | --- | --- |
| `diag_pod_reason` is null on normal and OOM Pods | holds | 170-173 allows nulls only when the wrapper line is missing |
| Decided resources, `round` and `enqueued_at` are null on skipped rows | holds | 168 lists only Pod, applied, timestamp-after-submit and `diag_*` columns |
| Never-started Pods (Pending timeout, image error) produce nulls that are not allowed | holds | 176-177 covers only "evicted before start", and only the reason and exit code |
| `cpu_source` can be null | holds | not on the list |
| `diag_throttled_ratio` is null when `nr_periods = 0` | weak | a missing wrapper line is already covered under "cgroup CPU stats" (172) |
| `posthoc_*` is null for a workload with no hook | disputed | the columns are absent, not null. Adding "absent" wording, as at line 180, is a Nit |

---

## Severity changes / disputed

| ID | Change | Evidence |
| --- | --- | --- |
| Z-1 / C-4 | Stays 🔴. The snapshot-key "collision" part is disputed | 271 vs 482-486. `src/scaler/runrecord.py:154-170`: `run.json["config"]` is a dict keyed by env-file name, so `config.engine` is a sibling key |
| Z-2 / C-3 | 🔴 → 🟡, partly disputed | `activeDeadlineSeconds` ends any Pod the kubelet has accepted, and that maps to `timeout`. Only never-scheduled Pods hang. `kube.py:47-89` returns the missing set. Fixed by one rule (M-4) |
| Z-3 / C-1 / K-6 | 🟡 → 🔴 (as M-3) | Affects `decisions.jsonl`, the queueing delay and which tasks share the node. Flagged independently by three stages |
| Z-4 | 🟡 → 🔴 (as M-1) | `measurement.py:125-142` lacks `memory_max`, `wall_ns`, the I/O counters and the Pod reason. Pattern to copy: `smoke.py:158-166` |
| Z-5 | 🟡 → 🟢 | Consistent by design: the `evicted` status names the rows, and 446 makes any eviction block collection. Add one sentence saying this is intended |
| Z-6 | 🟡 → 🟢 | The rev 2 review judged this low likelihood (`consolidated_review_report.md:88`). Fix the wording at 81 |
| Z-7 | Stays 🟡, resolve by cutting (M-5) | All generated bins share 4 roots (`DATA.md:97-125`) |
| Z-25 | 🟢, recommendation disputed | Adds Step 3 scope with no Phase 1 need. Keep it as Step 6 documentation |
| C-5 / Z-16 | 🟡 → 🟢 | Anon saturates at 2209 MiB for the largest bin (6.0 Mbp, lines 48-50), below 2560Mi, so the re-run set is probably empty. A repeatable `--input` is enough |
| C-6 | 🟡 → 🟢 | `AttemptOutcome` exists in code (`measurement.py:125`), and `TaskView.task` is `spec.TaskInstance.task` (`spec.py:111`). M-1 replaces the definition anyway |
| C-7 | 🟡 → 🟢 (folded into M-5) | One line fixes it. Dummy runs are not in the `make dataset` acceptance list (491) |
| K-1 | Stays 🟡, verified | 144-146, 157, 165-181. Becomes a Step 5 prerequisite once M-1 is applied |
| K-3 | 🟡 → 🟢 | The intent is clear (`diag_cpu_seconds` is named at 174). Fold into the M-7 column table |
| K-7 | 🟡 → 🟢 (folded into M-3) | One clause |
| K-8 | 🟡 → 🟢 | The optional hook (296), and dummy having no hook, make the intent clear |
| K-9 | 🟡 → 🟢, list partly disputed | `cluster/lib.sh:40-46` already runs `require_var` on all inputs and exports several variables (see the note below the table) |
| K-10 | 🟡 → 🟢 (the input part moved into M-5) | Field-name drift. Adopt the code names (`spec.py:109-115`) |
| K-16 | 🟢, recommendation disputed | A single export at the end of the run is the smoke pattern. If Prometheus restarts, the run fails its checks and is re-run |
| Z-22 | Stays 🟢, low likelihood | Because of the barrier, only node-exporter and foreign Pods are non-terminal at planning time |
| Z-9 / C-9 | Stays 🟢 | The conflict between 305 and 350 is confirmed. The case cannot occur |

**Note on K-9.** `cluster/lib.sh:56-58` already exports `KUBE_CONTEXT`, `AGENT_NODE` and `PROM_SERVICE`. The variables the engine actually needs are:
- `KUBE_CONTEXT`
- `AGENT_NODE`
- `EXPERIMENT_NODE_LABEL`
- `EXPERIMENTS_NAMESPACE`
- `MONITORING_NAMESPACE`
- `PROM_SERVICE`
- `PROM_SCRAPE_INTERVAL`
- `WORKLOAD_DATA_DIR`
- `WORKLOAD_DATA_NODE_DIR`

`HELM_RELEASE` is not needed directly. Pattern to copy: `cluster/smoke.py:251-258`.

---

## Minimal change set for Step 3

These six edits, about 25 lines in total, remove the implementer design decisions from Step 3:

1. **Params (M-2).**
   - Add `na.cpu`, `na.memory` and `vpa.initial_memory`, each defaulting to null.
   - Lookup rule: a bare key is looked up in `engine`, then in the selected strategy's section.
   - `checks.*` cannot be overridden and is read from the snapshot.
   - Flatten the tolerance.
2. **Raw attempt records (M-1).**
   - Define the `attempts.jsonl` record as in M-1, and have `make dataset` derive every column from it.
   - Take features from `tasks.jsonl` only.
   - Compute the Prometheus maxima at dataset time.
3. **Admission (M-3).**
   - The strategy returns all ready tasks in order, plus a `parallelism` cap.
   - The engine admits head-of-line, testing both CPU and memory.
   - An oversize decision is `unschedulable` for any attempt. A retry that does not fit also gets `bump_exceeds_allocatable`.
   - `ready` is ordered by (`enqueued_at`, task order).
   - Delete VPA's own fit rule, and fix line 350.
4. **Abort rule (M-4).**
   - The triggers are the barrier deadline, an image or config waiting reason, an empty plan, and Ctrl-C.
   - On abort: save state, delete the run's Pods, and set the `run.json` status to `aborted`.
   - `make dataset` requires status `completed`.
   - The warm-up Pod uses `imagePullPolicy: Never` and the run labels.
5. **Workload contract (M-5).**
   - `FEATURE_NAMES` is required and must equal the keys of `features()`.
   - A `None` feature value aborts the run.
   - `input_*` is null for tasks without `for_each`.
   - Drop `input_group` and `diag_manifest_*`.
6. **Scope (M-6).**
   - Read node conditions and events after each barrier, with no second watch.
   - Move posthoc parsing to Step 5. In Step 3, `spec.py` only validates the key.

**Must be written before Step 5 (17 Nov):** the column/null table and the `task_status` mapping (M-7).

---

## A1-A14 status

| Item | Status | Evidence |
| --- | --- | --- |
| A1 | Resolved | 402-404, 410 and 487-489. Nit: the estimate at 404 ignores the bucket edge. `step0-findings.md:100-101` is stale (K-13) |
| A2 | Partial | The contract exists (115-181), but the allowed-null list is wrong (K-1, verified) and the columns are not named (K-2) |
| A3 | Resolved, gaps carried into M-3 and M-4 | 132-146, 275, 361-364, 482-486. Open: the bump record (C-2) and non-terminal Pods (Z-2) |
| A4 | Partial | 349-356 covers free Allocatable, unschedulable, defer and never-lower. Missing: order, backfill, fit dimensions and who owns the fit (M-3) |
| A5 | Resolved in the spec | 296-308. `spec.py:198-199` still rejects the new keys, which is expected Step 3 work |
| A6 | Partial | 269-294 contradicts 482-486 (M-2) |
| A7 | Resolved, simplification recommended | 148-159, 431. Cut `input_group` (M-5) |
| A8 | Resolved | 216, 432-437. `EXPORT_METRICS` has no rss yet (`prometheus.py:22-29`); this is a listed follow-up |
| A9 | Resolved | 440-447. `syn_050`-`syn_059` are the 10 largest bins |
| A10 | Resolved | 88-93, 213-215 |
| A11 | Resolved in text, depends on M-1 | 424-430 needs the raw Pod reason and `memory_max`, and `AttemptOutcome` has neither |
| A12 | Partial | 310-377. Open: M-1, M-2, M-3, M-4 |
| A13 | Resolved | 197-204 match `src/scaler/measure.sh:96`. 238-264 match `spec.py` and `DATA.md` |
| A14 | Resolved | 125-127 agree with `step0-findings.md:130-131` |
