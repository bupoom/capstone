# Consolidated Review — `docs/prompts/phase1.md` rev 2 vs Steps 0-2 code

**Scope.** Spec `docs/prompts/phase1.md` (271 lines) against branch `phase1`, commits d25d72f (Step 1) and a9124d4 (Step 2). Review only: no repo file was changed. The six report files in the repo root are new.

**Pipeline.** Stages 5 → 9 ran in order, one audit round each. All 11 reviewer runs completed; none failed or were left out.

**Excluded as known stale.** These were not reported:
- run 2 at 3Gi
- protein counts
- SELinux wording
- memory saturation vs linear fit

> ⚠ **Check this exclusion.** Several reviewers counted the code's reliance on k3d privileged nodes (Docker `label=disable`, `cluster/lib.sh:71-93`) as part of "SELinux wording".
> - If you meant only the wording, then this is a real conflict with spec line 83 ("No `label=disable` / SELinux bypass in the cluster path") and with acceptance line 233-234 ("without any SELinux bypass").
> - Decide explicitly: either change the constraint, or change the cluster path.

Per-stage reports:
- `zoom_out_report.md` (Z-#)
- `comprehension_report.md` (C-#)
- `critic_report.md` (K-#)
- `intermediate_zoom_out_report.md` (M-#, plus regrading)
- `implementation_readiness_report.md` (I-#)

## Bottom line
- **What matches.** Steps 1-2 are faithful on structure:
  - engine core free of "checkm2"
  - labels
  - injected wrapper
  - Guaranteed QoS, init container included
  - uid-scoped export
  - O1 smoke fix and swap check
  - spec loader with fan-out
  - pre-run-only features
  - deterministic generator
  - pinned base image and Miniforge
- **The code-vs-spec deviations are small.** In most of them the spec text is out of date, not the code wrong.
- **The risk is in what the spec does not yet say**, which Steps 3-5 depend on:
  1. **Target contract.** When a row's anon peak is a valid target, and what bound a censored row carries.
  2. **Outcome taxonomy.** Statuses beyond OOM, who sizes a retry, and admission/clamp semantics.
  3. **Column roles.** Feature vs target vs diagnostic vs post-hoc vs group key.
  4. **One impossible acceptance criterion.** VPA "more than 2 tasks in a round".
  5. **Environment claims stated as facts but never measured.** Warm cache, no eviction, Prometheus consistency.
- **Deadline.** None of this blocks Steps 1-2. Items 1-4 must be settled before Step 3/4 code is written. Item 5 needs one gate run before the overnight collection (19-22 Nov). Rows collected under an ambiguous rule cannot be relabelled later.

## Action items

### 🔴 Blockers — settle before writing Step 3/4

| # | Action | Spec lines | Why |
|---|---|---|---|
| A1 | **Fix the VPA acceptance criterion or run 3's inputs.** Options: (a) VPA demo on small inputs only, ≈1656 MiB → 3 Pods; (b) change the criterion to "decided memory < NA after `min_samples`"; (c) per-size-class histogram, documented as a deviation. Delete or move line 199-200 ("3 small tasks fit") to Predictive. | 195-200, 223-224, 240-241 | One global P90 on copy bins ≈ 2074 × 1.15 = 2385 MiB → floor(5659/2385) = 2. The criterion can never pass. |
| A2 | **Write a "Dataset contract" section** (≈15 lines, after Hard constraints). It should contain: `target_anon_peak` = container `memory.stat anon`, 0.5 s sampled, a lower bound; valid only when `status == succeeded`; OOM rows `censored=true` with bound = **applied** limit, sampled/progress anon kept as diagnostic; target null for every other status; add `status`, `applied_memory_bytes`, `anon_peak_source` to the column list; list the allowed nulls. | 109-114, 210-217 | Today only OOM is censored (`measurement.py:203`). Timeouts and crashes become "true" peaks. A no-wrapper-line OOM has an undefined value in the spec (the code already falls back to `CAPSTONE_PEAK` → null). |
| A3 | **Define the outcome taxonomy and retry ownership.** Statuses: `succeeded/oom/timeout/evicted/failed/unschedulable/skipped_upstream_failed`. Only `oom` is retried. `max_attempts` = total attempts. NA retries at the same size. Say which strategy the forced-OOM test uses and how `memory=1Gi` is passed. Mark dependents of a failed task as skipped so the loop terminates. | 163, 170-173, 192, 238-239 | NA has no bump rule but the test expects one. Eviction is invisible to `kube.container_termination`. The dummy DAG could never drain. |
| A4 | **Fix admission semantics.** Compare against **free** Allocatable (minus node-exporter 32Mi, the warm-up Pod, etc.). A task over the limit → `unschedulable`. A full round → defer the tail; never lower a decided size. A bump above Allocatable → `failed`. | 166-168, 197-199 | "Clamp" contradicts "unschedulable". Lowering memory creates OOMs the strategy did not decide (contradicts line 65). |
| A5 | **Add workload-agnostic schema hooks:** optional `warmup:` (volumes, `find … -exec cat`, limit ≥ DB + margin, record fields) and `posthoc:` (parser module like `features:`). | 160-161, 214-215 | `spec.py` rejects unknown keys. The core cannot name checkm2. `cat` on a directory fails. A warm-up Pod with a small limit evicts its own cache. |
| A6 | **Name one source for engine and strategy settings** (`config/strategies.yaml` + `--param`/`PARAMS=`, snapshotted in `run.json`). Give `min_samples` a default. State that workflow `defaults.resources` = NA baseline = VPA cold start. | 170-173, 192-199 | "From config" matches no existing file. The workflow schema rejects the keys. The CLI has no flags. |

### 🟡 Major

| # | Action | Spec lines | Why |
|---|---|---|---|
| A7 | **Column roles by prefix:** `pre_*` (= `features.FEATURE_NAMES`) is the only allowed feature set. Use `target_*`, `diag_*` (memory.peak, CPU, wall, decided/applied resources, provenance), `posthoc_*`. Add `input_group` (sha256 / real-bin root / `source_bins`) and state that Phase 2 splits are grouped by it. Replace the deny-list check with "features == pre_*". | 85-87, 212-218 | The deny-list misses CPU, wall time, memory.peak and decided memory (which caps censored peaks, so it leaks the target). 25 byte copies per bin plus merges of the same 4 roots break a random split. |
| A8 | **Redefine the Prometheus check.** Run it on the per-run Parquet export, not live Prometheus. Add `container_memory_rss`. Make it one-sided with a stated tolerance, and require a series for every attempt uid. | 115-117, 218-219 | Working set includes page cache and the error can go either way (the README OOM smoke shows working set *below* the peak). Prometheus is emptyDir with 24 h retention. |
| A9 | **Pre-collection gate run.** NA, 2 Pods, warm-up, ≥10 bins including the largest. Record node `MemoryPressure`, eviction events, agent `memory.stat`. | (new, before 221) | Capacity is over-reported (6291.5 vs 6144 MiB), `eviction-hard 200Mi`, and active DB cache plus ≈4 GiB anon. No parallel CheckM2 run has been done in-cluster yet. Evictions are not retried. |
| A10 | **Record cache state; don't promise it.** Change 72-73 to "warm at run start; residency recorded". Have the wrapper add `io.stat` rbytes or `pgmajfault` / `workingset_refault_file`. | 72-73, 160-161, 228 | Cache headroom is smaller than the 2.9 GB DB. Eviction depends on parallelism, which differs between strategies and biases wall time. It does not affect the anon target. |
| A11 | **Add a per-row `swap_peak_bytes == 0` check.** Replace the vacuous "anon ≤ limit" check with `anon ≤ memory.peak`. Re-derive "OOM rows censored" from the raw signals. | 216-217 | The host has 8 GiB zram, and swapped anon disappears from the target. Two of the current checks cannot fail. |
| A12 | **Step 3 contract:** fields of `RoundPlan`/`RoundContext`/`TaskResult`; the files `attempts.jsonl`, `decisions.jsonl`, `tasks.jsonl` (sha256 and features at run start); task order (`expand` is lexicographic); memory unit; Pod naming (task ids contain `_`/uppercase, which are invalid DNS-1123); generic Pod builder; CLI env contract (`make run` → script that sources `lib.sh`); `--input` semantics; move `kube_units.py` into `src/scaler/`. | 159-178 | Otherwise every one of these is a guess at implementation time. `host_spec` silently becomes null without the env vars. |
| A13 | **Update stale Step 1-2 spec text to match the code:** `for_each: {volume, glob}`; `ctr` import and image *ID* (not digest); JSON keys, `CAPSTONE_PEAK` progress lines (16 MiB steps); kernel (`memory.oom.group`), not kubelet, kills the container; generator `set`/target-bp/shuffle-merge; manifest `fraction` is a bp fraction. | 97-113, 131, 140-141, 147-153 | The code is the better design in each case. Fix the spec, not the code. |
| A14 | **Align `step0-findings.md:130` ("censored peak = limit") with spec 113 / A2.** | 113 | The two documents contradict each other. |
| A15 | **Close the bin provenance TODO.** | 92-93 | `DATA.md:63` is still TODO, and every input derives from these 4 bins. |
| A16 | **Fix units and conversions** (5600 MiB = 5.47 GiB; 1234 MiB = 1.21 GiB; 2074 MiB = 2.03 GiB). Replace `5600m` with MiB. Say whether "1.88 MB" is a file size or bp. | 28-44, 149-150 | `m` means milli in Kubernetes notation. Some of these may overlap your "linear fit" stale item. |
| A17 | **Clarify the post-hoc status of "predicted proteins".** Disambiguate "features" (functionality vs model input). Define "run" vs "attempt". | 24, 30, 39, 72, 144 | The only input/resource relationship shown uses a post-hoc variable. |

### 🟢 Nit (Step 6 docs or later)
- Define "bin", glossary entries for O#/F# and "the proposal", HPA `current`/slot (C-10–13, C-18).
- Fix the self-contradicting sudo sentence (K-10).
- Hard-coded tunables in `src/` (0.5 s, 16 MiB, 100m/32Mi, 1Gi/3600 s fallback). Pins also live in `pyproject.toml` and the conda lock. Unpinned apt packages and k3d (Z-23, K-13, I-nit).
- Image contract: the image needs `/bin/sh`, `date +%s%N`, fractional `sleep`; the template repeats the ENTRYPOINT (K-14).
- An OOM with exit 0 is classified `oom` (cannot happen under group kill) (K-15).
- Run 2 time estimate ≈3.6 h (up to 676 s per task) (M-6).
- `memory.peak` depends on read history in the cluster; label it diagnostic (M-4).
- The `inputs` volume also exposes the DB, and the default data dir exposes the repo source (K-17).
- `file_size_bytes` carries a generator artefact (80-column wrap, long headers) (K-6c).
- Dataset column definitions (host-spec id, throttled ratio, units, `RUNS=` separator, merged path); file boundary and test map for Steps 3-6; the cut order should drop the matching acceptance criteria; Ctrl-C behaviour; spell out the O1 test inline.

### Disputed / downgraded (from Stage 8)
- **C-1 and Z-1, both 🔴 → resolved into A2.** The code already has the fallback chain and a `status` field. What is missing is spec text and dataset columns.
- **Z-4 / I-16 (node-level OOM misread as task OOM): low likelihood.** A Guaranteed limit ≤ Allocatable (5691.5) < the kubepods limit (5891.5). A rare OOM of the whole agent container (k3s + containerd share 6g) is still possible. Eviction (A9) is the main non-limit risk.
- **Z-2: the direction was wrong.** The working-set error can go either way; A8 replaces it.
- **Z-5/K-5: the risk is real, but the size was overstated.** Wall-time bias only, measured in seconds per task (A10).
- **K-8: out of scope.** "Alternatives/Risks sections" for a task prompt; fold the few risks that matter into A2/A9.
- **Z-7: partly wrong.** Byte copies already group by `input_sha256`.

## Settle before collection vs can wait
- **Before Step 3/4 code:** A1-A6, A12.
- **Before the first collection run:** A7 (naming only), A8, A9, A10, A11, A14.
- **Step 6 docs:** A13, A15, A16, A17, Nits.
- **Phase 2:** grouped-split enforcement, `file_size_bytes` artefact, anon-vs-limit dependence test, non-anon memory sampling, VPA decay semantics beyond A1, HPA details.

## Traceability matrix

| Action | Raw findings |
|---|---|
| A1 | M-1, I-1, style-9 B1 |
| A2 | Z-1, Z-3, Z-8, Z-21, C-1, C-3, C-4, K-3, K-4, I-14 (part), I-16 |
| A3 | Z-11, Z-12, C-2, C-6, K-1, K-2, K-16, I-4 (part), I-7 |
| A4 | C-7, Z-15, I-2 |
| A5 | I-3, K-5 (part), C-14 (part) |
| A6 | Z-13, C-16, I-4, I-10 |
| A7 | Z-6, Z-7, C-8, K-6, I-20, M-4 |
| A8 | Z-2, C-9, M-3, I-19 |
| A9 | K-2, M-2 |
| A10 | Z-5, K-5, C-14, I-17 |
| A11 | Z-14, M-5, I-18, codebase N9 |
| A12 | C-15, I-5, I-6, I-8, I-9, codebase N7 |
| A13 | Z-19, Z-20, Z-21, Z-22, I-11, I-12, I-14, I-15 |
| A14 | Z-3, K-3 |
| A15 | Z-18, I-13 |
| A16 | Z-16, C-17, K-11, K-19 |
| A17 | K-7, K-9, C-12 (part) |
| Nits | Z-9, Z-10, Z-23, C-10–13, C-18, C-19, K-8, K-10, K-12–15, K-17, K-18, K-20, K-21, M-6, I-nits |
| Excluded (stale) | Z-17* (*see warning at top), K-12 if it matches "memory saturation" |
