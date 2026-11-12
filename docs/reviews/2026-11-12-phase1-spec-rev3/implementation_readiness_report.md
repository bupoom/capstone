# Goldfish Review Report: Stage 9, Implementation Readiness Test

**Target:** `docs/prompts/phase1.md` revision 3 (`DetailedRange` lines 183-529; focus on Step 3, lines 266-377, and the Step 4-5 data that Step 3 must produce)
**Context read:** lines 1-182, the Stage 1-8 reports of this review (Z-, C-, K-, M- IDs), the rev 2 review (A1-A17), `docs/methodology/step0-findings.md`, and the code on branch `phase1`.
**Line numbers:** rev 3 of `phase1.md`, unless a code file is named.

## Reviewer Status

| Reviewer | Persona / standard | Status |
| --- | --- | --- |
| `egm-implementation-readiness` | `agents/implementation_readiness.md` / `implementation-readiness-standard.md` | completed (first attempt failed: API rate limit; the retry completed) |
| `egm-codebase-details` | `agents/codebase_details.md` / `implementation-readiness-standard.md` | completed (first attempt failed: API rate limit; the retry completed) |
| `egm-style` | `agents/style.md` / none | completed (first attempt failed: API rate limit; the retry completed) |

All three retries ran in fresh contexts. Every reviewer read the whole target and the earlier stage reports. None wrote any file.

## Verdict

**Step 3 cannot yet be built without the implementer making design decisions.** Both implementation-focused reviewers agree with the three Stage 8 Blockers and keep them as Blockers:
- **M-1:** what an `attempts.jsonl` record holds (raw facts or already-flattened columns).
- **M-2:** how `--param` keys are resolved and checked.
- **M-3:** the admission algorithm.

M-4 (barrier expiry and abort) is still Major and must also be settled before the loop is written.

This stage adds no new Blocker. It adds 8 Majors (I-1 to I-8) and 20 Nits (I-9 to I-28). The rest of the gap is 31 concrete open decisions, listed in "Open design decisions for Step 3" below.

The Step 1-2 text (lines 188-264) matches the code on `phase1`. The two implementation-focused reviewers checked it independently. The new [r3] sections contradict each other in several places: six already reported, three new (I-2, I-6, I-7). Against the code, every difference is either Step 3 work the spec lists, or new I-5 (`host_spec_id`).

Severity count (new findings only): 🔴 0 · 🟡 8 · 🟢 20.

## Carried Blockers (confirmed, not renumbered)

| ID | Topic | Confirmed by | New evidence this stage |
| --- | --- | --- | --- |
| 🔴 M-1 | Shape of an `attempts.jsonl` record (raw facts vs flattened `diag_*`) | implementation-readiness, codebase-details | `AttemptOutcome` lacks `memory_max`, `wall_ns` and the Pod reason (`src/scaler/measurement.py:125-142`). So the A11 re-derivation (lines 424-425) and the `diag_memory_max` check (427) have nothing to read. |
| 🔴 M-2 | `--param` resolution against YAML sections | implementation-readiness, codebase-details | The value types are also undefined (I-13). |
| 🔴 M-3 | Admission algorithm | implementation-readiness, codebase-details | The data source and the Pod-request formula are also missing (I-4). |

## Prioritized Findings

### 🟡 Major

#### I-1. No list of files to create, change or delete (Major)
* **Reviewer Lens:** `implementation-readiness` (I-1), `codebase-details` (F-1). This was open as a nit in the rev 2 review and rev 3 did not fix it.
* **Affected Scope:** lines 266-377, 379-413, 414-456
* **Discrepancy Description:**
  - Step 3 names only these files: `engine.py`, `strategy.py`, `pods.py`, `units.py`, `config/strategies.yaml`, `cluster/run.sh`, `posthoc.py` and `cluster/agent-memstat.sh`.
  - Files and modules it needs but does not name:
    - **CLI entry point.** `python -m scaler` (line 373) has none. Only `scaler.spec` has a `main` (`src/scaler/spec.py:423`).
    - **New modules:** a config loader, a warm-up, an event watcher, and a dataset builder with its checks.
    - **Existing modules to modify:**
      - `kube.py`: the new helpers of I-4.
      - `measurement.py`, `measure.sh`, `runrecord.py`.
      - `prometheus.py`: the `EXPORT_METRICS` change.
      - `spec.py`: today it rejects `warmup` / `posthoc` (`spec.py:198-199`).
    - **Makefile:** the `run` and `dataset` targets and their `.PHONY` entries (`Makefile:14`).
    - **CheckM2 workload files:** `workloads/checkm2/workflow.yaml` (the hooks), `workloads/checkm2/posthoc.py` (does not exist), and `workloads/checkm2/features.py` (the `input_group` hook).
    - **Importers broken by the `kube_units` move:** `cluster/smoke.py:24`, `cluster/node_report.py:11`, `tests/test_kube_units.py:1` and `pyproject.toml:33` (`pythonpath=["cluster"]`).
    - **New test files.**
* **Rationale & Recommendation:** The implementation-readiness standard requires an exact file boundary. Add a table per step with the columns `path | create/modify/delete | purpose`, and name the new test files in it.

#### I-2. Step 3 has no exit criterion, and the spec does not say which step builds NA (Major)
* **Reviewer Lens:** `implementation-readiness` (I-2)
* **Affected Scope:** lines 266, 310, 380-392, 511, 523
* **Discrepancy Description:**
  - The schedule (523) puts NA in Step 3, but Step 4 (389-392) lists NA under "Implement now".
  - Line 380 places the `Strategy` Protocol in "one file" but never names the file. Line 310 already puts the Step 3 dataclasses in `strategy.py`.
  - Line 511 says "stop and report after each Step", but Step 3 has no test that ends it.
* **Rationale & Recommendation:**
  - Move NA and the Protocol into Step 3, in `src/scaler/strategy.py`.
  - Give Step 3 its own exit criterion:
    - `make run WORKLOAD=dummy STRATEGY=na` completes;
    - the NA forced-OOM run (485-486) gives two `oom` rows and the task ends `failed` / `max_attempts`;
    - `make test` passes.

#### I-3. The spec does not say when Pods are deleted, or when the Prometheus CPU fallback is computed (Major)
* **Reviewer Lens:** `implementation-readiness` (I-3), `codebase-details` (F-4). New angle on Z-4, M-1 and K-25.
* **Affected Scope:** lines 174-175, 207-208, 318-319, 340, 358-360, 367-369
* **Discrepancy Description:**
  - An in-cluster OOM row has no wrapper line, so its CPU comes from Prometheus (208).
  - `classify_attempt(prometheus_cpu_seconds=...)` takes that value at classify time (`src/scaler/measurement.py:154-187`).
  - The only existing caller polls Prometheus for up to `METRICS_WAIT_SECONDS = 90` per Pod (`cluster/smoke.py:42,115-123,138-140`; verified).
  - If the engine copies this into the observe step, each OOM delays the next round by up to 90 s. That inflates queueing delay (`started_at − enqueued_at`) in the forced-OOM runs and in collection run 2.
  - Line 340 says only that the log and status are saved "before the Pod is deleted". It does not say when the deletion happens.
* **Rationale & Recommendation:**
  - At the barrier: save the status and log, then delete the Pod.
  - The engine classifies without Prometheus (`cpu_source = null`).
  - `make dataset` fills `diag_cpu_seconds` and every other Prometheus maximum from `metrics/*.parquet`.
  - This is consistent with M-1. State it explicitly.

#### I-4. Admission needs a data source that does not exist, and no Pod-request formula is given (Major)
* **Reviewer Lens:** `codebase-details` (F-3), `implementation-readiness` (I-9). This is the data-source half of M-3; M-3 covers only the algorithm.
* **Affected Scope:** lines 341, 349-350
* **Discrepancy Description:**
  - Line 341 says "Reuse … the `kube.*` helpers". But `src/scaler/kube.py` has only `api_client`, `to_dict`, `create_pod`, `delete_pods`, `pod_logs`, `wait_for_terminal` and `container_termination` (verified). There is no read of node Allocatable, and no Pod list across namespaces filtered by node.
  - node-exporter runs in `monitoring`, not `experiments`. It also requests 20m CPU (`cluster/monitoring-values.yaml:69-72`).
  - Every engine Pod has an init container of 100m/32Mi (`measurement.py:64-73`). Kubernetes counts a Pod's request as max(sum of containers, largest init container). A plain sum over-counts each Pod by 100m/32Mi.
  - The spec does not say what happens to a plan that names a task that is not ready, or names the same task twice.
* **Rationale & Recommendation:**
  - Add `kube.node_allocatable(api, node)` and `kube.node_requests(api, node)`. The second uses field selector `spec.nodeName=$AGENT_NODE` across all namespaces and skips Succeeded / Failed Pods.
  - State the effective-request rule.
  - Add `AGENT_NODE` to the CLI env list.
  - Make an invalid plan an engine error, as an empty plan already is.

#### I-5. `host_spec_id` changes on every run, so it cannot group runs by host (Major)
* **Reviewer Lens:** `codebase-details` (F-2). Extends K-25.
* **Affected Scope:** lines 417-418
* **Discrepancy Description:** Line 417-418 defines `host_spec_id` as a hash of "the run's canonical host-spec JSON". That JSON contains `generated_at` (a timestamp), `git_commit` and `git_dirty` (`cluster/host_spec.py:122-124`; verified). So the id differs for every run and every commit. Step 3 writes the input to this hash (`runrecord.py:102-107,171`).
* **Rationale & Recommendation:**
  - Define the hashed subset, for example `host`, `tools`, `pinned`, `config`, and `nodes[].{name, capacity, allocatable, kubelet_version, container_runtime}`.
  - Exclude `generated_at`, `git_*` and `cluster_running`.
  - Fix the serialization: `json.dumps(sort_keys=True, separators=(",", ":"))`.

#### I-6. "Uncensored" and "succeeded" are used for the same set of samples, but they are different sets (Major)
* **Reviewer Lens:** `style` (S9-1). New evidence for M-8.
* **Affected Scope:** lines 129, 395-398, 487
* **Discrepancy Description:**
  - The histogram uses "succeeded attempts only" (395-396).
  - Cold start ends after `min_samples` "uncensored results" (398, 487).
  - But line 129 sets `censored = false` on evicted, timeout and failed rows as well. So "uncensored" also counts rows that have no target.
  - Under that reading, cold start can end while the histogram holds fewer than `min_samples` points.
* **Rationale & Recommendation:** Write "attempts with `status == succeeded`" at lines 398 and 487. Use "censored" only for OOM rows.

#### I-7. "The only inputs of `make dataset`" is contradicted by two later rules (Major)
* **Reviewer Lens:** `style` (S9-2), `codebase-details` (F-9)
* **Affected Scope:** lines 289, 306, 321, 431
* **Discrepancy Description:**
  - Line 321 says the run files are the only inputs of `make dataset`.
  - Two other rules read live workload code:
    - `parse(log)` from the workload's `posthoc.py` (306);
    - the workload's `FEATURE_NAMES` (431).
  - The `checks.*` tolerances (289) are also not a run file (overlaps M-2 and C-13).
  - So re-running `make dataset` on an old run after a workload edit can change its columns, or fail a check.
* **Rationale & Recommendation:** Choose one of these and state it:
  - **(a) Snapshot.** Step 3 records in `run.json`: `FEATURE_NAMES`, the sha256 of `features.py` and `posthoc.py`, and the resolved `checks`. The dataset step checks against that snapshot.
  - **(b) Live code.** Drop "the only inputs" and say the dataset uses the current workload code.

#### I-8. Strategy history has three sources, and "finished attempt" is not defined (Major)
* **Reviewer Lens:** `style` (S9-3), `implementation-readiness` (I-12). Adds to Z-11.
* **Affected Scope:** lines 312, 315, 327, 365, 385, 387
* **Discrepancy Description:**
  - A strategy can see history three ways:
    - `TaskView.attempts` (312);
    - `RoundContext.history`, "every finished attempt" (315);
    - its own state, built in `observe(results)` (385).
  - The spec does not say which one VPA must use.
  - It does not say whether no-Pod records count as "finished": `unschedulable`, `skipped_upstream_failed` and the rejected-bump record. Line 327 includes them in `attempts.jsonl`.
  - It does not say whether `observe()` receives the no-Pod records.
* **Rationale & Recommendation:**
  - Strategies compute only from `ctx.history` and `TaskView.attempts`.
  - `history` = every record written to `attempts.jsonl` in this run, no-Pod records included, in write order.
  - `observe()` gets every `TaskResult` of the round, and is a notification only.

### 🟢 Nit

#### I-9. Memory values that are not page-aligned fail `diag_memory_max == applied_memory_bytes`
* **Reviewer Lens:** `implementation-readiness` (I-4), `codebase-details` (F-6)
* **Affected Scope:** lines 117-118, 293, 427, 453-455
* **Discrepancy Description:**
  - The kernel stores `memory.max` in whole pages.
  - `--param memory=` accepts decimal quantities (`spec.py:47`). For example, `3G` is 3,000,000,000 bytes, which is not a multiple of 4096.
  - VPA rounds to whole MiB, but the NA parameters are used as given.
* **Rationale & Recommendation:** Round every decided memory up to whole MiB in `units.py`, or compare page-rounded values in the check.

#### I-10. Moving `kube_units.py` needs more than the move
* **Reviewer Lens:** `implementation-readiness` (I-5), `codebase-details` (F-5). New evidence for Z-15.
* **Affected Scope:** lines 311-312, 341-342
* **Discrepancy Description:**
  - **Importers that break:**
    - `cluster/smoke.py:24`;
    - `tests/test_kube_units.py:1`;
    - `cluster/node_report.py:11`, which runs under host `python3` (`node-report.sh:7`).
  - **Functions that are missing:**
    - a CPU parser, which `resolved_cpu_millis` needs for strings such as `"1"` and `"500m"` (`spec.py:46,156`);
    - a bytes-to-quantity formatter for manifests.
* **Rationale & Recommendation:**
  - Add `parse_cpu_millis()` and `format_memory()`, or state that manifests use integer-byte strings.
  - Move and rename the test.
  - Choose one fix for `node_report.py`: a re-export shim, or `PYTHONPATH=$ROOT_DIR/src` in `node-report.sh`.

#### I-11. The Step 1 follow-ups give no field names
* **Reviewer Lens:** `implementation-readiness` (I-6), `codebase-details` (F-8)
* **Affected Scope:** lines 214-218
* **Discrepancy Description:**
  - **Not named:** the wrapper JSON keys for the three new counters, and the `run.json` keys for the CPU governor and loadavg.
  - **Version:** whether the wrapper `version` goes from 1 to 2. `measure.sh:96` writes 1, and `tests/test_measure_sh.py:48` asserts it.
  - **Parsing:** `io.stat` lines (`MAJ:MIN rbytes=N …`) cannot be parsed by `key_field` (`measure.sh:31-37`), so a new parser is needed. It must not fork, as `test_measure_sh.py:93-101` requires.
  - **Missing file:** the `io` controller may not be delegated inside a k3d node, so `io.stat` may be absent. The spec gives no null rule for that case.
* **Rationale & Recommendation:**
  - Wrapper keys `io_rbytes`, `pgmajfault`, `workingset_refault_file`, with `version: 2`, and null when the file is absent.
  - Dataset columns `diag_io_rbytes` and so on.
  - `run.json` keys `cpu_governors: [...] | null` and `loadavg: "<raw line>"`.

#### I-12. Post-hoc column names and value types are undefined
* **Reviewer Lens:** `implementation-readiness` (I-7), `codebase-details` (F-10)
* **Affected Scope:** lines 299, 306-308
* **Discrepancy Description:**
  - `process_one_bin.sh:47` prefixes every TSV line with `CHECKM2_REPORT\t`, the header included.
  - CheckM2's column names are capitalised (`Completeness`, `Total_Coding_Sequences`).
  - The spec does not say how header names become column names, or whether values are parsed as numbers.
* **Rationale & Recommendation:**
  - Keys: header names in lower-case snake_case.
  - Values: numbers where they parse as numbers, otherwise strings.
  - The parser skips the header line.

#### I-13. `--param` value types
* **Reviewer Lens:** `implementation-readiness` (I-8). Adds to Z-1 and M-2.
* **Affected Scope:** lines 270-294
* **Discrepancy Description:**
  - Keys with a null default (`cpu`, `memory`, `initial_memory`, as proposed in M-2) give the loader no type to parse against.
  - Example: `memory=3Gi` must become bytes, but `percentile=0.9` must become a float.
* **Rationale & Recommendation:** Add a schema with three kinds of key:
  - integer keys;
  - float keys;
  - quantity keys: memory becomes bytes, CPU becomes millicores.

#### I-14. Fields of a `skipped_upstream_failed` record
* **Reviewer Lens:** `implementation-readiness` (I-10). Adds to K-1.
* **Affected Scope:** lines 136, 363-364
* **Discrepancy Description:** The spec does not give the record's `attempt` number, its `round`, or whether its decided fields are null.
* **Rationale & Recommendation:** Suggested rule:
  - `attempt` = 1;
  - `round` = the round in which the upstream failure was observed;
  - decided fields are null.

#### I-15. The test plan names areas, not cases
* **Reviewer Lens:** `implementation-readiness` (I-11)
* **Affected Scope:** lines 494-497
* **Discrepancy Description:** The spec asks for unit tests of admission without a cluster. That needs a pure function boundary, and the spec defines none.
* **Rationale & Recommendation:**
  - Name `admit(plan, free_cpu_millis, free_memory_bytes, attempts_by_task, max_attempts) -> list[Action]` in `engine.py`.
  - List these cases:
    - oversize first attempt;
    - oversize retry;
    - mixed sizes with deferral;
    - parallelism cap;
    - NA retry at the same size;
    - VPA bump 1024 → 1229 → 1475 MiB.

#### I-16. The timestamps mix clocks and precisions
* **Reviewer Lens:** `implementation-readiness` (I-13), `codebase-details` (F-7)
* **Affected Scope:** lines 367-369
* **Discrepancy Description:**
  - `enqueued_at` and `submitted_at` come from the engine clock, at millisecond resolution (`runrecord.iso`).
  - `scheduled_at`, `started_at` and `finished_at` come from Kubernetes, at whole seconds (`kube.py:103-116`).
  - So queueing delay has about ±1 s error.
  - The spec also does not say whether `enqueued_at` for round 1 is the run start or the end of the warm-up.
* **Rationale & Recommendation:** State the source and resolution of each timestamp, and the round-1 `enqueued_at`.

#### I-17. `--input` with no fan-out, or with several fan-out volumes
* **Reviewer Lens:** `codebase-details` (F-11), `style` (S9-12)
* **Affected Scope:** lines 376-377
* **Discrepancy Description:**
  - `spec.expand` applies the glob only to `for_each` tasks (`spec.py:376-384`). So `make run WORKLOAD=dummy INPUT=x` silently ignores the glob.
  - "The `for_each` volume" has no single meaning when fan-out tasks use different volumes.
  - "Quote it." is a usage tip, not a requirement.
* **Rationale & Recommendation:**
  - Decide whether `--input` on a workflow without fan-out is an error or is ignored.
  - Rewrite: "resolved against each fan-out task's own `for_each` volume; it must match at least one file for each fan-out task."
  - Move "Quote it." to the README.

#### I-18. The CLI env check does not fully prevent a null host-spec
* **Reviewer Lens:** `codebase-details` (F-12). New evidence for K-9.
* **Affected Scope:** lines 374-376
* **Discrepancy Description:**
  - `runrecord.host_spec()` returns `None` on any failure (`runrecord.py:102-107`).
  - `host_spec.py:138-140` also requires `K3S_IMAGE`, `KUBE_PROMETHEUS_STACK_CHART_VERSION` and `PYTHON_BASE_IMAGE`, which are not in the spec's list.
* **Rationale & Recommendation:** `Run.start` raises an error when `host_spec` is `None` for an engine run. Make the env list complete.

#### I-19. Does `smoke.py` move to the generic Pod builder?
* **Reviewer Lens:** `codebase-details` (F-13)
* **Affected Scope:** line 335
* **Discrepancy Description:** Line 335 says the builder "makes every Pod". But `cluster/smoke.py:76-100` has its own manifest and its own naming (`smoke-<case>-<run-id>`).
* **Rationale & Recommendation:** State whether smoke moves to the builder or stays as it is.

#### I-20. The image record file name is sanitised
* **Reviewer Lens:** `codebase-details` (F-14)
* **Affected Scope:** lines 194-195
* **Discrepancy Description:** The text says `runs/images/<image>.json`. The real name is `sanitize_image_name(image)`, for example `capstone_checkm2_0.1.0.json` (`runrecord.py:85-90`).
* **Rationale & Recommendation:** Mention the sanitising, or mark `<image>` as a placeholder.

#### I-21. The warm-up text uses "evict" for page-cache reclaim, and its record fields are undefined
* **Reviewer Lens:** `style` (S9-4, S9-5). Adds to Z-18.
* **Affected Scope:** lines 302-304
* **Discrepancy Description:**
  - Elsewhere "evict" means kubelet eviction (139, 328, 438). On line 303 it means page-cache reclaim.
  - `warmup.bytes` has two readings: bytes read, or the summed file size.
  - The values of `warmup.status` are not listed.
  - `<mount>` is not tied to the volume's `mount_path`.
* **Rationale & Recommendation:**
  - Rewrite line 303: "so that reaching its own limit does not make the kernel reclaim the page cache it has just filled".
  - Record `warmup: {duration_s, total_file_bytes, pod_uid, status: succeeded|failed}`.
  - Say that `find` runs at each listed volume's `mount_path`.

#### I-22. "Largest task timeout" implies per-task timeouts that the schema does not have
* **Reviewer Lens:** `style` (S9-6)
* **Affected Scope:** lines 277, 292, 358
* **Discrepancy Description:** `spec.py:219-221` accepts only `defaults.timeout_seconds`, with a 3600 s fallback. The general rule appears only inside a CheckM2 parenthetical (292).
* **Rationale & Recommendation:**
  - Add a general sentence: "every task's timeout is `defaults.timeout_seconds`".
  - Set the barrier deadline to `defaults.timeout_seconds + barrier_grace_seconds`.
  - Keep "largest" only if a per-task override is planned.

#### I-23. "No polling via `kubectl`" has two readings
* **Reviewer Lens:** `style` (S9-7)
* **Affected Scope:** line 267
* **Discrepancy Description:** The phrase can mean "never poll", or "never call the `kubectl` binary". Under the first reading, the per-barrier event read proposed in Z-23 / M-6 is not allowed.
* **Rationale & Recommendation:** Rewrite: "Use the Python `kubernetes` client, never the `kubectl` binary. Wait for Pod state with a watch; one-off `list`/`read` calls are allowed."

#### I-24. The ready set has several definitions that do not match
* **Reviewer Lens:** `style` (S9-8)
* **Affected Scope:** lines 75, 345-346, 364
* **Discrepancy Description:**
  - Line 75 ends the loop when no task is "ready, running or waiting for a retry".
  - Line 345 already counts OOM retries as ready.
  - Line 364 introduces a fourth term, "the queue".
* **Rationale & Recommendation:**
  - Define: "`ready` = tasks with no final `task_status` whose dependencies all have `task_status = succeeded`."
  - End condition: the loop ends when every task has a final `task_status`.

#### I-25. `decisions.jsonl`: whose reason, and where the latency goes
* **Reviewer Lens:** `style` (S9-9). Adds to Z-14 and K-4.
* **Affected Scope:** lines 324-326
* **Discrepancy Description:**
  - On an engine-action line (`deferred`, `unschedulable`, `failed_bump`), `reason` can be the strategy's reason or the engine's.
  - `latency_ms` belongs to the `plan_round` call, but the spec puts it on every line without saying whether it repeats.
* **Rationale & Recommendation:**
  - `reason` = the strategy's `Decision.reason`.
  - `engine_reason` = the admission reason, null for `launched`.
  - `plan_latency_ms` is repeated on each line of the round.

#### I-26. The "frozen" dataclasses hold mutable containers
* **Reviewer Lens:** `style` (S9-10)
* **Affected Scope:** lines 310-317
* **Discrepancy Description:** The fields use `list` and `dict`. A strategy can change them in place even though the dataclass is frozen.
* **Rationale & Recommendation:** Use `tuple[...]` and read-only `Mapping`.

#### I-27. The VPA OOM bump formula uses literal numbers instead of its parameters
* **Reviewer Lens:** `style` (S9-11)
* **Affected Scope:** lines 285-286, 399-401
* **Discrepancy Description:** The formula is written with 1.2 and 100Mi. Lines 285-286 define the parameters `oom_bump_factor` and `oom_bump_min`, and the formula does not use them.
* **Rationale & Recommendation:** Write `new = ceil_MiB(max(prev × oom_bump_factor, prev + oom_bump_min))`.

#### I-28. Two acceptance criteria are garbled
* **Reviewer Lens:** `style` (S9-13). Adds to Z-24.
* **Affected Scope:** lines 480, 485-486
* **Discrepancy Description:**
  - "Every task appears exactly once per attempt" does not say what it means.
  - "The run ends within `max_attempts`": a run is not bounded by attempts.
* **Rationale & Recommendation:**
  - Line 480: "`attempts.jsonl` has exactly one record per (task, attempt)".
  - Line 485-486: "no task has more than `max_attempts` attempts".
  - State the expected end status of each task.

## Contradictions

**Between sections of the spec.** Already reported and confirmed this stage:
- 305 vs 350: the warm-up Pod is "not counted against free Allocatable", yet it is listed among the Pods admission subtracts (Z-9).
- 94 vs 291: two definitions of the NA baseline (K-11).
- 89 vs 296 vs 442: every run warms up, vs warm-up is an optional hook, vs the gate run says "warm-up on" (K-8).
- 146 vs 326: two names for one event, `bump_exceeds_allocatable` and `failed_bump` (K-4).
- 271 vs 453-455 and 482-486: flat `--param` keys break "an unknown key is an error" (M-2).
- 438 vs 139: no dataset that passes the checks can contain an `evicted` row (Z-5).

**New this stage:**
- 523 vs 389-392: which step builds NA (I-2).
- 395-396 vs 398 and 487: "succeeded" vs "uncensored" (I-6).
- 321 vs 306 and 431: the "only inputs" claim (I-7).

**With the code on `phase1`.** Lines 188-264 match the code. The two implementation-focused reviewers checked these points:
- run-id, `run.json` keys and Pod labels: `runrecord.py:21,36,42-48,158-175`.
- wrapper keys and the init container: `measure.sh:96`, `measurement.py:60-79`.
- OOM rule: `measurement.py:165-170`.
- read-only mount: `k3d-config.yaml:15-18`.
- data access check: `lib.sh:76-93`.
- build disk check: `build-workload.sh:38-44`.
- features: `features.py:15`.
- generator manifest counts: 17 / 43 / 18.
- `syn_050`-`syn_059` are the 10 largest generated bins.
- no file under `src/` contains "checkm2".

Every other difference is Step 3 work the spec lists:
- `classify_attempt` has only 3 statuses (`measurement.py:191-196`).
- `spec.py:198-199` rejects the hooks.
- rss is not exported yet (`prometheus.py:22-29`).
- the Pod-level `status.reason` is not read (`kube.py:98-117`).

The one exception is I-5: `host_spec.py:122-124` makes `host_spec_id` change on every run.

Two other code drifts:
- `features.py:64` can return `None` (Z-10).
- `spec.load_features` ignores `FEATURE_NAMES` (`spec.py:407-420`, K-5).

## Rev 2 action items A1-A14

The implementation-readiness and codebase-details reviewers reached the same verdict on every item.

| Item | Verdict | Rev 3 evidence | Still open |
| --- | --- | --- | --- |
| A1 | Resolved | 402-404, 409-410, 487-489 | `step0-findings.md:100-101` still credits the "3 small bins fit" gain to VPA (K-13). The P90 estimate ignores the bucket edge (Z-11). |
| A2 | Partly | 115-181 | The null list makes ordinary rows fail (K-1, M-7). The columns are never listed by name (K-2). `AttemptOutcome` lacks fields (M-1). |
| A3 | Partly | 132-146, 361-364, 482-486 | No record for a rejected bump (C-2). No outcome for a Pod that never finishes (Z-2, M-4). No rule for deriving `task_status` (K-4). |
| A4 | Partly | 349-356 | The algorithm (M-3), the data source and request formula (I-4), and 305 vs 350 (Z-9). |
| A5 | Resolved in the spec | 296-308 | Warm-up Pod details (Z-18, I-21). Post-hoc key format (I-12). The code still rejects the keys (expected Step 3 work). |
| A6 | Partly | 269-294 | Flat keys vs YAML sections (M-2). Value types (I-13). |
| A7 | Resolved, with gaps | 110-113, 148-163, 431 | The `input_group` hook is missing and its value is weak (Z-7, M-5). The dataset reads live workload files (I-7). |
| A8 | Resolved | 216, 432-437 | What the 5 % is of (K-24). A series is required even for Pods that never started (Z-13). rss is not exported yet (a listed follow-up). |
| A9 | Resolved | 440-447 | The memstat sampler starts after the warm-up (Z-17). |
| A10 | Resolved in text | 88-93, 213-215 | Field names, `io.stat` parsing and the null rule (I-11). |
| A11 | Resolved in text | 424-430 | The raw signals it re-derives from are not stored (M-1). Page alignment (I-9). |
| A12 | Partly | 310-377 | M-1 to M-4, I-1, I-2, I-3, I-4, I-8. |
| A13 | Resolved | 188-264 | None. Checked against the code; I-20 is a naming nit only. |
| A14 | Resolved | 125-127 | None. Matches `measurement.py:8-10` and `step0-findings.md:130-131`. |

## Open design decisions for Step 3

Each item says what must be decided, the options, and where the code goes. The reviewers' lists are merged here, and the source finding IDs are given in brackets.

1. **`--param` resolution.**
   - **Options:** (a) dotted keys only; (b) a bare key is looked up in `engine`, then in the selected strategy's section; (c) one flat namespace.
   - **Also decide:**
     - null defaults for `na.cpu`, `na.memory` and `vpa.initial_memory`;
     - whether keys of the strategy that was not selected are rejected;
     - whether `checks.*` can be overridden.
   - **Lands in:** a new config module, `load_config(path, params, strategy)`, and `config/strategies.yaml`. [M-2, Z-1]
2. **Parameter value types.**
   - **Options:** coerce to the type of the YAML default, or use an explicit schema (integer / float / quantity).
   - **Lands in:** the config module. [I-13]
3. **The admission algorithm.**
   - **Decide:**
     - whether the plan covers every ready task or only the ones to launch;
     - whether `parallelism` is a cap or a target;
     - head-of-line blocking or backfill;
     - whether the fit test compares CPU, memory or both;
     - the order of `ready`;
     - whether the engine or VPA owns the fit test. Lines 402-403 duplicate it in VPA.
   - **Lands in:** `engine.py` `admit()` and `strategy.py` `VpaStrategy.plan_round`. [M-3, Z-3, C-1, K-6, K-7]
4. **Free Allocatable source and Pod request rule.**
   - **Options:** max(sum of containers, largest init container) or a plain sum; Pods from all namespaces on the agent, or `experiments` only.
   - **Lands in:** new `kube.node_allocatable` and `kube.node_requests`. [I-4]
5. **Invalid plans.**
   - **Options:** an unknown or duplicated task id is an engine error, or it is ignored.
   - **Lands in:** `engine.py`. [I-4]
6. **The record for a rejected bump.**
   - **Options:** an `unschedulable` attempt record, or a `failed` record without a Pod.
   - **Also decide:** one name, `failed_bump` or `bump_exceeds_allocatable`.
   - **Lands in:** `engine.py` admission and the `decisions.jsonl` writer. [C-2, K-4]
7. **The shape of an `attempts.jsonl` record.**
   - **Options:** raw facts (the wrapper dict, the progress maximum, the container termination, the Pod phase and reason), or the flattened `AttemptOutcome`.
   - **Also decide:**
     - the field names (`task_id` or `task`, `cpu_millis` or `cpu`, `input_path` or `path` or `host_path`);
     - whether `image` / `image_id` are included.
   - **Lands in:** `TaskResult`, the observe step in `engine.py`, and the `tasks.jsonl` / `decisions.jsonl` writers. [M-1, K-2, K-10, Z-14]
8. **The new `classify_attempt` signature.**
   - **Add:** `pod_reason` and `applied_memory_bytes`.
   - **Also decide:** the precedence follows the status table; the censor bound is the applied limit.
   - **Lands in:** `measurement.classify_attempt` and `AttemptOutcome`. [M-1]
9. **When Pods are deleted, and when the Prometheus CPU fallback and maxima are computed.**
   - **Options:** in the engine, with up to 90 s of waiting per OOM Pod; or in `make dataset`, from the Parquet export.
   - **Lands in:** the observe step in `engine.py`, and the dataset module. [I-3, K-25]
10. **Exceptional paths.**
    - **Decide:**
      - what happens when the barrier deadline expires;
      - Pods that are never scheduled, or that fail with `ErrImageNeverPull`;
      - Ctrl-C;
      - whether Pods are deleted on abort;
      - the `run.json` status values (`completed` / `aborted` / `failed`);
      - whether `make dataset` accepts a partial run;
      - whether a failed Prometheus export fails the run.
    - **Lands in:** `engine.run`, the CLI, and `runrecord.Run.finish`. [M-4, Z-2, Z-19]
11. **Where `task_status` and `failure_reason` are derived.**
    - **Options:** the engine writes them in a task record, or `make dataset` derives them from each task's last attempt.
    - **Lands in:** `engine.py` or the dataset module. [K-4]
12. **The `skipped_upstream_failed` record.**
    - **Decide:** its attempt number and round, and whether its decided fields are null.
    - **Lands in:** the skip propagation in `engine.py`. [I-14]
13. **The ready set and the end condition.**
    - **Decide:** one definition of `ready` and of "done", covering deferred tasks and tasks awaiting a retry.
    - **Lands in:** the round loop in `engine.py`. [I-24]
14. **Strategy state.**
    - **Options:** the strategy reads only `ctx.history` and `TaskView.attempts`; or it keeps its own state in `observe()`.
    - **Also decide:** whether no-Pod records are in `history` and in `observe()`.
    - **Lands in:** the `strategy.py` Protocol and VPA. [I-8, Z-11]
15. **VPA details that change the decided sizes.**
    - **Decide:**
      - the cold-start counter: succeeded attempts, or every `censored = false` attempt (I-6);
      - whether the percentile returns the bucket's lower or upper edge;
      - after `min_samples`, whether a retry uses `max(bump, target)` or the bump alone.
    - **Lands in:** `VpaStrategy` in `strategy.py`. [I-6, Z-11]
16. **The warm-up Pod.**
    - **Decide:**
      - its name and container name;
      - whether it gets the run labels;
      - whether it gets the wrapper;
      - its timeout;
      - the command form (`/bin/sh -c`), which requires `find` in the image;
      - how the limit is rounded;
      - what `warmup.bytes` means, and the values of `warmup.status`;
      - when the Pod is deleted;
      - whether a config switch can turn it off.
    - **Lands in:** `pods.warmup_pod()`, `engine.warmup()`, the `spec.py` validation of `warmup.volumes` (data volumes only), and `workloads/checkm2/workflow.yaml`. [Z-18, K-8, I-21]
17. **Timeouts.**
    - **Options:** workflow-wide only, or a per-task override. This choice sets the barrier deadline formula.
    - **Lands in:** `spec.py` and `engine.py`. [I-22]
18. **The workload contract.**
    - **Decide:**
      - whether `FEATURE_NAMES` is required, and must equal the keys `features()` returns;
      - whether a `None` feature aborts the run;
      - whether `input_*` is null for tasks without `for_each`;
      - whether `input_group` and `diag_manifest_*` are kept or cut;
      - who reads `manifest.csv`.
    - **Lands in:** `spec.load_features` (or a new `load_workload_module`), the `tasks.jsonl` writer, and `workloads/checkm2/features.py`. [M-5, K-5, Z-7, Z-10, C-7]
19. **Dataset reproducibility.**
    - **Options:** snapshot `FEATURE_NAMES`, the hashes of `features.py` and `posthoc.py`, and the `checks` values into `run.json` at run start; or use the current workload code.
    - **Lands in:** `runrecord.Run.start` and the dataset module. [I-7]
20. **`host_spec_id`.**
    - **Decide:** which host-spec fields are hashed, and the serialization.
    - **Lands in:** the dataset module, and possibly `runrecord`. [I-5]
21. **Node-level event monitoring.**
    - **Options:** a concurrent watch that writes `events.jsonl`, or a read of node conditions and `Evicted` events after each barrier. This depends on how line 267 is read (I-23).
    - **Lands in:** a new events helper in `src/scaler/`, or `kube.py`. [Z-23, M-6, I-23]
22. **Timestamp sources and resolution, and `enqueued_at` for round 1.**
    - **Lands in:** `engine.py`. [I-16]
23. **Step 1 follow-up names.**
    - **Decide:**
      - the wrapper keys;
      - the `version` bump;
      - how `io.stat` is parsed, and the null rule when it is absent;
      - the `run.json` keys for the governor and loadavg, at top level or under `host_spec`.
    - **Lands in:** `measure.sh`, `tests/test_measure_sh.py`, `measurement.py` and `runrecord.Run.start`. [I-11]
24. **The `units.py` API.**
    - **Decide:**
      - `parse_cpu_millis`;
      - the memory format used in manifests;
      - whether decided memory is rounded up to whole MiB (I-9);
      - a shim or `PYTHONPATH` for `node_report.py`.
    - **Lands in:** `src/scaler/units.py`, `cluster/node_report.py`, `node-report.sh`, `cluster/smoke.py` and `tests/test_kube_units.py`. [I-9, I-10, Z-15]
25. **Pod builder details.**
    - **Decide:**
      - `hostPath.type`;
      - host path = `WORKLOAD_DATA_NODE_DIR/<data_path>`;
      - `emptyDir` options;
      - deletion per round or at run end;
      - whether `smoke.py` moves to the builder.
    - **Lands in:** `pods.build_pod()`, `engine.py` and `cluster/smoke.py`. [K-25, I-19]
26. **`decisions.jsonl` fields.**
    - **Decide:** whose reason an engine-action line carries, and whether the plan latency is repeated on each line.
    - **Lands in:** the decision-log writer in `engine.py`. [I-25, K-4]
27. **The CLI module and the environment contract.**
    - **Decide:**
      - the entry-point file;
      - the full list of required env vars, including `AGENT_NODE` and the three `host_spec.py` vars;
      - the `Run.start(kind=...)` value;
      - whether a null host-spec is an error.
    - **Lands in:** `src/scaler/__main__.py` (to be created), `cluster/run.sh` and `runrecord.Run.start`. [K-9, I-18]
28. **`--input` edge cases.**
    - **Decide:** an error or ignore when the workflow has no fan-out; how the glob resolves against several fan-out volumes.
    - **Lands in:** the CLI or `spec.expand`. [I-17]
29. **Makefile.**
    - **Decide:**
      - whether `run` depends on `venv` and/or `build`;
      - how `INPUT` is quoted into `run.sh`;
      - the `OUT` name clash.
    - **Lands in:** the Makefile `run` / `dataset` targets. [Z-12]
30. **The post-hoc parser output.**
    - **Decide:**
      - how keys are normalised;
      - whether values are typed;
      - how the header line is handled;
      - whether parsing is built in Step 3 or in Step 5.
    - **Lands in:** `workloads/checkm2/posthoc.py`, `spec.py` and the dataset module. [I-12, M-6]
31. **Step boundary.**
    - **Decide:** which step builds NA and the Protocol, and the test that ends Step 3.
    - **Lands in:** the spec text and `strategy.py`. [I-2]

## Recommended next action

Settle M-1, M-2 and M-3 and decisions 4, 9 and 10 first: they set the structure of `engine.py`. Then add the file table (I-1) and the Step 3 exit criterion (I-2). Most of the other decisions need one sentence each in the spec.
