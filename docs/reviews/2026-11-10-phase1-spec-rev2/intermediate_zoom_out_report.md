# Stage 8 — Intermediate Zoom Out Report

Target: `docs/prompts/phase1.md` (rev 2), full file. Inputs: the Stage 5–7 reports plus the code. The document is unchanged since those reports.
Reviewer: egm-zoom-out (completed). It treated Z-17 (privileged nodes / `label=disable`) as covered by your "SELinux wording" stale item.
The orchestrator verified these claims in the code: node-exporter requests 32Mi (`monitoring-values.yaml:69-72`), Prometheus storage is emptyDir (`monitoring-values.yaml:108-110`), eviction-hard is set (`k3d-config.yaml:46`), NA defaults 2560Mi / timeout 1800 s (`workloads/checkm2/workflow.yaml:8-11`).

## (a) Root causes
About 90% of the findings come from five gaps:

| Root cause | Findings |
|---|---|
| R1. No **target contract**: one place that says what the label is, when it is valid, and what the bound is for censored rows | Z-1, Z-3, Z-8–10, Z-14, Z-21, C-1, C-3, C-4, C-7, K-3, K-4, K-15 |
| R2. No **failure list**, and no rule for who sizes a retry | Z-4, Z-11, Z-12, C-2, C-6, K-1, K-2, K-16 |
| R3. **Column roles** not declared (feature / target / diagnostic / post-hoc / group key) | Z-6, Z-7, C-8, K-6, K-7, K-9 |
| R4. Claims about the environment are **stated, not measured** | Z-2, Z-5, Z-15, C-9, C-14, K-2, K-5 |
| R5. References out of date (proposal, O#/F#, Step 0 text vs code) | C-10–12, C-18, Z-13, Z-16, Z-18–20, K-10, K-11, K-13, K-14, K-20, K-21 |

**Smallest fix:** add one "Dataset contract" section (about 15 lines) after Hard constraints. It makes four decisions:
- **D1 Target.** `target_anon_peak_bytes` is the container cgroup's `memory.stat anon` sampled every 0.5 s. It is a lower bound, and it is valid only when `status == succeeded`. OOM rows set `censored = true`, and their modelling bound is the **applied** limit (after any clamp). Their progress-line anon is kept only as a diagnostic. For every other status the target is null. Add `status` and `applied_memory_bytes` to the column list (spec 210-215).
- **D2 Status list.** The statuses are `succeeded | oom | evicted | timeout | failed | unschedulable`. Only `oom` is retried, and the strategy sizes the retry. NA retries at the same size, so it ends `failed` after `max_attempts`. Any eviction or node `MemoryPressure` flags the run.
- **D3 Column roles by prefix.** `pre_*` (= `features.FEATURE_NAMES`) is the only allowed feature set. The other prefixes are `target_*`, `diag_*` and `posthoc_*`. `input_sha256` and `source_bins` are declared as group keys.
- **D4 Record, don't assert.** Record the warm-cache state with I/O counters instead of assuming it. Redefine the Prometheus check (M-3). Add a gate run before collection (M-2).

R5 is Step 6 documentation work and does not change the data.

## (b) Re-grading of earlier findings

| ID | New verdict | Reason |
|---|---|---|
| C-1 🔴 | → 🟢 | The code and README already define the fallback chain: final value → highest `CAPSTONE_PEAK` → null (`measurement.py:172-179`, `README.md:210-214`). Only the spec is missing the sentence. |
| Z-1 🔴 | → 🟡 | `status` already separates failed from succeeded. The real gap is that `status` is missing from the spec's column list. A timeout is unlikely: at most 676 s CPU against an 1800 s timeout. |
| K-3 / Z-3 | partly overstated | Decided memory is already a column. The only gap is whether it is recorded before or after the clamp (C-7). |
| Z-4 | proposed fix doesn't work | Under group kill the wrapper's `oom` field is never printed in the cluster. A Guaranteed Pod limit ≤ Allocatable (5691.5) < the kubepods limit (5891.5), so a Pod-level OOM from anon alone can't happen. The real non-limit risk is eviction (M-2). |
| K-1 🟡 | → 🟢 | `OOMKilled` is a reliable signal under `memory.oom.group`. This is a documentation fix. |
| Z-2 | direction wrong | The working-set error can go either way. The README measured working set *below* the peak in the OOM smoke test (186–198 vs 256 MiB). After warm-up, the DB cache is mostly charged to other cgroups. C-9 states the correct problem. |
| Z-5 / K-5 | impact overstated | The cache state does not affect the anon target. Re-reading the DB costs seconds against 200–680 s tasks. Soften the wording and record I/O counters instead of engineering a guarantee. |
| Z-7 | partly wrong | Byte copies already group by `input_sha256`. The manifest has `source_bins`. The split rule itself is Phase 2 (ML is out of scope, spec 250). |
| Z-6 / K-6 / C-8 | valid; enforcement in Phase 2 | Only the naming (D3) must be set before the schema is frozen. |
| K-7 | overstated | `step0-findings.md:56-57,81-82` already marks proteins as post-hoc. |
| K-8 | out of scope | This is a task prompt, not a feature spec, so Alternatives/Risks sections are overhead before 11-24. |
| C-10/11/12/18 | → 🟢 | The reader is an agent with repo access, and line 10 links 99-observations. |
| Z-19/20/22 | accept | These deviations are reasonable. Update the spec, not the code. |

## (c) Missed by Stages 5–7

| ID | Sev | Finding | Evidence |
|---|---|---|---|
| M-1 | 🔴 | **The VPA acceptance criterion (spec 240-241, "more than 2 tasks in a round") cannot be met.** VPA-analog v1 makes one size decision per workload, not per input. On the copy bins (half ~1.42 GiB, half ~2.0 GiB), P90 ≈ 2074 MiB × 1.15 ≈ 2385 MiB. Free Allocatable ≈ 5659 MiB, and floor(5659/2385) = **2**. Before `min_samples` it uses NA's 2560Mi, which also gives 2. Three Pods would need ≤ 1886 MiB each, which would OOM the large bins. A 24 h half-life does nothing within a 3.5 h run. Spec 199-200 ("3 small tasks fit") describes per-input sizing, which is Predictive's claim. **Fix:** either change the criterion ("decisions change after `min_samples`; parallelism follows the decided size") or run the VPA demo on a small-input subset. Settle before Step 4. | spec 195-200, 224, 240-241; `monitoring-values.yaml:69-72` |
| M-2 | 🟡 | **Eviction risk (hypothesis, untested).** The kubelet computes `memory.available` from an over-reported capacity (6291.5 vs real 6144 MiB). Active DB cache (read once by warm-up, then again by DIAMOND) plus ~4 GiB anon can push it below 200Mi, and the kubelet then evicts. Evictions are not retried. **Fix:** before run 1, do one gate run: NA, 2 Pods, warm-up, ≥10 bins including the largest. Record node `MemoryPressure`, eviction events and the agent `memory.stat`. | `k3d-config.yaml:46`; `README.md:269-278` |
| M-3 | 🟡 | **The Prometheus check reads a database that may be gone.** Prometheus storage is an emptyDir with 24 h retention, so `make dataset` after `make down` or after a Prometheus restart finds nothing. **Fix:** run the check on the per-run Parquet export and add `container_memory_rss` to `EXPORT_METRICS`. Make it one-sided: a series exists for every attempt uid, and rss max ≤ wrapper anon + tolerance. | `monitoring-values.yaml:108-110`; `prometheus.py:22-29` |
| M-4 | 🟢 | In the cluster, `memory.peak` depends on read order (who first charged the DB cache). Label it `diag_` and note that it depends on history. | spec 41-42, 67-68 |
| M-5 | 🟢 | swap == 0 is checked only in smoke, not on dataset rows. The host has 8 GiB zram, and swapped-out anon would silently lower the target. Add the check to Step 5. | `smoke.py:182-187`; `README.md:305-306` |
| M-6 | 🟢 | Run time is underestimated for run 2: generated bins take up to 676 s, so the run is ~3.6 h. It still fits one night. | spec 221; `DATA.md:89` |

## (d) Before collection vs later

**Settle before Step 5 collection.** Rows collected under an unclear rule cannot be relabelled afterwards.
1. D1 target contract (with the `status` and `applied_memory_bytes` columns)
2. D2 status list (eviction detection; NA retries at the same size)
3. D3 column prefixes and group keys (naming only)
4. M-3 Prometheus check redefined on the export, plus the rss metric
5. M-5 per-row swap == 0 check
6. M-2 gate run before run 1
7. M-1 VPA criterion or run 3 inputs (before Step 4)
8. C-7 clamp policy: record the applied limit

**Phase 2:** grouped split and enforcing the allowlist (Z-6, Z-7, K-6), the `file_size_bytes` artefact, anon vs limit dependence (Z-10), non-anon memory and CPU in the heartbeat (Z-9), VPA history/decay semantics beyond M-1 (C-5), HPA details (C-13).

**Step 6 docs:**
- Alternatives/Risks sections (K-8)
- references and glossary (C-10–12, C-18)
- units (Z-16, C-17)
- `DATA.md:63` provenance TODO
- deviation wording (Z-19, Z-20, Z-22)
- hard-coded tunables and apt pins (Z-23, K-13)
- image contract (K-14)
- K-15
- K-16 (needed once Step 3 exists)
