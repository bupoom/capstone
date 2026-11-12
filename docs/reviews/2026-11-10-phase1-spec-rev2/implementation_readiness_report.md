# Stage 9 — Implementation Readiness Report

Target: `docs/prompts/phase1.md` (rev 2), DetailedRange lines 89-271. Code: branch `phase1` (d25d72f, a9124d4).
Reviewers: egm-implementation-readiness (completed), egm-codebase-details (completed), egm-style (completed). One round. Nothing was edited (read-only).
**Verdict:** Steps 1-2 mostly match the spec. **Steps 3-5 are not ready to implement**: the implementer would have to make design decisions in at least five places.
The orchestrator checked these claims in the code: `spec.py:339-349` (task ids keep `_`/uppercase), `workflow.yaml:31` (`for_each` is a mapping), `cluster/kube_units.py` exists outside the package.

The codebase-details reviewer rated I-11 and I-12 as Blockers. They are listed here as Major, because the code is right and only the spec text is stale; Stage 8 reached the same view (Z-19, Z-20).

## 🔴 Blocker

| ID | Lines | Finding | Raised by | Fix |
|---|---|---|---|---|
| I-1 | 195-200, 223, 240-241 | **The VPA acceptance criterion ("more than 2 tasks in a round") cannot be met.** VPA uses one global P90: on the copy bins, ≈2074 × 1.15 = 2385 MiB, so only 2 Pods fit. Line 199-200 describes per-input sizing. Run 3 inherits the same problem. | readiness, style (also Stage 8 M-1) | (a) run the VPA demo on small inputs (e.g. `generated_bins/default/syn_00[0-8].fa`, which gives ≈1656 MiB and 3 Pods); or (b) change the criterion to "decided memory < NA memory after `min_samples`"; or (c) keep one histogram per size class and document it as a deviation. |
| I-2 | 166-168, 172-173, 197-198 | **The admission check contradicts itself.** If oversized decisions are clamped, nothing is ever unschedulable. Lowering memory causes OOMs the strategy did not choose, which contradicts line 65. The spec does not say whether an over-full round shrinks the sizes or defers tasks. The OOM bump can go above Allocatable. | readiness, style, codebase (M9) | Task over **free** Allocatable → `unschedulable`, no Pod. If the round is too full, defer the tail in plan order and never shrink a size. A bump above Allocatable → `failed (bump_exceeds_allocatable)`. Free = Allocatable − requests of the non-terminal Pods on the agent (node-exporter 32Mi, warm-up Pod). |
| I-3 | 160-161, 214-215 | **`workflow.yaml` has no workload-agnostic hook for warm-up or post-hoc outputs.** `spec.py` rejects unknown keys, and the core must not say "checkm2". `cat > /dev/null` fails on the `/database` directory. A warm-up Pod with a limit below the DB size evicts its own cache. The `CHECKM2_REPORT\t` lines (`process_one_bin.sh:47`) cannot be parsed generically. | readiness, codebase | Add optional `warmup: {volumes: [database]}` (command `find <mount> -type f -exec cat {} + >/dev/null`, limit ≥ DB + 256Mi, record `{duration_s, bytes, pod_uid, status}`). Add `posthoc: posthoc.py` with `parse(log) -> dict`, mirroring `features:`. |
| I-4 | 170, 173, 192-199, 236-239 | **The spec never says where engine and strategy settings live.** `max_attempts`, NA cpu/memory/p and VPA half-life/margin/`min_samples`/cap are "from config", but they are not in `cluster.env`, the workflow schema rejects them, and the CLI has no flags. `min_samples` has no default. The forced-OOM test (`memory=1Gi`) cannot be passed in and names no strategy: NA never bumps, and VPA starts from the NA defaults. | readiness, codebase (M7, M8), style (M8, M11) | Use one source: `config/strategies.yaml` + `--param k=v` / `PARAMS=`, recorded in `run.json`. State that the workflow `defaults.resources` = NA baseline = VPA cold start. `min_samples` default 5. Rewrite the test as `STRATEGY=vpa PARAMS="initial_memory=1Gi"`, or make the bump engine-level. |

## 🟡 Major — Step 3-5 readiness

| ID | Lines | Finding | Evidence | Fix |
|---|---|---|---|---|
| I-5 | 164-176, 210-215 | **No data contract between Step 3 and Step 5.** `RoundPlan`/`RoundContext`/`TaskResult` have no fields. The memory unit is not given. The spec never names `attempts.jsonl`, the decision-log file or where latency is stored. It does not say when sha256/features are computed. Who chooses task order is not said, and `expand` sorts lexicographically (`bin_synth_1,10,100…`), which changes the round pairing assumed in Step 0. | `runrecord.py:182-191`; `measurement.py:124-147`; `spec.py:365-404` | Define the dataclasses. Name `attempts.jsonl`, `decisions.jsonl` (round, task, attempt, cpu, memory_bytes, reason, latency_ms) and `tasks.jsonl` (path, sha256, features computed at run start) as the inputs of `make dataset`. Map each dataset column to its source field. |
| I-6 | 169 | **Pod names.** A task id like `assess-bin_synth_1` is not a valid DNS-1123 name. `smoke.py:pod_manifest` is hard-wired to the smoke case and cannot be reused as is. | `spec.py:339-349`; `smoke.py:76-100` | Name scheme `<run-id>-<sha(task)[:10]>-a<n>`; keep the raw id only in a label. Add a new generic Pod-builder module (volumes → hostPath `readOnly` / emptyDir, `imagePullPolicy: Never`, container name). Save logs before deleting Pods. Reuse `inject_wrapper`, `pod_labels` and the `kube.*` helpers. |
| I-7 | 163, 170-173 | **Statuses other than success/OOM are undefined.** Timeout, non-OOM failure, eviction and unschedulable have no rule. Dependents of a failed task never become ready, so "until the queue is empty" never ends. `kube.wait_for_terminal` uses one deadline per round. Eviction shows only in `pod.status.reason`, which `container_termination` does not read. "max_attempts" could mean total attempts or retries. | `measurement.py:191-196`; `kube.py:47-117`; `k3d-config.yaml:46` | Statuses `succeeded/oom/timeout/evicted/failed/unschedulable/skipped_upstream_failed`. Retry only `oom`. `activeDeadlineSeconds` = the timeout. Read the pod-level reason. Loop ends when nothing is ready or running. `max_attempts` = total attempts. |
| I-8 | 177-178 | **CLI contract is missing.** A bare `python -m scaler run` lacks the `lib.sh` env vars, so `host_spec` silently becomes null. The `--input` glob is relative to the `for_each` volume and replaces every fan-out glob. The INPUT values for the collection runs are not given. | `host_spec.py:93`; `runrecord.py:102-107`; `spec.py:365-383` | `make run` → `cluster/run.sh`, which sources `lib.sh`. The CLI fails hard without the env vars. Give the exact INPUT values and quote them. |
| I-9 | (166, 197) | `parse_memory` lives in `cluster/kube_units.py`, outside `src/scaler/`. Admission and the VPA math need it inside the package. | `pyproject.toml:33` | Move it to `src/scaler/units.py`. |
| I-10 | 195-198 | VPA details are missing: `min_samples` default, histogram buckets, decay time base (24 h does nothing in a 3.5 h run), parallelism cap, whether censored rows go into the histogram, and what `prev` is (the attempt limit or the target). | — | Give defaults. Censored rows are excluded. On OOM, the bump applies to that task's next attempt only. |

## 🟡 Major — Steps 1-2: code vs spec text

| ID | Lines | Finding | Evidence |
|---|---|---|---|
| I-11 | 131 | The spec says `for_each: <glob>`. The code requires `{volume, glob}`; the glob is relative and must not contain `..`. | `spec.py:289-297`; `workflow.yaml:31` |
| I-12 | 97-98, 101, 140-141 | Import is `docker save \| ctr -n k8s.io images import`, not `k3d image import --nodes` or a registry. Identity = image ID, not a registry digest. The record is `runs/images/<name>.json`. | `build-workload.sh:7-9,48`; `image_record.py:41-50` |
| I-13 | 92-93 | The bin provenance TODO is still open. | `DATA.md:63` |
| I-14 | 105-108, 113 | The JSON keys are not listed. `CAPSTONE_PEAK` progress lines and `anon_peak_source` are not described. The censored value can be up to 16 MiB below the sampled max. The whole-container kill is done by the kernel (`memory.oom.group`), not the kubelet. The init container writes the script with `printf`; it does not copy a file. | `measure.sh:12-21,68-71,96`; `measurement.py:62-73,172-179` |
| I-15 | 147-153 | The generator differs from the spec: `merge` shuffles and repeats contigs, the `set` subcommand is undocumented, the manifest `fraction` = bp fraction while CLI `--fraction` = contig fraction, and there are extra manifest columns. The join key into the dataset is unspecified. | `make_synthetic.py:89,100-116,163,207` |

## 🟡 Major — measurement validity

| ID | Lines | Finding | Fix |
|---|---|---|---|
| I-16 | 109-114, 217 | **The OOM cause is not separated, and censoring covers only OOM.** `oom_kill` also counts kills by an ancestor-level OOM. The wrapper's `oom` field is ignored. Timeouts, evictions and failures are uncensored, but their peaks are truncated. *Stage 8 disputes the ancestor-OOM case: a Guaranteed limit ≤ Allocatable < the kubepods limit. The 6g agent cgroup also holds k3s/containerd, so a rare agent-level OOM is still possible. Treat it as low likelihood; eviction (I-7) is the main risk.* | Add `target_valid = (status == succeeded)`. Store the applied limit as the censor bound. Optionally add `oom_cause`. |
| I-17 | 72-73, 160-161, 228 | **Warm cache cannot hold during a run.** The per-Pod cache headroom under NA is ≈0.5 GiB. Node total > kubepods. Eviction depends on strategy, which biases CPU and wall time. | Record `io.stat` rbytes / `pgmajfault` / `workingset_refault_file`. Document "warm only at run start". |
| I-18 | 67, 216-219 | **Swap and non-anon memory are ignored.** With 8 GiB zram, swapped anon disappears from `anon`. The dataset has no swap check. shmem/kernel memory is not in the target. "anon ≤ limit" is vacuous. | Add a dataset check `swap_peak_bytes ∈ {0, null}`. Sample shmem + kernel. Replace the vacuous check with `anon ≤ memory.peak`. |
| I-19 | 218-219 | **The Prometheus check is undefined and depends on retention** (emptyDir, 24 h). | Run it on `metrics/container_memory_working_set_bytes.parquet`. Rule: `ws_max ≥ 0.9 × anon` and `≤ limit` for rows with wall > 30 s. (Stage 8 also suggests adding `container_memory_rss`.) |
| I-20 | 85-87, 212-218 | **No feature list or split key.** "No `posthoc_` listed as a feature" has nothing to check against. Decided memory caps censored peaks, so it leaks the target. | Write `dataset.json` {feature_columns, target, censor, nullable}. Add `input_group`. Mark ids and decided resources as non-features. |

## 🟢 Nit
- Define the dataset columns: host-spec id, units (bytes vs MiB), `throttled_ratio` = nr_throttled/nr_periods, wall-time source, separator for `RUNS=`, merged output path, "row count == attempts launched" (Pods created vs recorded). (style M10/M12; codebase M13; readiness)
- Dataset scope in the acceptance criteria: "those runs" is unclear, and there is no criterion that the first collection was done. (style M12)
- There is no file boundary or test-to-assertion map for Steps 3-6. (readiness M10)
- The cut order (258-259) does not remove the matching acceptance criteria. (style N7)
- "OOM rows are censored" always passes by construction. (codebase N9)
- k3d is not pinned (only `MIN_K3D_VERSION`). (codebase N6)
- The `measure.sh:30` comment says sampling "does not fork", but `sleep` forks. (codebase N10)
- The Prometheus CPU fallback blocks the barrier ≈90 s per OOM Pod; fill it from the export at run end. (readiness)
- HPA `current` is undefined under a barrier. Strategy registry names `na`/`vpa`. Ctrl-C/abort behaviour. Spell out the O1 test inline. "Fail loudly" is vague. `attempt` is used before it is defined. (readiness, style)
