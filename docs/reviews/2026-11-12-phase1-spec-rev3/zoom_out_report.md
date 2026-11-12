# Goldfish Review Report: Stage 5 (Initial Zoom Out)

**Target:** `docs/prompts/phase1.md`, revision 3 (lines 1-529). Unless a file is named, line numbers refer to rev 3.
**Baseline:**
- `docs/reviews/2026-11-10-phase1-spec-rev2/`
- `docs/methodology/step0-findings.md`
- the code on branch `phase1` (commit 4b927a6)

**Mode:** REVIEW. This was a read-only review: no repository file other than this report was created or changed.

## Reviewer Status

| Reviewer | Status |
| --- | --- |
| `egm-zoom-out` (persona `agents/zoom_out.md`, standard `zoom-out-standard.md`) | completed |
| `egm-inventive-catalyst` (persona `agents/inventive_catalyst.md`) | completed |

Both reviewers read every file in the baseline that they needed. Neither reviewer raised the two owner decisions: (a) SELinux handling through k3d privileged nodes, and (b) the VPA criterion "decided memory below NA after min_samples".

**Severity note.** The inventive-catalyst persona can only report Major or Nit. It marked three Majors as "Blocker candidates" because they must be settled before Step 3 code is written. I raised two of them to Blocker because the zoom-out reviewer found the same gap. I kept the third (Z-3) at Major because the two reviewers disagree on its severity.

## Summary

- **Severity counts:** 🔴 2 · 🟡 6 · 🟢 18.
- **Rev 2 blockers:** rev 3 resolves A1-A5. A6 and A12 are only partly resolved. A7-A11, A13 and A14 are resolved, with the caveats in the table below.
- **Owner question (3), "Can Step 3 be built without design decisions?"** Not yet. Two decisions are still open: how `--param` keys are resolved (Z-1), and what happens to a Pod that never becomes terminal (Z-2). Z-3 and Z-4 are smaller open choices in the same contract.

## Per-item verdict: rev 2 action items A1-A14

| Item | Verdict | Rev 3 lines | Notes and evidence |
|---|---|---|---|
| A1 | Resolved | 393-404, 410, 487-489 | Uses option (b). "3 small tasks" moved to Predictive. The P90 estimate leaves out bucket rounding (Z-11), but the result stays below NA's 2560 MiB. |
| A2 | Resolved in the spec; code pending | 115-181 | `classify_attempt` still has 3 statuses and no censor bound (`src/scaler/measurement.py:126,191-205`). This is listed as a Step 3 follow-up (219-221), so the spec and code are consistent for now. Gaps: Z-20, Z-21. |
| A3 | Resolved, one gap | 132-146, 275, 361-364, 482-486 | Pods that never become terminal have no status (Z-2). |
| A4 | Resolved, with gaps | 349-356 | The warm-up Pod is counted in one place and not in the other (Z-9). Two components decide fit (Z-3). `unschedulable` is judged against a value that changes (Z-22). |
| A5 | Resolved in the spec | 296-308 | `spec.py:198-199` still rejects `warmup`/`posthoc`, which is expected Step 3 work. Warm-up Pod details are open (Z-18). |
| A6 | Partly resolved | 269-294 | The parameter namespace and override keys conflict with "unknown key is an error" (Z-1). |
| A7 | Resolved; `input_group` is weak | 148-163, 431 | Z-7. |
| A8 | Resolved, one conflict | 216, 432-437 | `container_memory_rss` is not yet in `EXPORT_METRICS` (`src/scaler/prometheus.py:22-29`). This is a listed follow-up. The "series for every uid" rule conflicts with the allowed nulls (Z-13). |
| A9 | Resolved | 440-447 | `syn_05*.fa` matches the 10 largest bins (`workloads/checkm2/DATA.md:147-156`). The sampler start time is a problem (Z-17). |
| A10 | Resolved | 88-93, 213-215 | — |
| A11 | Resolved | 424-430 | The re-derivation needs raw fields that are not stored (Z-4). |
| A12 | Mostly resolved | 310-377 | Open: Z-1, Z-2, Z-3, Z-4, Z-14, Z-18, Z-19. |
| A13 | Resolved | 188-264 | Matches the code: `src/scaler/measure.sh:96`, `src/scaler/measurement.py:36-82`, `cluster/lib.sh:76-93`, `cluster/build-workload.sh:37-48`, `workloads/checkm2/tools/make_synthetic.py:147-173`, `src/scaler/spec.py:128-136`. |
| A14 | Resolved | 125-127 | `step0-findings.md:130-133` now says target null, bound = applied limit. Z-21 is a wording point. |

## Prioritized Findings

### 🔴 Blocker

#### Z-1 `--param` key resolution is undefined, and the spec's own override keys break the "unknown key is an error" rule
- **Reviewer lens:** `egm-zoom-out` (M1), `egm-inventive-catalyst` (#1)
- **Affected scope:** 269-294, 371-374, 453-455, 482-486
- **Discrepancy:**
  - The YAML has sections: `engine.*`, `na.*`, `vpa.*`, `checks.*` (273-290).
  - Every place the spec uses parameters, it writes flat keys: `max_attempts=1`, `memory=3Gi`, `initial_memory=1Gi` (453-455, 482-486).
  - `cpu`, `memory` and `initial_memory` (293-294) are not keys in the YAML, yet line 271 says unknown keys are errors. A strict checker would reject the forced-OOM and run-2 commands.
  - The spec does not say:
    - how a flat key finds its section;
    - what happens to a key of the strategy that was not selected (`initial_memory` with `STRATEGY=na`);
    - how the nested `checks.prom_rss_tolerance` can be overridden, given that `make dataset` takes no PARAMS.
  - The snapshot key `config.engine` (272) collides with the existing `config` entry, which holds the env-file snapshot (`src/scaler/runrecord.py:154-170`).
- **Recommendation:**
  - Add `na.cpu`, `na.memory` and `vpa.initial_memory` to the YAML with default `null` (meaning "use the resolved resources").
  - State the lookup rule. Either accept dotted keys only, or look a bare key up in `engine` and then in the selected strategy's section.
  - Reject keys that belong to the strategy that was not selected.
  - Flatten the tolerance into `checks.prom_rss_tolerance_abs` and `checks.prom_rss_tolerance_rel`, and say that `make dataset` reads `checks.*` from the run's snapshot.
  - Rename the snapshot key, for example to `engine_config`.

#### Z-2 A Pod that never becomes terminal has no outcome; the barrier deadline has no defined action
- **Reviewer lens:** `egm-zoom-out` (M4), `egm-inventive-catalyst` (#3)
- **Affected scope:** 132-146, 338, 358-359
- **Discrepancy:**
  - The barrier deadline is "largest task timeout + grace" (358-359), but the spec does not say what happens when it expires.
  - `kube.wait_for_terminal` returns the Pods that did not finish and leaves the decision to the caller (`src/scaler/kube.py:47-89`).
  - Under `imagePullPolicy: Never` (338), a missing image gives `ErrImageNeverPull`. The Pod stays Pending until `activeDeadlineSeconds` fires, possibly after 1800 s or not at all, and the attempt is recorded as `timeout`. The table says image errors are `failed` (141).
  - A Pod the scheduler rejects never finishes.
- **Recommendation:** add a precedence row and a failure reason:
  - During the watch, end the attempt as `failed` (`error`) when the container is waiting with `ErrImageNeverPull`, `CreateContainerConfigError` or `CreateContainerError`, or when the Pod has `PodScheduled=False/Unschedulable` for longer than a configured grace period.
  - At the barrier deadline, save the status and log of every non-terminal Pod, delete it, record it `failed` with `failure_reason = barrier_timeout`, and either abort the run or continue (state which).
  - Optionally, before round 1, check that the image in `runs/images/<image>.json` is present on the agent.

### 🟡 Major

#### Z-3 The strategy and the engine both decide how many tasks fit
- **Reviewer lens:** `egm-inventive-catalyst` (#2, Blocker candidate), `egm-zoom-out` (Z3, Nit)
- **Affected scope:** 317, 349-356, 402-403, 488-489
- **Discrepancy:**
  - VPA computes "as many as fit in free Allocatable at the decided size" (402). The engine then repeats the fit check with defer and unschedulable (349-356). One capacity rule is implemented in two places.
  - When a round mixes sizes (a bumped retry next to cold-start tasks), "the decided size" has no single meaning.
  - The spec does not say:
    - whether `plan_round` returns decisions for all ready tasks or only the ones to launch;
    - what happens to decisions beyond `parallelism`;
    - whether `parallelism` is a cap or a target.
  - The acceptance wording at 488-489 leaves out the caps at 403.
- **Recommendation:**
  - Make engine admission the only authority on fit. The strategy returns sizes for all ready tasks in launch order, plus `parallelism` as an upper cap (NA: 2; VPA: `max_parallelism` and free CPU). Decisions beyond the cap are logged as `deferred`.
  - Reword the acceptance criterion as "launched per round = the number admission could fit, capped by `max_parallelism`".
  - The zoom-out reviewer's simpler variant: drop `parallelism`, so the strategy returns only the decisions to launch and the engine admits or defers.

#### Z-4 `attempts.jsonl` / `TaskResult` do not store the raw fields that the `diag_*` columns and the re-derivation check need
- **Reviewer lens:** `egm-zoom-out` (M2)
- **Affected scope:** 152-154, 172, 318-329, 424-427
- **Discrepancy:**
  - `TaskResult` is defined as "the `AttemptOutcome` fields" plus ids and timestamps. `AttemptOutcome` (`src/scaler/measurement.py:125-142`) has no `memory_max`, `wall_ns`, `user_usec`/`system_usec`, I/O counters or Pod-level `status.reason`.
  - `kube.container_termination` does not read the Pod-level reason (`src/scaler/kube.py:98-117`).
  - Step 5 needs `diag_memory_max` (427) and `diag_pod_reason` (425), and the re-derivation check depends on them.
  - Features are stored twice, in `tasks.jsonl` and in `TaskResult.features` (319, 323), and the spec does not say which one `make dataset` uses.
  - The spec does not say when the "Prometheus maxima" are computed.
- **Recommendation:**
  - Each `attempts.jsonl` record stores the raw wrapper final dict, the progress maximum, the container termination (reason, exit code), the Pod `status.phase`/`status.reason`, and the `AttemptOutcome`. This is the pattern already used in `cluster/smoke.py:164`. `make dataset` flattens and re-derives from these records.
  - Take features from `tasks.jsonl` only.
  - Compute the Prometheus maxima in `make dataset` from `metrics/*.parquet`.
  - Share the observe → classify → `add_attempt` code with `cluster/smoke.py:126-166`.

#### Z-5 `evicted` is a valid row status, but any eviction makes `make dataset` fail
- **Reviewer lens:** `egm-inventive-catalyst` (#4)
- **Affected scope:** 139, 170-177, 438, 445-447
- **Discrepancy:**
  - The contract defines `evicted` rows and their allowed nulls.
  - Line 438 fails the build on any `Evicted` event or `MemoryPressure=True`. So no passing dataset can contain an `evicted` row, and one late eviction discards a 3.5 h collection run.
- **Recommendation:**
  - Separate integrity checks, which still fail the build, from environment checks, which flag the affected rounds (for example with `diag_round_memory_pressure`) and pass with a warning.
  - Keep the strict no-eviction rule as an explicit gate-run pass criterion (445).
  - Cost: Phase 2 must filter on the flag.

#### Z-6 Line 81 says agent-level OOM is "detected (Step 3)", but nothing detects it, and it would be recorded as a task `oom`
- **Reviewer lens:** `egm-inventive-catalyst` (#5)
- **Affected scope:** 79-82, 138, 328-329; rev 2 `consolidated_review_report.md:88`
- **Discrepancy:**
  - `events.jsonl` records only MemoryPressure and Evicted.
  - When the agent node container's cgroup (shared with k3s and containerd) hits 6g, the kernel can kill DIAMOND. The row then shows `OOMKilled` / `oom_kill > 0`, so it becomes a censored `oom` with bound = applied limit (for example "need ≥ 2560 MiB" for a task of about 1400 MiB), and VPA bumps the next attempt.
- **Recommendation:**
  - Read the agent node container's `memory.events.local` from the host (no sudo) at run start and end, and in `agent-memstat.sh`. Flag the run if `oom` or `oom_kill` increased.
  - Optionally flag `oom` rows whose sampled anon is far below the limit (`diag_oom_suspect_node`), and do not use them as censor bounds.
  - Otherwise, change line 81 so it does not claim detection.

#### Z-7 `input_group` does not prevent leakage as defined, and adds workload knowledge and a hook for a split that is enforced only in Phase 2
- **Reviewer lens:** `egm-zoom-out` (M3), `egm-inventive-catalyst` (#17, #18)
- **Affected scope:** 154, 160-163, 178-179
- **Discrepancy:**
  - 43 of the 60 generated bins are merges, mostly of all 4 real bins; 17 are single-bin subsamples (`workloads/checkm2/DATA.md:82-85,114-156`). A merge with group `a;b;c;d` and a subsample with group `a` share contigs but fall into different groups, so a grouped split by this key still leaks.
  - Matching copy bins "by sha256" requires `features.py` to embed the hashes of the real bins.
  - Reading a `manifest.csv` next to the input relies on a convention of the CheckM2 tool (`make_synthetic.py:38`). That goes against the workload-agnostic rule (102-103).
- **Recommendation:** pick one of these.
  - (a) Cut `input_group` and `diag_manifest_*` from Phase 1. Keep `input_sha256` and record the manifest path in `run.json`. Phase 2 joins on the manifest `sha256` column (`make_synthetic.py:39-40`) and applies a root-overlap rule.
  - (b) Keep them, but rename the column "derivation group", keep `diag_manifest_source_bins`, and make the manifest lookup a generic, documented rule.

#### Z-8 Step 3 has three days, and the cut order does not cover its optional parts
- **Reviewer lens:** `egm-zoom-out` (Z1)
- **Affected scope:** 213-221, 266-377, 513-516, 523
- **Discrepancy:** Step 3 (13-15 Nov) now contains:
  - the engine, admission, retries and skip propagation;
  - the config loader and two hooks;
  - the warm-up Pod and the Pod builder;
  - the CLI and `run.sh`;
  - the event watch;
  - four Step 1 follow-ups.

  The cut order drops the VPA implementation (deadline item 3, line 23) before any of the optional items.
- **Recommendation:** list these before "VPA becomes definition only", in this order:
  1. `input_group`/`diag_manifest_*` (Z-7)
  2. the `RUNS=` merge (417)
  3. the `posthoc:` hook (logs are saved, so it can be parsed later)
  4. the CPU governor and loadavg capture (217-218)
  5. possibly the warm-up Pod (it does not affect the anon target, line 93; `step0-findings.md:142-143`)

### 🟢 Nit

#### Z-9 The warm-up Pod is counted in one place and not counted in another
- **Reviewer lens:** zoom-out (N1)
- **Affected scope:** 305 vs 350
- **Recommendation:** remove "a running warm-up Pod" from line 350.

#### Z-10 "`pre_*` never null" conflicts with the feature code
- **Reviewer lens:** both (N2, #10)
- **Affected scope:** 180
- **Evidence:** `workloads/checkm2/features.py:64` returns `gc_content = None` when a file has no ACGT bases.
- **Recommendation:** treat a null feature value as a feature error that aborts the run at start, or have `features.py` raise.

#### Z-11 VPA formula details are open
- **Reviewer lens:** both (N3, #15)
- **Affected scope:** 393-404
- **Open points:**
  - Whether the percentile returns the lower or the upper edge of the bucket. Real VPA returns the upper edge, which gives about 2467-2504 MiB instead of 2385 MiB. Parallelism is still 2.
  - Lines 395 and 396 both implement the decay and "defer" it.
  - Whether a retry after `min_samples` uses `max(bump, histogram target)` or the bump alone.
- **Recommendation:** state all three choices and correct the expected value at 404.

#### Z-12 `OUT` collides with an existing Makefile variable
- **Reviewer lens:** both (N4, #11)
- **Affected scope:** 417
- **Evidence:** `Makefile:12` sets `OUT ?= runs/host-spec.json`, so a `RUNS=` merge without `OUT` would write to `runs/datasets/runs/host-spec.json.parquet`.
- **Recommendation:** use a different variable name, for example `DATASET=`.

#### Z-13 Gaps in the allowed-null list and the check scope
- **Reviewer lens:** both (N5, #6)
- **Affected scope:** 165-181, 424, 433-434
- **Gaps:**
  - Non-fan-out tasks (the dummy workload) have no `input_path`, `input_sha256` or `input_group`.
  - `unschedulable` and `skipped_upstream_failed` rows cannot be re-derived from raw signals. Check them against `decisions.jsonl` instead.
  - Pods with a `pod_uid` but no started `task` container have no Prometheus series, yet line 433 requires one for every uid. Require series only for rows with `started_at` set and a short minimum lifetime.

#### Z-14 Field names differ between `decisions.jsonl` and `Decision`
- **Reviewer lens:** both (N6, #19)
- **Affected scope:** 316, 324
- **Discrepancy:** `decisions.jsonl` uses `task` and `cpu`; `Decision` uses `task_id` and `cpu_millis`.
- **Recommendation:** use one set of names. Also add `image`/`image_id` to `TaskResult`, because `Run.add_attempt` reads them (`src/scaler/runrecord.py:186-190`).

#### Z-15 Moving `kube_units.py` breaks a script that runs on the host Python
- **Reviewer lens:** catalyst (#12)
- **Affected scope:** 342
- **Evidence:** `cluster/node-report.sh:7` runs the host `python3 node_report.py`, which does `from kube_units import …` (`cluster/node_report.py:11`) before any venv exists.
- **Recommendation:** keep `units.py` stdlib-only and set `PYTHONPATH=$ROOT_DIR/src`, or leave a re-export shim in `cluster/`.

#### Z-16 One `--input` glob cannot select "just the bins that OOMed"
- **Reviewer lens:** catalyst (#13)
- **Affected scope:** 376-377, 454-455
- **Recommendation:** allow `--input` more than once, or add `--input-list <file>`.

#### Z-17 `agent-memstat.sh <run-id>` needs a run-id that exists only after the run starts
- **Reviewer lens:** catalyst (#14)
- **Affected scope:** 443-444
- **Discrepancy:** started by hand, the sampler misses the warm-up.
- **Recommendation:** have `make run MEMSTAT=1` start the sampler once the run directory exists, and stop it at run end.

#### Z-18 Warm-up Pod details are open
- **Reviewer lens:** catalyst (#16)
- **Affected scope:** 301-305
- **Unstated:**
  - whether the warm-up Pod gets the wrapper, the run labels and a saved log;
  - its name and its timeout;
  - that the image needs `find`. Add `find` to the image contract (470-471).

#### Z-19 Abort and Ctrl-C behaviour is needed while writing Step 3, not only in the Step 6 docs
- **Reviewer lens:** catalyst (#20)
- **Affected scope:** 473
- **Not decided:**
  - whether Pods are deleted on abort;
  - which status an aborted run gets in `run.json`;
  - whether `make dataset` accepts a partial run.

#### Z-20 A succeeded attempt whose log was lost fails the whole build
- **Reviewer lens:** catalyst (#7)
- **Affected scope:** 124, 426
- **Evidence:** `src/scaler/kube.py:39-44` returns `""` on an API error.
- **Recommendation:**
  - Have the wrapper also write its final JSON to `/dev/termination-log`. The kubelet keeps it in `state.terminated.message`, and the image is not modified.
  - If both the log and the message are missing, record `failed` / `measurement_lost`.

#### Z-21 The censor bound and the target measure different quantities
- **Reviewer lens:** catalyst (#8)
- **Affected scope:** 125-127; `step0-findings.md:130-131`
- **Discrepancy:** the bound is `memory.max`, which caps the charged total, not anon. As an anon bound it is about 1-3 % too high.
- **Recommendation:** state this. Optionally add `file`, `kernel` and `shmem` to the `CAPSTONE_PEAK` line.

#### Z-22 `unschedulable` is permanent but is judged against free Allocatable, which changes
- **Reviewer lens:** catalyst (#9)
- **Affected scope:** 137, 349-353
- **Discrepancy:** a foreign Pod that is non-terminal for a short time can permanently mark a task `unschedulable`, or fail a retry with `bump_exceeds_allocatable`.
- **Recommendation:** judge these two outcomes against Allocatable minus DaemonSet requests, and use free Allocatable only to decide deferral.

#### Z-23 Read node conditions and events once per round instead of running a second concurrent watch
- **Reviewer lens:** zoom-out (Z2)
- **Affected scope:** 328-329
- **Reasoning:**
  - After each barrier, list `Evicted`/`EvictionThresholdMet` events and read the node conditions.
  - Rounds are at most about 32 min, which is within the 1 h event TTL.
  - Our own evictions are already caught by the Pod reason.
  - In the gate run, `agent-memstat.sh` covers MemoryPressure changes between reads.

#### Z-24 State the expected forced-OOM sequence
- **Reviewer lens:** zoom-out (N7)
- **Affected scope:** 482-486
- **Discrepancy:** the semibin2 anon peaks are 1417-1439 MiB (36-37). At those sizes, attempt 2 at 1229 MiB also OOMs, and attempt 3 at 1475 MiB may or may not succeed.
- **Recommendation:** write out the expected sequence so that a second OOM is not read as a bug.

#### Z-25 Wrapper tunables could move into `strategies.yaml` now
- **Reviewer lens:** zoom-out (N8)
- **Affected scope:** 97, 469
- **Evidence:** the hard-coded values are at `src/scaler/measurement.py:41-43` and `src/scaler/spec.py:220-221`.
- **Recommendation:** add an `engine.wrapper` block in Step 3 instead of only documenting the values in Step 6.

#### Z-26 Collection run 3 can be shorter
- **Reviewer lens:** zoom-out (N9)
- **Affected scope:** 456
- **Recommendation:** about 20 copy bins (5 cold-start plus 15 sized) show the VPA behaviour in under 1 h and free a night of buffer.

## Code reuse check (zoom-out)

- The spec reuses the existing `pod_labels`, `inject_wrapper`, `kube.*`, `spec.expand`, `export_run_metrics`, `Run` and `image_record`. I found no duplicate utility.
- `cluster/agent-memstat.sh` is justified: no existing code samples the node container's `memory.stat`.
- Step 3's observe step should share code with `cluster/smoke.py:126-166` (see Z-4).

## Spot checks by the synthesizer

I confirmed these directly:
- Z-9: rev 3 lines 305 and 350.
- Z-10: `workloads/checkm2/features.py:64`.
- Z-12: `Makefile:12`.
- Z-1 (snapshot key): `src/scaler/runrecord.py:154-170`.
- Z-15: `cluster/node-report.sh:7` and `cluster/node_report.py:11`.
- Z-2: `kube.wait_for_terminal` at `src/scaler/kube.py:47`.

I did not re-check the remaining citations.
