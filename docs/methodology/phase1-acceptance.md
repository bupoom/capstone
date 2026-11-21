# Phase 1 acceptance check

Each bullet of "Acceptance criteria" in `docs/prompts/phase1.md` (rev 3.2), checked on 2026-11-21 at
commit `7f29ad5` plus the uncommitted documentation changes of this step. **Checked** = there is
evidence, named in the row. **Not checked** = no evidence yet; nothing is claimed. Bullets with two
parts are split (a, b). `runs/` is gitignored, so run ids point to local run directories.

Executed for this table: `make test` (175 passed) and `make lint` (all checks passed), and
`make dataset` again for the gate run and the three collection runs (exit 0 for all four). Nothing
else was run: no cluster command, no new collection.

| # | Criterion | Status | Evidence / reason |
|---|---|---|---|
| 1 | `make down && make up && make build WORKLOAD=checkm2` from scratch works twice on the SELinux host; `make check` reports SELinux enforcing and the privileged agent node; host-spec records both; no relabel/sudo/bypass | **Not checked** | Needs two full cluster rebuilds; not run (out of scope for this step). |
| 2a | `make smoke` still passes | **Not checked** | Not re-run. Earlier smoke runs recorded `passed`, the latest `20261112t222335z-e697` at commit `e61e027`; that is history, not a check of the current tree. |
| 2b | The O1 scenario (re-run within 30 min) no longer passes falsely | **Not checked** | The two-runs-in-30-minutes scenario was not re-run. Unit tests exist for the mechanism (selection by Pod uid): `test_container_selector_regex_matches_only_that_uid`, `test_export_keeps_only_the_runs_pod_instances`. |
| 3a | Gate run passes (all tasks succeeded, `make dataset` passes); every task once per attempt; a reason for every decision | **Checked** | Run `20261113t161528z-23bb` (`INPUT='generated_bins/default/syn_05*.fa'`, 10 tasks, NA, warm-up `succeeded`, started at `442b3a6` with a dirty tree): 10/10 `succeeded`; no duplicate (task, attempt); 30 lines in `decisions.jsonl` (10 `launched`, 20 `deferred`), none without a reason; `make dataset` exit 0 (re-run today). |
| 3b | Gate run: no eviction, `MemoryPressure` never true | **Not checked** | Only indirect evidence: no `events.jsonl` in the run directory and no `evicted` status. `make dataset` has no check for it (`measurement.md`, section 6) and the node condition is read once per round. `agent_memstat.jsonl` exists but was not analysed. |
| 4a | Forced OOM, VPA (`vpa.initial_memory=1Gi`, `INPUT='bins/semibin2_*.fa'`): attempt 1 `oom`, censored at 1 GiB, attempt 2 at 1229 MiB, run ends within `max_attempts` | **Not checked** | No such run exists in `runs/` (the only `oom` rows there are from the dummy smoke test). Logic is covered by unit tests only: `test_oom_bump_is_max_of_factor_and_plus_100mi`, `test_oom_bump_in_cold_start_uses_the_applied_limit`, `test_oom_then_success_on_the_retry`, `test_classify_oom_is_censored_at_the_applied_limit_without_target`. |
| 4b | Forced OOM, NA (`na.memory=1Gi engine.max_attempts=2`): two `oom` rows at 1 GiB, task `failed` (`max_attempts`) | **Not checked** | Same: no run. Unit test: `test_oom_is_retried_at_the_same_size_then_fails_with_max_attempts`. |
| 5 | VPA run (collection run 3) completes; after `min_samples` its decided memory is below NA's; parallelism = tasks that fit in free Allocatable at the decided size | **Checked** | Run `20261118t032242z-c3dc`: `completed`, 100/100 `succeeded`. Rounds 1–3 decided 2560 MiB (cold start); from round 4, 2422 MiB (< 2560). 2 launched per round in all 50 rounds; three Pods of 2422 MiB exceed free Allocatable. Unit test: `test_acceptance_after_min_samples_memory_is_below_na_and_parallelism_is_what_fits`. |
| 6 | `make_synthetic.py` with the same seed twice gives identical sha256 for every file | **Checked** | `tests/test_checkm2_tools.py::test_set_is_deterministic_and_seed_dependent` compares the sha256 of every output file, including `manifest.csv`, for two runs with the same seed, and differs for another seed. Test data only, not the real 60-bin set; `DATA.md` records the same result for the r3.1 set (61 files) from an earlier manual check. |
| 7a | `make dataset` passes on the gate run and the collection runs | **Checked** | Exit 0 today for `20261113t161528z-23bb`, `20261117t144835z-b015`, `20261117t212859z-034a`, `20261118t032242z-c3dc`. Passing means the 18 implemented checks (`measurement.md`, section 6), not the three spec checks that are missing. |
| 7b | `make dataset` passes on the forced-OOM runs | **Not checked** | No forced-OOM runs (rows 4a, 4b). |
| 8 | The dummy workload also runs through `make run` (DAG with dependencies) | **Not checked** | Not run for this step. A local directory `20261112t185108z-0ae6` (dummy, NA, 3 succeeded) was started at `9fec704` with a dirty tree, before the engine commit; it is not accepted as evidence. Unit test: `test_dependencies_run_in_order_on_the_dummy_workflow`. |
| 9a | `make test` and `make lint` pass | **Checked** | 175 passed in 2.5 s; ruff: all checks passed. |
| 9b | New unit tests cover the listed areas | **Checked, with one gap** | Spec loader and hooks: `tests/test_spec.py`. Admission (unschedulable, defer, bump above Allocatable), status table, skip propagation: `tests/test_engine.py` (`test_decision_larger_than_free_allocatable_is_unschedulable_without_a_pod`, `test_only_the_engine_decides_what_fits_and_the_rest_is_deferred`, `test_bump_above_allocatable_fails_the_task_without_a_pod`, `test_failed_task_skips_all_transitive_dependents_and_the_loop_ends`) and `tests/test_measurement.py` (`test_classify_*`). VPA math, OOM bump: `tests/test_vpa.py`. Censoring: `test_classify_oom_is_censored_at_the_applied_limit_without_target`, `tests/test_dataset.py`. Pod naming: `tests/test_pods.py`. Generator determinism: row 6. **Gap:** dataset checks are tested on fixtures, but only 8 of the 18 checks have a test that makes them fail; the other 10 are untested on their failing path (`measurement.md`, section 6). |

**Totals:** 14 rows; 6 checked (3a, 5, 6, 7a, 9a, 9b); 8 not checked (1, 2a, 2b, 3b, 4a, 4b, 7b, 8).

**Other findings:** three checks of Step 5 in the spec are not implemented in `src/scaler/dataset.py`
(`Evicted`/`MemoryPressure` from `events.jsonl`, Prometheus consistency, `FEATURE_NAMES` equality);
see `measurement.md`, section 6. TODO(owner): decide whether to implement them or amend the spec.
