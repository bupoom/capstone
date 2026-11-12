# Consolidated Review — `docs/prompts/phase1.md` rev 3 vs branch `phase1`

Date: 2026-11-12. This review was read-only: it changed no spec text and no code.
- **Target:** `docs/prompts/phase1.md` rev 3 (529 lines; changes marked `[r3]`).
- **Baseline:** the rev 2 review (`docs/reviews/2026-11-10-phase1-spec-rev2/`) and the code on `phase1` at 4b927a6.
- **Split:** the spec has no "Implementation Plan" header, so `## Deliverables` (line 183) was used as the boundary. FeatureRange = 1-182 and DetailedRange = 183-529.
- **Owner decisions not reopened:** SELinux relies on k3d privileged nodes. The VPA criterion is "decided memory below NA after `min_samples`". No finding below depends on either decision.

| Stage | Report | Reviewers | Status |
|---|---|---|---|
| 5 Zoom out | `zoom_out_report.md` (Z-1..Z-26) | zoom-out, inventive-catalyst | completed |
| 6 Comprehension | `comprehension_report.md` (C-1..C-14) | comprehension | completed |
| 7 Critic | `critic_report.md` (K-1..K-27) | design, structural, style | completed |
| 8 Intermediate zoom out | `intermediate_zoom_out_report.md` (M-1..M-8) | zoom-out | completed |
| 9 Implementation readiness | `implementation_readiness_report.md` (I-1..I-28) | implementation-readiness, codebase-details, style | completed after one retry each, because of an API rate limit |

Line numbers below refer to rev 3.

## Bottom line

1. **A1-A14:** 7 items are resolved: A1, A8, A9, A10, A13, A14, and A7 with a recommended cut. 3 are resolved in the spec text, with the code still to do in Step 3: A5, A11 and A2's taxonomy. 4 are only partly resolved: **A2, A3, A4, A6**. A12 is partly resolved and is the main carrier of the open work.
2. **Contradictions:** the new sections conflict with each other in three places: parameters (A6), allowed nulls (A2) and admission (A4). Against the code, the spec assumes record fields that `AttemptOutcome` does not have. All other differences from the code are Step 3 work the spec already lists, with one exception: the `host_spec_id` definition (A-9 below).
3. **Can Step 3 be built without design decisions?** **No.** Three blockers decide the structure of `engine.py`: the attempt-record shape, parameter resolution and the admission algorithm. Five majors would also force guesses. The reviewers estimate the fix at roughly 25-40 lines of spec text, which is small compared with the 3-day Step 3 slot. Stage 9 lists 31 concrete open decisions; most are minor and settle once A-1 to A-8 are written down.

The orchestrator checked these claims directly against the files:
- **A-1:** `AttemptOutcome` (`src/scaler/measurement.py:125-142`) has no `memory_max`, wall time, I/O counters or Pod-level reason. Its `status` covers only `succeeded`, `oom` and `failed`.
- **A-3:** the allowed-null list (spec 165-181) never allows `failure_reason` to be null, yet the spec makes it null for every task that did not fail.
- **A-2:** `cpu=`, `memory=` and `initial_memory=` are not keys in the YAML at 273-290, and the YAML is split into sections while every parameter key is flat.
- **A-9:** `cluster/host_spec.py:122` puts `generated_at` into the JSON that is hashed.

## A1-A14 status (merged across stages)

| Item | Verdict | What remains | Action |
|---|---|---|---|
| A1 VPA criterion | Resolved | `step0-findings.md:100-101` still credits "3 small bins fit" to VPA. The P90 estimate at 404 ignores the bucket edge | Nits (K-13, Z-11) |
| A2 Dataset contract | **Partial** | The null list fails ordinary rows. Columns are not listed by name. `AttemptOutcome` lacks fields | A-1, A-3 |
| A3 Outcome taxonomy | **Partial** | No record for a rejected bump. No outcome for a Pod that never ends. No `task_status` derivation rule | A-3, A-4 |
| A4 Admission | **Partial** | No algorithm. Two components decide fit. No data source. Warm-up counted at 350 but not at 305 | A-5 |
| A5 Hooks | Resolved in the spec | `spec.py:198-199` still rejects the keys (planned Step 3 work). Warm-up Pod details are open | A-7 (scope) |
| A6 Config | **Partial** | Flat keys vs sections, and override keys that are not in the YAML | A-2 |
| A7 Leakage group | Resolved, weak | `input_group` does not separate generated bins, which share 4 roots (`DATA.md:97-125`) | A-6 (cut it) |
| A8 Prom check | Resolved | Base of the "5 %" not stated. rss is not in `EXPORT_METRICS` yet (listed follow-up) | Nit |
| A9 Gate run | Resolved | The memstat sampler needs a run-id before the run exists (Z-17) | Nit |
| A10 Cache state | Resolved | I/O field names are not given (I-11). Present tense at 92 | Nit |
| A11 Swap / re-derivation | Resolved in text | The raw signals it re-derives from are not stored | A-1 |
| A12 Step 3 contract | **Partial** | See A-1 to A-8 | A-1..A-8 |
| A13 Stale Step 1-2 text | Resolved | Checked line by line against `measure.sh:96`, `measurement.py`, `lib.sh`, `spec.py` and `DATA.md` | — |
| A14 Censored-peak wording | Resolved | Agrees with `step0-findings.md:130-133` | — |

The revision note says A16 moved to Step 6, but it was applied inline (K-12).

## Action items

### 🔴 Blockers — settle before writing `engine.py`

| ID | Action | Lines | Why |
|---|---|---|---|
| A-1 | **Store raw facts, derive columns later.** Define the `attempts.jsonl` record as raw wrapper output (all keys, including `memory_max`, wall time and I/O) plus container facts (exit code, reason, signal) and Pod facts (`status.reason`, phase, conditions). This matches the pattern in `cluster/smoke.py:158-166`. `make dataset` then derives `status`, `censored` and every `diag_*` column. Extend `classify_attempt` with `evicted`, `timeout` and Pod inputs. | 132-146, 165-181, 319, 368-370, 424-430 | `AttemptOutcome` cannot fill the contract's columns or the A11 re-derivation. This change also turns K-1, K-2 and K-4 from Step 3 work into Step 5 work. |
| A-2 | **Parameter namespace.** Add `na.cpu`, `na.memory` and `vpa.initial_memory` (default null). A bare key resolves in `engine`, then in the selected strategy's section, and anything else is an error. `checks.*` cannot be overridden and is read from the run snapshot. Give value types (Mi strings vs numbers). Flatten `prom_rss_tolerance`. | 269-294, 453-455, 482-486 | Rule 271 rejects the keys that the spec's own forced-OOM and run-2 commands use. The `config.engine` snapshot-key collision raised in Z-1 is disputed: `run.json["config"]` is keyed by env-file name. |
| A-3 | **Admission algorithm, with one owner of fit.** The strategy returns decisions for all ready tasks in order, plus a `parallelism` cap. The engine admits head-of-line and tests CPU and memory together. Pick one rule for backfill after a deferral: stop at the first deferral, or skip and continue. Log deferrals or not, but say which. An oversize decision is `unschedulable` for any attempt, with `failure_reason = bump_exceeds_allocatable` on a retry. Order `ready` by (`enqueued_at`, task order). Remove VPA's own fit rule. | 317, 322-327, 347-356, 393-404 | Without this, two implementers produce different `decisions.jsonl` files, queueing delays and co-location. Three stages raised it independently. It also settles C-2 (no record for a rejected bump). |

### 🟡 Major

| ID | Action | Lines | Why |
|---|---|---|---|
| A-4 | **Abort and cleanup rule.** Triggers: barrier deadline, a waiting reason such as `ErrImageNeverPull` or `CreateContainerConfigError`, an empty plan, Ctrl-C. On abort: save state, delete the run's Pods, set `run.json` status `aborted`. `make dataset` accepts only `completed`. Say when Pods are deleted relative to log capture and the Prometheus CPU fallback (`smoke.py` waits up to 90 s per OOM Pod, which would distort queueing delay). | 358-359, 340-341, 216 | Pods that started end through `activeDeadlineSeconds`. Only Pods that never start can hang the barrier, which is why Stage 8 lowered Z-2 from blocker to major. |
| A-5 | **Admission data source.** Add a `kube.py` helper that reads node Allocatable and lists the non-terminal Pods on the agent. Give the effective-request formula: max(init containers, sum of app containers). Fix the warm-up contradiction (305 vs 350). | 349-350, `src/scaler/kube.py` | No such helper exists today (I-4). |
| A-6 | **Workload contract in one place.** `FEATURE_NAMES` is required and must equal the keys `features()` returns. A `None` feature aborts the run, which settles the `gc_content` conflict at `features.py:64`. `input_*` is null for tasks without `for_each` (dummy). Cut `input_group` and `diag_manifest_*` from Phase 1, or define them as diagnostics only. | 110-113, 148-163, 180, 296-308 | This settles Z-7, Z-10, C-7, K-5 and K-10. |
| A-7 | **Step 3 scope and exit.** Add a file list: create `engine.py`, `strategy.py`, `pods.py`, `units.py`, `__main__.py` and `cluster/run.sh`; change the Makefile, `spec.py`, `measurement.py` and `kube.py`; fix the importers of `kube_units.py`, including `node_report.py` on the host Python. Add an exit criterion and say whether NA lands in Step 3 or Step 4. Move posthoc parsing to Step 5 so Step 3 only validates the key. Read node conditions and events after each barrier instead of running a second watch. Put Step 3's optional parts into the cut order. | 266-378, 518-529 | The scope is too large for 3 days, and the cut order would drop VPA before the optional items (Z-8, M-6, I-1, I-2). |
| A-8 | **Null table and `task_status` mapping, before Step 5 (17 Nov).** Write a column table with name, prefix, type, unit and null rule. Allow `failure_reason` to be null when `task_status != failed`. Give the attempt-to-task status rules, including tasks that succeeded after an OOM. Say whether checks skip null comparisons. | 132-146, 165-181, 417-430 | As written, every succeeded row fails `make dataset` (K-1, verified twice). The `posthoc_*` sub-claim of K-1 is disputed: those columns are absent, not null. |
| A-9 | **Define `host_spec_id` over a stable subset.** Hash `host`, `tools`, `pinned`, `config` and `nodes[].{capacity, allocatable, versions}`, with sorted-key compact JSON. Exclude `generated_at`, `git_*` and `cluster_running`. | 417-418 | `cluster/host_spec.py:122` puts a timestamp into the hash, so no two runs share an id (I-5, verified). |
| A-10 | **One history source for strategies, and one word for it.** VPA reads `ctx.history` or keeps its own state from `observe()`, but not both. "Uncensored" and "succeeded" must mean the same set. `make dataset` must read features from `tasks.jsonl`, not live workload code. | 316, 324-327, 393-404, 368 | These are I-6, I-7 and I-8. They decide what VPA learns from, and whether a dataset can be rebuilt later. |

### 🟢 Nit (fix in the same edit, or in Step 6)

- **Warm-up:** counted at 350 vs not counted at 305 (Z-9/C-9). "Every run" vs an optional hook (K-8). "Evict" is used for page-cache reclaim; the record fields are undefined (I-21, Z-18).
- **CLI:**
  - The env-var list ends in "…" (K-9). This is partly disputed, because `lib.sh:40-46` already calls `require_var`.
  - `OUT` collides with `Makefile:12` (Z-12).
  - Edge cases of `--input` (I-17).
  - Run 2's "re-run just the OOM bins" cannot be expressed with one glob. Allow `--input @file` or a list (C-5/Z-16).
- **Status and outcome wording:**
  - `evicted` is a valid status that is still meant to fail collection. Say so in one sentence (Z-5).
  - Line 81 says agent-level OOM is detected, but nothing detects it (Z-6).
  - A kubelet admission rejection is classed as `failed` (K-17).
  - Page alignment for `memory_max == applied` (I-9).
- **Naming:**
  - `diag_cpu_seconds` vs `cpu_usage_seconds` (K-3).
  - `decisions.jsonl` vs `Decision` field names (Z-14, I-25).
  - "Task" has three meanings (K-10).
  - "Synthetic" names two input sets (K-23).
  - Line 94 names the wrong NA baseline (K-11).
- **Formulas:**
  - The VPA bump uses literals instead of its parameters (I-27).
  - The VPA formula needs to be written out (C-12, Z-11).
  - The "5 %" base (K-24).
  - Forced-OOM expectations: rows per task, and whether VPA attempt 3 at 1475 MiB is expected to pass (C-14, Z-24).
- **Docs:**
  - Stale lines in `step0-findings.md` (K-13, K-22).
  - Change markers (K-12).
  - Undefined domain terms (C-10).
  - The O1 test lives in another file (C-11).
  - The test plan names areas, not cases (I-15).
  - Remaining I-10..I-28 details: timestamps, frozen dataclasses with mutable fields, `smoke.py` reuse, garbled acceptance lines at I-28.

### Disputed or downgraded (Stage 8 and Stage 9)

- **Z-2/C-3, barrier deadline: 🔴 → 🟡.** `activeDeadlineSeconds` already ends started Pods, so this is now A-4.
- **Z-5, Z-6, K-3, K-7, K-8, K-9, K-10, C-5, C-6, C-7: 🟡 → 🟢.** In each case the intent is clear or the item is folded into a blocker.
- **Z-3/C-1/K-6 (to A-3) and Z-4 (to A-1): 🟡 → 🔴.**
- **Disputed recommendations:**
  - Z-25: move the wrapper tunables into YAML now.
  - K-16: the single Prometheus export is a single point of failure. The smoke pattern is accepted; the run is simply re-run.
  - The snapshot-key part of Z-1.

## Order of work

1. **Before any Step 3 code:** A-1, A-2, A-3, then A-4 and A-5. These fix the structure of `engine.py`, `pods.py` and the record files.
2. **Alongside Step 3:** A-6, A-7, A-9, A-10, plus the warm-up and CLI nits.
3. **Before Step 5 (17 Nov):** A-8.
4. **Step 6 docs:** the remaining nits.

Stage 9's numbered list of 31 decisions (`implementation_readiness_report.md`, section "Open design decisions for Step 3") works as a checklist. After the spec edit, every entry should point to a line of spec text.

## Traceability matrix

| Action | Source findings |
|---|---|
| A-1 | Z-4, M-1, K-1 (part), K-2, K-4 (part), I-11, I-carried M-1, decision 7, decision 8 |
| A-2 | Z-1, C-4, M-2, I-13, decisions 1-2 |
| A-3 | Z-3, Z-22, C-1, C-2, K-6, K-7, K-19, M-3, I-24, decisions 3, 5, 6, 13 |
| A-4 | Z-2, Z-19, Z-20, C-3, M-4, I-3, decisions 9-10 |
| A-5 | Z-9, C-9, I-4, decision 4 |
| A-6 | Z-7, Z-10, C-7, K-5, K-10, K-18, M-5, decision 18 |
| A-7 | Z-8, Z-15, Z-23, M-6, I-1, I-2, I-10, I-19, decisions 21, 24, 27, 29, 31 |
| A-8 | K-1, K-4, M-7, Z-13, I-14, decisions 11-12 |
| A-9 | I-5, K-25 (part), decision 20 |
| A-10 | I-6, I-7, I-8, decisions 14-15, 19 |
| Nits | Z-5, Z-6, Z-11, Z-12, Z-14, Z-16-Z-18, Z-21, Z-24-Z-26, C-5, C-6, C-8, C-10-C-14, K-3, K-8, K-9, K-11-K-17, K-20-K-27, M-8, I-9, I-12, I-15-I-28, decisions 16-17, 22-23, 25-26, 28, 30 |
