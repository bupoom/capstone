# Goldfish Review Report: Stage 7 (Critic Review)

**Target:** `docs/prompts/phase1.md`, revision 3 (FeatureRange lines 1-182; later lines read for context)
**Date:** 2026-11-12. One round, read-only.
**Line numbers** refer to rev 3 of `docs/prompts/phase1.md` unless another file is named.
**Earlier stages:** findings from `zoom_out_report.md` (Z-#) and `comprehension_report.md` (C-#) are not repeated here. They are cited only where a finding below overlaps them or adds new evidence.
**Owner decisions not reopened:** SELinux relies on k3d privileged nodes; the VPA criterion is decided memory below NA after `min_samples`.

## Reviewer Status

| Reviewer | Persona / standard | Status |
| --- | --- | --- |
| `egm-design` | `agents/design_critic.md` / `feature-spec-standard.md` | completed |
| `egm-structural` | `agents/structural.md` / `feature-spec-standard.md` | completed |
| `egm-style` | `agents/style.md` / none | completed |

No retries were needed.

**Severity breakdown after deduplication:**

| Severity | Count | IDs |
| --- | --- | --- |
| 🔴 Blocker | 0 | |
| 🟡 Major | 10 | K-1 to K-10 |
| 🟢 Nit | 17 | K-11 to K-27 |

No reviewer raised a new Blocker. The Blockers still open in this review come from earlier stages: Z-1/C-4 (`--param` key resolution) and Z-2/C-3 (the barrier deadline, and Pods that never become terminal). See the Step 3 readiness section below.

---

## Owner focus 1: are A1-A14 resolved?

The three reviewers' verdicts are merged below. Where they differed, the more cautious verdict is used.

| Item | Verdict | Where the fix is (rev 3) | Remaining gap |
| --- | --- | --- | --- |
| A1 | Resolved | 402-404, 410, 487-489 | `step0-findings.md:100-101` still credits the gain to the VPA-analog (K-13) |
| A2 | Resolved, with gaps | 115-181 | Null rules incomplete (K-1); column names not listed (K-2); unit rule (K-3) |
| A3 | Resolved, with gaps | 132-146, 361-364 | Mapping from attempt status to `task_status`/`failure_reason` (K-4); C-2; Z-2 |
| A4 | Resolved, with gaps | 349-356 | Deferral, backfill and ordering (K-6); fit test for CPU vs memory (K-7); Z-3/C-1 |
| A5 | Resolved in the spec | 296-308 | Hook contract split across sections (K-5). `spec.py:198-199` still rejects the keys; this is expected Step 3 work (Z-18) |
| A6 | Partial | 269-294 | Z-1/C-4 still open; line 94 misnames the baseline (K-11) |
| A7 | Resolved | 110-113, 148-163, 431 | Column names (K-2); `input_group` (Z-7, new evidence in K-18) |
| A8 | Resolved | 432-437 | Base of "5 %" undefined (K-24); Z-13 |
| A9 | Resolved | 440-447 | Z-17 |
| A10 | Resolved | 88-93, 213-215 | "Every run" conflicts with an optional hook (K-8); tense at 92 (K-15) |
| A11 | Resolved | 424-430 | Raw fields for the re-derivation are not stored (Z-4) |
| A12 | Partial | 310-377 | K-6, K-7, K-9, K-10, plus Z-1, Z-2, Z-3, Z-4, C-6, C-7, Z-14, Z-19 |
| A13 | Resolved | 188-264 | Design and style both checked the JSON keys at 202-204 against `src/scaler/measure.sh:96`: exact match |
| A14 | Resolved | 125-127 | Agrees with `step0-findings.md:130-133` |

Structural also found that only 9 of the 14 items carry an "(A#)" tag in the text (K-12).

## Owner focus 2: do the new sections contradict each other or the code?

**Between sections:**
- Null rules vs the status table vs the Step 5 checks: K-1, K-4.
- Admission vs ready order vs `TaskView`: K-6.
- Line 94 vs line 291 (baseline): K-11.
- Warm-up "every run" (89) vs the optional hook (296) vs "warm-up on" (442): K-8.
- Hook definitions split across 162, 228 and 296-308: K-5.
- Earlier-stage items: Z-1, Z-5, Z-6, Z-9.

**With the code:** no reviewer found a contradiction. Every difference is code that Step 3 is meant to write:
- `classify_attempt` has 3 statuses (`src/scaler/measurement.py:191-205`);
- `spec.py` rejects the `warmup`/`posthoc` keys;
- `EXPORT_METRICS` has no rss (`src/scaler/prometheus.py:22-29`);
- `kube.container_termination` does not read the Pod reason (`src/scaler/kube.py:98-117`).

Two naming drifts are worth fixing now:
- `diag_cpu_seconds` vs `AttemptOutcome.cpu_usage_seconds` (`src/scaler/measurement.py:137`; checked);
- `spec.load_features` loads `features` only, not `FEATURE_NAMES` (`src/scaler/spec.py:407`; checked).

## Owner focus 3: can Step 3 be built without design decisions?

**Not yet.**
- **Still open from earlier stages:** the Blockers Z-1/C-4 and Z-2/C-3.
- **This stage adds the following, to be settled before Step 3 writes its first run files** (rows written under undefined names or null rules would have to be rewritten):
  - K-1: per-column null rules;
  - K-2 and K-3: column names and units;
  - K-4: how `task_status` and `failure_reason` are derived;
  - K-5: the hook contract;
  - K-6 and K-7: admission;
  - K-9: the CLI env list;
  - K-10: task naming.

Together these are roughly 20-30 lines of spec text.

**Already sound** (design): loop termination holds as written. The first decision of any plan either fits on its own or is rejected as too large, so a round can never defer every decision.

---

## Prioritized Findings

### 🟡 Major

#### K-1. The allowed-null list would make ordinary runs fail `make dataset`
* **Reviewers:** `egm-design` (D-1), `egm-structural` (S-2), `egm-style` (M1). All three raised it independently. Overlaps Z-13 and C-7, with new evidence.
* **Affected scope:** 144-146, 153, 156-159, 165-181. Context: 418, 422-425.
* **Discrepancy:** line 165 says "any other null fails `make dataset`". The list does not allow these nulls, all of which are normal:
  - `failure_reason` on every succeeded task (146: set only "when failed").
  - `diag_pod_reason` (425). Pod `status.reason` is set only for Evicted, DeadlineExceeded and kubelet rejections, so it is null on normal and OOM Pods.
  - The decided cpu/memory, `round` and `enqueued_at` on `skipped_upstream_failed` rows. Line 168 allows only "applied" to be null.
  - `scheduled_at`, `started_at`, `finished_at`, `diag_termination_reason` and `diag_exit_code` for Pods that exist but never started their container (a `timeout` while Pending, an image or init `failed`). Line 176 covers only "evicted before start", and only for reason and exit code.
  - `cpu_source` when `diag_cpu_seconds` is null.
  - `diag_throttled_ratio` (418) when `nr_periods` is 0 or null.
  - `posthoc_*` for a workload that has no `posthoc:` hook. Line 180 gives `pre_*` an "absent" rule; `posthoc_*` has none.

  The phrase "every Pod, applied, timestamp-after-submit … column" (168-169) names no columns.
* **Recommendation:**
  - Replace the prose list with a per-column table (`column | non-null when`), keyed on `status`, "Pod exists", "container started" and "wrapper final line". This can be the same table as K-2.
  - Add a fixture test that builds one row for every status, including a Pod that never started.

#### K-2. The Dataset contract does not list its columns
* **Reviewers:** `egm-structural` (S-1), `egm-style` (M2). Distinct from Z-4 (raw fields missing from `TaskResult`).
* **Affected scope:** 148-159. Names first appear at 128, 174, 176, 418 and 424-429.
* **Discrepancy:**
  - Lines 152-154 and 158 describe most columns in prose ("exit code, termination and Pod reasons, CPU time, throttling…", "decided and applied cpu/memory", "timestamps").
  - Exact names appear only in passing, mostly in Step 5: `diag_memory_peak_bytes`, `diag_memory_max`, `diag_swap_peak_bytes`, `diag_oom_kill`, `diag_pod_reason`, `diag_throttled_ratio`.
  - These columns are never named: the decided columns, the I/O-counter columns, the Prometheus-maxima columns, and the timestamp columns as dataset columns.
  - `diag_memory_max` has no unit suffix, although the wrapper can emit the string `"max"` (`src/scaler/measure.sh:39-47`).
  - `diag_cpu_seconds` (174) differs from `AttemptOutcome.cpu_usage_seconds` (`src/scaler/measurement.py:137`).
  - Step 3 writes `attempts.jsonl` and Step 5 flattens it. Both need the same names, so as written the implementer has to invent them.
* **Recommendation:**
  - Add a table with columns `name | role | type/unit | source (wrapper key / Pod field / decision / Prometheus) | null rule`.
  - Make the prefix bullets, the null list (K-1) and Step 5 point to that table.
  - Rename `diag_memory_max` to `diag_memory_max_bytes`, with null meaning "max".

#### K-3. The unit rule at line 117 is ambiguous, and the code already departs from it
* **Reviewers:** `egm-style` (M3), `egm-structural` (S-1).
* **Affected scope:** 117-118, with 174 and 324-325.
* **Discrepancy:**
  - "CPU in millicores everywhere" also covers CPU time, which is in seconds (`diag_cpu_seconds`).
  - Quantity strings appear outside config and manifests: `inject_wrapper(init_resources={"cpu": "100m", "memory": "32Mi"})` (`src/scaler/measurement.py:60`), `TaskInstance.resources` (`src/scaler/spec.py:114,158`), and the CLI `--param memory=3Gi`.
  - The `cpu` field of `decisions.jsonl` (324) has no unit.
* **Recommendation:**
  - Reword line 117: "CPU allocations in integer millicores (`*_cpu_millis`), memory in integer bytes (`*_bytes`), CPU time and durations in seconds (`*_seconds`). Quantity strings appear only in YAML, `--param` values and Pod manifests; `units.py` converts them on load."
  - Rename `cpu` to `cpu_millis` in `decisions.jsonl`.

#### K-4. The spec does not say how `task_status` and `failure_reason` are derived
* **Reviewers:** `egm-style` (M5), `egm-structural` (S-2). Overlaps C-2 (the bump-failure record), with new detail.
* **Affected scope:** 144-146, 318-319, 326, 352-353, 363.
* **Discrepancy:**
  - There is no mapping from attempt `status` to `failure_reason` (presumably `failed` → `error`).
  - `TaskResult` (318-319) holds neither column, and the spec does not say who computes them.
  - It does not say whether they repeat on every attempt row.
  - The same event has two names: action `failed_bump` (326) and `failure_reason = bump_exceeds_allocatable` (146, 353).
* **Recommendation:**
  - Add a rule: `make dataset` derives both columns per task from its last record, with these mappings:
    - `succeeded` → `succeeded` / null;
    - `oom` with `attempt == max_attempts` → `failed` / `max_attempts`;
    - `evicted` → `failed` / `evicted`;
    - `timeout` → `failed` / `timeout`;
    - `failed` → `failed` / `error`;
    - bump rejected → `failed` / `bump_exceeds_allocatable`;
    - `unschedulable` and `skipped_upstream_failed` → the same value / null.
  - State that both columns repeat on every row of the task.
  - Use one identifier for the bump event.

#### K-5. The workload hook contract is split across three places, and `FEATURE_NAMES` is not validated
* **Reviewers:** `egm-structural` (S-3, Major), `egm-design` (D-5, Nit), `egm-style` (N10, Nit). It is rated Major here because the loader and the Step 5 check at 431 depend on it.
* **Affected scope:** 110-113, 149, 160-163, 180, 228, 296-308, 431.
* **Discrepancy:**
  - `warmup:` and `posthoc:` are declared in `workflow.yaml` (296-308).
  - `input_group(path)` is found by function name in `features.py`, and is defined only inside a bullet of the prefix list (162). That bullet describes a column which is already listed without a prefix at 158.
  - `FEATURE_NAMES` is required at 112, 149 and 431. The Step 2 layout (228) does not mention it, and `spec.load_features` loads only `features` (`src/scaler/spec.py:407-420`).
  - The spec leaves open:
    - whether `FEATURE_NAMES` is mandatory;
    - what happens when the keys of `features()` differ from it;
    - what the check at 431 compares for dummy;
    - how a `None` value from `features()` (`workloads/checkm2/features.py:64`, see Z-10) fits with "never null" (180).
* **Recommendation:**
  - Put one "Workload contract" block under Step 3 (or extend "Workflow hooks") that lists:
    - `features(path)`;
    - `FEATURE_NAMES`: required when `features:` is set; the keys of `features()` must equal it; no nulls, or raise;
    - `input_group(path) -> str`: optional, default sha256;
    - `warmup:`;
    - `posthoc:`.
  - Have `spec.py` validate it on load, and leave a pointer in the Dataset contract.

#### K-6. Admission does not say what happens after a deferral: backfill, and next-round priority
* **Reviewer:** `egm-design` (D-2). Related to Z-3/C-1 but a separate gap.
* **Affected scope:** 311-317, 331-333, 349-356, 367-369.
* **Discrepancy:**
  - Line 354 defers a decision that "fits alone but not in what is left". It does not say whether later, smaller decisions in the same plan are still tried (backfill) or whether admission stops (head-of-line).
  - With VPA, a bumped retry next to smaller tasks is exactly this case:
    - **Backfill:** the large retry can be deferred every round, so the queueing delay (369) reflects an engine rule rather than the strategy.
    - **Head-of-line:** capacity is left idle.
  - Line 355 promises the next round "in plan order". But `ready` is given in fixed task order (331-333), and `TaskView` (311-312) has no `enqueued_at` or deferral count, so a strategy cannot see that a task was deferred.
* **Recommendation:**
  - State one rule. The design reviewer suggests stopping at the first decision that does not fit, with no backfill; this keeps `decisions.jsonl` deterministic.
  - Order `ready` by (`enqueued_at`, task order), or add `enqueued_at` and `deferrals` to `TaskView`.
  - Add a unit test for the mixed-size case.

#### K-7. The admission fit test does not say whether it compares CPU, memory or both
* **Reviewer:** `egm-style` (M6).
* **Affected scope:** 349-355, with 313-314 and 403.
* **Discrepancy:**
  - "Larger than free Allocatable" and "what is left of this round" do not say which resources are compared.
  - `RoundContext` carries both `free_cpu_millis` and `free_memory_bytes`, and VPA parallelism is capped by free CPU (403).
* **Recommendation:** "A decision fits a budget when `cpu_millis ≤ budget_cpu` and `memory_bytes ≤ budget_memory`. The round budget starts at free Allocatable and is reduced by each admitted decision."

#### K-8. "Every run starts with a warm-up" conflicts with the optional hook and with "warm-up on"
* **Reviewer:** `egm-style` (M7). Not the same as Z-9/C-9 (warm-up accounting).
* **Affected scope:** 88-90, 296-298, 442.
* **Discrepancy:**
  - Line 89 says every run starts with a warm-up, but the hook is optional and dummy has none.
  - Line 442 says "warm-up on", which implies a switch, but no key in `config/strategies.yaml` (273-290) controls one.
* **Recommendation:**
  - Line 89: "every run of a workload that declares `warmup:` starts with a warm-up Pod".
  - Either add an `engine.warmup` key, or drop "warm-up on" from 442.

#### K-9. The CLI's required env-var list ends in "…"
* **Reviewer:** `egm-style` (M8).
* **Affected scope:** 374-376.
* **Discrepancy:**
  - The list is open-ended, and "the agent node label" is not a variable name.
  - The variables already exist under exact names: `KUBE_CONTEXT` (`cluster/lib.sh:56`), plus `EXPERIMENT_NODE_LABEL`, `EXPERIMENTS_NAMESPACE`, `MONITORING_NAMESPACE` and `HELM_RELEASE` (`cluster/cluster.env:27-35`).
* **Recommendation:** list the exact set: `KUBE_CONTEXT`, `WORKLOAD_DATA_DIR`, `WORKLOAD_DATA_NODE_DIR`, `EXPERIMENT_NODE_LABEL`, `EXPERIMENTS_NAMESPACE`, `MONITORING_NAMESPACE`, `HELM_RELEASE`. The CLI exits non-zero and names each missing one.

#### K-10. "Task" has three meanings, and the same fields have different names in each structure
* **Reviewers:** `egm-style` (M4), `egm-structural` (S-4b). Overlaps C-6, C-7 and Z-14, with new evidence.
* **Affected scope:** 116, 157, 311-312, 322-325.
* **Discrepancy:**
  - Line 116 says "a task is one input file". This does not fit dummy tasks without `for_each` (C-7).
  - The code has both `spec.Task` and `spec.TaskInstance` (`src/scaler/spec.py:76,109`).
  - `TaskView.task` is the workflow task name.
  - The same field has different names in each structure:

    | Field | `TaskView` | `tasks.jsonl` | Dataset |
    |---|---|---|---|
    | Task id | `id` | `task_id` | `task_id` |
    | Input path | `input_path` | `path` and `host_path` | `input_path` |
    | Hash | `input_sha256` | `sha256` | `input_sha256` |

    `decisions.jsonl` uses `task`.
  - The spec does not say whether `input_path` is the path inside the Pod or on the host.
* **Recommendation:**
  - Define **task** = one task instance (`task_id`) and **workflow task** = an entry of `tasks:` (`workflow_task`). A task without `for_each` has null `input_*`.
  - Use `task_id`, `workflow_task`, `input_path` (Pod path), `input_host_path`, `input_sha256` and `input_group` in every structure.

### 🟢 Nit

#### K-11. Line 94 names the wrong thing as the NA baseline
* **Reviewers:** `egm-structural` (S-4a), `egm-style` (N6).
* **Affected scope:** 94 vs 291-293.
* **Problem:** line 94 says "`defaults.resources` = NA baseline". Line 291 says the baseline is the task's *resolved* resources, and the dummy `large` task overrides the defaults (`workloads/dummy/workflow.yaml:27`).
* **Recommendation:** reword line 94 as "a task's resolved resources (its `resources:`, else `defaults.resources`) = NA baseline = VPA cold start".

#### K-12. The revision note misstates where A16 went, and the change markers are inconsistent
* **Reviewers:** `egm-structural` (S-6), `egm-style` (N1).
* **Affected scope:** 3-7, 37, 39, 266, 331, 367, 415-418.
* **Problem:**
  - Lines 4-5 say A15-A17 are under Step 6. Step 6 lists A15 and A17 only; A16 was applied inline (43-57).
  - Some markers sit on single table cells (37, 39), while the Step 3 heading and the new "Task order" and "Timestamps" blocks carry no marker.
  - Only 9 of the 14 items carry an "(A#)" tag.
* **Recommendation:**
  - Reword lines 4-5: "A1-A14 and A16 applied here; A15, A17 and the nits under Step 6".
  - Use section-level markers only.
  - Add a one-line map from each A# to its section.

#### K-13. Stale statements remain in `step0-findings.md`, the context file that line 8 links to
* **Reviewers:** `egm-structural` (S-6, S-7), `egm-style` (N13).
* **Affected scope:** line 8, and A1's fix at 404 and 410.
* **Problem:**
  - `docs/methodology/step0-findings.md:100-101` still credits the "3 small bins fit" gain to the VPA-analog.
  - `:91` says "2.9 GB"; the database is 3,082,500,605 B = 2.87 GiB (`workloads/checkm2/DATA.md:8`).
  - `:27` says `5600m`, although A16 was applied in the spec.
* **Recommendation:** correct those lines or add a dated note, or list them under Step 6.

#### K-14. Cross-references point to bold run-in paragraphs that have no anchors
* **Reviewer:** `egm-structural` (S-5).
* **Affected scope:** 81, 92, 94, 113, 360; the blocks at 120-163 and 266-377.
* **Problem:** references such as "see Configuration" (94) cannot be linked, and the table of contents shows Step 3 as one block.
* **Recommendation:**
  - Make the Dataset contract blocks H3 headings and the Step 3 blocks H4 headings.
  - Write references as "Step 3 › Configuration".

#### K-15. Line 92 describes I/O counters in the present tense, but they are still a follow-up
* **Reviewer:** `egm-structural` (S-4c).
* **Affected scope:** 92 vs 213-215.
* **Recommendation:** "will record (Step 1 follow-up)".

#### K-16. The Prometheus export at run end is a single point of failure
* **Reviewer:** `egm-design` (D-3).
* **Affected scope:** 174-175, 209-210, 321, 432-437.
* **Problem:**
  - CPU for in-cluster OOM rows and the rss checks depend on one export at run end (`src/scaler/prometheus.py:125-188`).
  - Prometheus storage is an emptyDir on the 3g server node. If Prometheus restarts during a multi-hour run, that run's dataset fails the checks.
* **Recommendation:** export after each barrier into `metrics/round-<n>/`, and have `make dataset` concatenate the parts.

#### K-17. A kubelet admission rejection falls into `failed` / `error` and is not retried
* **Reviewer:** `egm-design` (D-4).
* **Affected scope:** 132-142, 349-353.
* **Problem:** a Pod with reason `OutOfmemory`, `OutOfcpu` or `UnexpectedAdmissionError` fails the task. This can happen when the engine's view of free Allocatable lags the kubelet's (for example, a Pod still terminating), so the strategy did not cause it.
* **Recommendation:**
  - Either add a `rejected` status that is retried at the same size without using an attempt, or abort the run.
  - At minimum, name these reasons under `error`.

#### K-18. New evidence on Z-7 (`input_group`); the severity of Z-7 is unchanged
* **Reviewer:** `egm-design` (D-6).
* **Affected scope:** 160-163.
* **New evidence:**
  - Matching real and copy bins by sha256 needs no hashes in code: `workloads/checkm2/DATA.sha256:3-6` already lists the real-bin hashes.
  - The hook lives in `workloads/checkm2/`, so reading `manifest.csv` does not break the workload-agnostic rule (102-103).
  - The leakage problem itself stands: merged bins such as `syn_017` share contigs with single-source subsamples (`workloads/checkm2/DATA.md:97-114`).
* **Recommendation:**
  - Keep the hook and have it return a sorted set of source bins.
  - State that Phase 2 splits by overlap of source sets, not by string equality.

#### K-19. Engine-side admission is chosen without a recorded reason, and alternatives are recorded elsewhere
* **Reviewers:** `egm-design` (D-7), `egm-structural` (S-8). The standard's section layout was ruled out of scope in rev 2 (K-8 of that review); it is not reopened here.
* **Affected scope:** 72-94, 349-356.
* **Problem:** the spec does not say why the engine does not simply create every Pod and let the scheduler hold the extras as Pending.
* **Recommendation:**
  - Add one line under "Decisions already made", for example: "Pending Pods would make `activeDeadlineSeconds`, the barrier and `unschedulable` detection depend on scheduler timing."
  - Optionally, point to `step0-findings.md` as the record of alternatives.

#### K-20. The wording of the status table is loose
* **Reviewer:** `egm-style` (N8).
* **Affected scope:** 138-141.
* **Recommendation:**
  - `oom`, "retried?": "yes, while `attempt < max_attempts`".
  - "no signal above" → "no row above matched".
  - `succeeded`: "exit code (wrapper's if present, else the container's) 0, reason `Completed` or null". This matches `src/scaler/measurement.py:189-194`.

#### K-21. Lines 127-128 could be read as saying `diag_anon_sampled_bytes` exists only on OOM rows
* **Reviewer:** `egm-style` (N9).
* **Recommendation:** "holds the sampled anon for every row with a Pod; for OOM rows it is the only anon value".

#### K-22. Step 0 findings: one number has the wrong source, some claims go beyond their evidence, and some text is out of date
* **Reviewer:** `egm-style` (N2-N5).
* **Affected scope:** 1, 6, 46-57.
* **Problems and suggested rewordings:**
  - The 6.0 Mbp merge result (48-50) came from an in-cluster run at 4Gi (`workloads/checkm2/DATA.md:86-90`), not from `docker run`. Add the source.
  - "Resource use **does** depend on the input" (46-47) rests on 4 bins, one run each. Suggested: "rose with input size across the 4 bins (one run each)".
  - "Throttling negligible" (54): quote the measured count instead (`step0-findings.md:62-63`).
  - "Only 4 distinct inputs exist" (55-57) predates the Step 2 generated bins. Put it in the past tense and point to Step 2.
  - Subjective wording at 1 ("trustworthy") and 6 ("the better design"). Suggested: "a first dataset that passes the Step 5 checks"; "where the Step 1-2 code differed from rev 2".

#### K-23. "Synthetic" names two different input sets
* **Reviewer:** `egm-style` (N7).
* **Affected scope:** 55 and 252.
* **Recommendation:** use "copy bins" and "generated bins" throughout, and define both once near line 55.

#### K-24. "max(128 MiB, 5 %)" does not say what the 5 % is of
* **Reviewer:** `egm-style` (N11).
* **Affected scope:** 289, 435.
* **Recommendation:** "max(abs, rel × `target_anon_peak_bytes`)".

#### K-25. Small details are undefined in the Step 3 and Step 5 contracts
* **Reviewer:** `egm-style` (N12).
* **Affected scope:** 336, 340, 417-418.
* **Recommendation:**
  - `sha256(task_id)[:10]`: say "lowercase hex of the UTF-8 task id".
  - "Canonical host-spec JSON": give the exact `json.dumps` arguments.
  - Line 340: say when Pods are deleted (right after they are observed, or after the barrier).

#### K-26. Line 68 states a portability requirement that nothing in Phase 1 checks
* **Reviewer:** `egm-style` (N14).
* **Affected scope:** 68 vs 502.
* **Recommendation:** "Scripts must not depend on Fedora- or SELinux-specific tools; WSL and cloud VM are not tested in Phase 1."

#### K-27. "CPU = 1 core per task" sits next to text that lets CPU vary
* **Reviewer:** `egm-style` (N15).
* **Affected scope:** 85 vs 293 and 403.
* **Recommendation:** add to line 85: "`cpu=` exists for Phase 2; Phase 1 runs keep 1 CPU."

---

## Reviewer ID map

| K-# | Design | Structural | Style |
| --- | --- | --- | --- |
| K-1 | D-1 | S-2 | M1 |
| K-2 | | S-1 | M2 |
| K-3 | | S-1 | M3 |
| K-4 | | S-2 | M5 |
| K-5 | D-5 | S-3 | N10 |
| K-6 | D-2 | | |
| K-7 | | | M6 |
| K-8 | | | M7 |
| K-9 | | | M8 |
| K-10 | | S-4b | M4 |
| K-11 | | S-4a | N6 |
| K-12 | | S-6 | N1 |
| K-13 | | S-6, S-7 | N13 |
| K-14 | | S-5 | |
| K-15 | | S-4c | |
| K-16 | D-3 | | |
| K-17 | D-4 | | |
| K-18 | D-6 | | |
| K-19 | D-7 | S-8 | |
| K-20 | | | N8 |
| K-21 | | | N9 |
| K-22 | | | N2-N5 |
| K-23 | | | N7 |
| K-24 | | | N11 |
| K-25 | | | N12 |
| K-26 | | | N14 |
| K-27 | | | N15 |
