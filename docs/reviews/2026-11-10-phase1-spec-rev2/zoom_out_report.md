# Stage 5 — Initial Zoom Out Report

Target: `docs/prompts/phase1.md` (revision 2), full file, checked against branch `phase1` (d25d72f, a9124d4).
Reviewers: egm-zoom-out (completed), egm-inventive-catalyst (completed).
Known stale items excluded: run 2 at 3Gi, protein counts, SELinux wording, memory saturation vs linear fit.
The orchestrator spot-checked these claims in the code: `measurement.py:191-203` (`censored=oom`), `DATA.md:63` (TODO), `cluster/lib.sh:71-93` (label=disable), `prometheus.py:22-29` (no RSS metric).

## Measurement validity

| ID | Sev | Finding | Evidence |
|---|---|---|---|
| Z-1 | 🔴 | **Only OOM rows are censored.** Rows that ended by timeout, eviction or a crash are stored as `censored=false`. Their truncated anon peak then looks like a real target value. On a timeout the wrapper catches TERM and still prints a full `CAPSTONE_MEASURE` line, so this passes the Step 5 check "uncensored rows have a wrapper line". | spec 113-114, 170, 172, 216-218; `measurement.py:191-203`; `measure.sh:59`; `test_measurement.py:121-129` |
| Z-2 | 🟡 | **The Prometheus cross-check (spec 218-219) uses the wrong metric.** Working set includes active page cache, which comes mostly from the 2.9 GB database. So it sits far above the anon peak, and the check either always fails or ends up meaning nothing. The export does not collect `container_memory_rss`. | `prometheus.py:22-29`; spec 41-42 |
| Z-3 | 🟡 | **Spec and Step 0 doc disagree on the censored value.** The Step 0 doc says the stored peak equals the limit; the spec and the code say max sampled. Under K8s group-OOM the wrapper dies, so in the cluster the value comes from the 16 MiB-step progress lines and can be far below the real kill point. Record the decided limit as the lower bound and keep the sampled value only as a diagnostic. | `step0-findings.md:130`; `measurement.py:172-179`; `measure.sh:21,68` |
| Z-4 | 🟡 | **The OOM rule cannot tell a limit-caused OOM from a node-level OOM.** `oom_kill` and `OOMKilled` also fire when the 6g agent itself runs out of memory. The wrapper already records `oom` (this cgroup hit its own limit), but `classify_attempt` ignores it. | spec 65-66, 109-112; `measure.sh:86`; `measurement.py:163-170` |
| Z-5 | 🟡 | **Warm-cache policy is not guaranteed and not recorded.** The database (2.9 GB) plus 2–3 tasks (≈4–4.5 GiB anon) is more than the 6g agent can hold. Whether the cache stays warm depends on host history and on parallelism, and parallelism is exactly what the strategies vary. A warm-up Pod with a limit below the database size cannot keep it all cached. No I/O counters are recorded. | spec 72-73, 160-161; `measure.sh:83-93`; `DATA.md:8` |
| Z-6 | 🟡 | **Leakage is only blocked for `posthoc_` columns.** CPU time, wall time, `memory.peak`, termination reason, the decided memory and the generator provenance columns are all non-prefixed and could become features. Use an allowlist instead (`pre_*` from `features.FEATURE_NAMES`). | spec 84-87, 210-218; `features.py:15` |
| Z-7 | 🟡 | **Near-duplicate inputs leak across train/test.** There are 100 byte copies with no manifest (empty provenance, so they look like real bins), and all 60 generated bins come from the same 4 roots. Contig headers carry the source bin name. The spec needs an `input_group` column and a grouped split rule. | spec 44-45, 212, 204; `DATA.md:49-54,82-85`; `make_synthetic.py:97,114,147-173` |
| Z-8 | 🟢 | The sampled anon peak is also a lower bound on uncensored rows (0.5 s sampling). The Step 0 cross-check compared two 0.5 s samplers, so it does not prove the true peak was caught. | `measure.sh:20,64-73`; `step0-findings.md:19` |
| Z-9 | 🟢 | Unreclaimable memory that is not anon (shmem, kernel) is not recorded. In the cluster, OOM rows never get a wrapper CPU value; adding `usage_usec` to the heartbeat would give one. | `measure.sh:65`; `smoke.py:139` |
| Z-10 | 🟢 | Rows are pooled across different limits, which assumes the anon peak does not depend on the limit. This is not stated or tested. | spec 222-224 |

## Spec contradictions and ambiguity

| ID | Sev | Finding | Evidence |
|---|---|---|---|
| Z-11 | 🟡 | **Who sizes an OOM retry is unclear.** NA is fixed, so it re-OOMs on every retry. The forced-OOM acceptance test (`memory=1Gi`, "retries follow the bump rule") names no strategy, and NA has no bump rule. It is also not stated whether VPA's histogram takes censored rows. | spec 172, 192, 197-198, 238-239 |
| Z-12 | 🟡 | **Failure taxonomy is incomplete.** Retries are defined only for OOM. Evicted, timeout and non-zero exit have no defined handling. The check "OOM rows are censored" holds by definition in the code, so it can never fail. | spec 172-173, 216-217 |
| Z-13 | 🟢 | NA defaults come from two places: spec 192 says "config", while the code has them in `workflow.yaml` `defaults`. `spec.py` silently falls back to 1Gi/3600 s. | `workflow.yaml:8-11`; `spec.py:220-221` |
| Z-14 | 🟢 | "Anon peak ≤ limit" (spec 217) cannot fail. Replace it with anon ≤ `memory.peak` and `memory.max` == decided limit (smoke already does this). | `smoke.py:196-198` |
| Z-15 | 🟢 | The admission check should use free Allocatable, because node-exporter already requests 32Mi on the agent. | spec 166, 199; `monitoring-values.yaml:65-72` |
| Z-16 | 🟢 | Size units are mixed: MB (spec) vs bp (code/DATA.md). | spec 44, 149-150; `make_synthetic.py:183` |

## Code deviates from the spec

| ID | Sev | Finding | Evidence |
|---|---|---|---|
| Z-17 | 🟡 | **SELinux approach conflicts with spec line 83.** The code relies on k3d's privileged nodes, which run with `label=disable`, and checks for that. It does not relabel. You listed "SELinux wording" as stale. If that covers only the wording, it is fine. If not, this conflicts with "no label=disable in the cluster path" and with the acceptance criterion "without any SELinux bypass". | `cluster/lib.sh:71-93`; `check-requirements.sh:106`; spec 83, 135-139, 233-234 |
| Z-18 | 🟡 | The Step 0 leftover "bin provenance TODO" is not done, and every input is derived from these 4 bins. | `DATA.md:63`; spec 92-93 |
| Z-19 | 🟢 | Image import uses `docker save \| ctr import`, a third route the spec does not name. The recorded value is the containerd image ID, not a registry digest. | `build-workload.sh:7-9,48`; `image_record.py:48-49` |
| Z-20 | 🟢 | `for_each` is `{volume, glob}`, not `<glob>`. The `inputs` volume also contains the database directory, so a broad glob can pick up non-bin files. | `spec.py:289-297`; `workflow.yaml:17-19` |
| Z-21 | 🟢 | The wrapper prints `CAPSTONE_PEAK` progress lines as well as the one final line, and censored anon can be `wrapper_progress` or null. The spec and the "no nulls" check should name this. | `measure.sh:68-71`; `measurement.py:176-179` |
| Z-22 | 🟢 | The generator subsamples to a target bp, not a contig fraction, and big merges duplicate contigs. Synthetic `file_size_bytes` is skewed by 80-column lines and longer headers. | `make_synthetic.py:37,105-116,159-163` |
| Z-23 | 🟢 | Some tunables are hard-coded in `src/` (0.5 s, 16 MiB, init container 100m/32Mi, 1Gi/3600 s). The `apt-get` packages are unpinned. | `measurement.py:41-42,60`; `spec.py:220-221`; `Dockerfile:25-27` |

## Overall
Steps 0–2 match the spec on structure: the run record, labels, injected wrapper, uid-scoped export, smoke fix, spec loader, pre-run-only features and the deterministic generator. The risk is concentrated in the **target contract**: what counts as censored, what value a censored row holds, which metric validates the target, and which columns may become features or cross a train/test split. Settle these before Step 5 fixes the dataset schema. Rows collected under an unclear rule cannot be relabelled afterwards.
