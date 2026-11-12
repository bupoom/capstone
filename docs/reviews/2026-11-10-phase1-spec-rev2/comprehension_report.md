# Stage 6 — Comprehension Test Report

Target: `docs/prompts/phase1.md` (revision 2). FeatureRange 1-88, DetailedRange 89-271.
Reviewer: egm-comprehension (completed). It read the document only, no other files. Known stale items excluded.

### Paraphrase: feature range (lines 1-88), what this proposes
Phase 1 builds a working system and its first trustworthy dataset in time for a progress report due 2026-11-24. The system is one program with its own DAG engine. It creates Kubernetes Pods directly, without Argo, on a small k3d cluster that has one tainted 6g "agent" node for the work. It runs a real workload, CheckM2 in `--lowmem` mode, on genome "bins" and records how much memory and CPU each task really used. The aim is to train and compare autoscaling strategies (VPA-like, HPA-like, Predictive) against a fixed baseline. A preliminary experiment (Step 0) found three things:
- Memory use grows with input size.
- The usual cgroup metric `memory.peak` is not useful here, because page cache always fills it. The sizing target is "anon peak" instead.
- Only 4 distinct real inputs exist, so synthetic inputs are needed.

Fixed rules: requests == limits; 1 CPU per task; strategies size memory only; the database is mounted from the host and pre-warmed into page cache; no SELinux bypass; model features must be computable before the task runs.

### Paraphrase: detailed range (lines 89-271), how it works per the document
- **Step 1 (measurement):**
  - Each run gets a run directory and a metadata record.
  - An injected init container provides a shell wrapper that runs the workload command. Every 0.5 s the wrapper samples `anon` from `memory.stat`. At the end it prints one JSON line: the anon max, `memory.peak`, the OOM counters and the CPU stats.
  - An attempt is OOM if the cgroup's `oom_kill` > 0 or Kubernetes reports `OOMKilled`.
  - OOM rows are censored, with the sampled max as a lower bound.
  - Prometheus metrics are exported per run.
- **Step 2 (workload):**
  - A workload is a directory: Dockerfile, `workflow.yaml`, optional `features.py`, tools.
  - Data is mounted into the agent through `hostPath`, with an SELinux label check.
  - The image is built and imported into the agent only.
  - `features.py` computes FASTA-level features.
  - A deterministic generator creates about 60 synthetic bins by subsampling and merging contigs.
- **Step 3 (engine loop):** pick ready tasks → ask the strategy for a plan → admission-check against Allocatable → create Pods → wait until all are terminal → record a result per attempt → re-queue OOMs up to `max_attempts` → feed the results back to the strategy.
- **Step 4 (strategies):**
  - Implement NA (fixed 1 CPU / 2560Mi / parallelism 2).
  - Implement VPA-analog: P90 of a decaying histogram of anon peaks + 15% margin, with a VPA-style OOM bump.
  - HPA-analog and Predictive are defined in docs only.
- **Steps 5-6:** build a per-attempt dataset with automatic checks, do three collection runs, write the docs.

Both ranges can be paraphrased, so neither range has a structural Blocker.

---

## Findings

| # | Sev | Lines | Finding |
|---|---|---|---|
| C-1 | 🔴 | 109-114, 216-218 | **`anon_peak` is undefined for OOM rows that have no wrapper line.** Line 111 says the wrapper line may be missing, and then no "max sampled anon" exists. Yet line 113 sets anon_peak = max sampled, and line 217 requires "anon peak ≤ limit" and "no nulls except documented ones". The fallback (line 112) covers CPU only, not memory, and the fallback "flag" is not among the dataset columns (211-215). The forced-OOM acceptance test (238) exercises exactly this case. |
| C-2 | 🟡 | 46-47 vs 110-111 | **Who-kills-what on OOM reads as contradictory.** Step 0 says DIAMOND was killed and the wrapper survived; Step 1 says the "kubelet" may kill the whole container. It is not said which signal (`oom_kill` vs `OOMKilled`) is expected in which case. The JSON's `oom` field is recorded but ignored, and no reason is given. |
| C-3 | 🟡 | 30, 39-42, 67, 104-106 | **"Anon peak" is not pinned down.** It does not say whose cgroup (container or Pod) or whether shmem/kernel memory are deliberately excluded. 0.5 s sampling makes even uncensored peaks lower bounds, yet only OOM rows are called "lower bounds". |
| C-4 | 🟡 | 113-114, 167-173, 217 | **Censoring beyond OOM is undefined.** Timeout, non-OOM non-zero exit, a missing wrapper line for other reasons, and `failed` after `max_attempts` have no defined meaning. "Uncensored rows have a wrapper line" implies every row without a wrapper line is censored, which contradicts "censored = OOM only". |
| C-5 | 🟡 | 195-198 | **VPA histogram inputs and history scope are ambiguous.** It is not said whether censored rows go in, whether history is per-run or carried across runs, or whether decay uses wall-clock time (a 24 h half-life does almost nothing in a 3.5 h run). |
| C-6 | 🟡 | 172, 192, 238-239 | **NA retry vs. the forced-OOM test.** "The strategy decides the new size", but NA is fixed. The test expects "retries follow the bump rule", which is defined only for VPA. No strategy is named, and it is not said how `memory=1Gi` is passed. |
| C-7 | 🟡 | 166-168 | **"Clamp" is ambiguous.** It could reduce memory, which would cause OOMs the strategy did not decide and break line 65, or reduce parallelism. It is not said whether "decided memory" is recorded before or after the clamp. |
| C-8 | 🟡 | 85-87, 143-146, 188, 204-205, 212-218 | **Model-feature list is undefined.** It is not said where the list lives. Provenance, sha256, attempt number and previous-attempt outcomes are not classified. "Predicted protein count" looks post-hoc (same as `Total_Coding_Sequences`?). The doc does not state that it is allowed only when a pre-run Prodigal step computes it. |
| C-9 | 🟡 | 218-219 | **Prometheus "consistent with the wrapper" is undefined.** Which wrapper value, what tolerance? Working set includes page cache, so it likely sits near the limit. The "proposal's KPI" is never stated. |
| C-10 | 🟡 | 13-15, 41, 60, 196, 219, 224 | **"The proposal" is used as an authority with no path or summary.** |
| C-11 | 🟡 | 10, 71, 92, 95, 118-119, 158, 180, 209, 235, 253 | **O#/F# IDs carry requirements the reader cannot see** (O1, O5, O9, O10, O19, O3/F7, F1-F15). O6 is used for two different things. |
| C-12 | 🟡 | 28-44+ | **"Bin" is never defined**; neither is completeness/contamination. |
| C-13 | 🟢 | 202-203 | HPA-analog: "running slot", `current` and "tolerance 0.1" are undefined. |
| C-14 | 🟢 | 28, 41-42, 72-73, 160 | It is not explained why a warm cache still charges each Pod's cgroup, and eviction later in a run is not discussed. |
| C-15 | 🟢 | 131, 177-178, 236 | `for_each` glob vs CLI `--input` glob: which one wins? |
| C-16 | 🟢 | 172, 193-197, 213 | `min_samples` has no default; the throttled-ratio formula is missing; `started_at` could be the init container or the workload container. |
| C-17 | 🟢 | 37 | "5600m" means milli in Kubernetes notation; use Mi. |
| C-18 | 🟢 | 8-9, 53, 108, 169, 214 | Phase 0 terms (host-spec id, smoke test, `pod_manifest`, scratchpad `step0/`) are assumed known. |
| C-19 | 🟢 | 115-117 | The run-id filter needs kube-state-metrics' label allowlist. The doc does not mention this prerequisite. |

## Summary
One Blocker (C-1). Most Majors fall on the measurement rules: anon definition (C-3), OOM paths (C-2, C-6), censoring scope and use (C-4, C-5), pre-run vs post-hoc features (C-8), the Prometheus check (C-9) and clamp (C-7). The rest are references to material outside the document (C-10 to C-12).
