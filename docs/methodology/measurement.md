# Measurement method

How the numbers in the dataset are measured, what they mean, and where they are weak. Terms:
`docs/glossary.md`. Contract and column roles: `docs/prompts/phase1.md` ("Dataset contract").
Results of the first collection: `docs/methodology/phase1-collection-results.md`.

## 1. Sizing target: anon peak, not `memory.peak`

- **Target** = `target_anon_peak_bytes` = the maximum of the `anon` line of the workload
  container's own cgroup `memory.stat`, sampled every **0.5 s** by the wrapper
  (`src/scaler/measure.sh`). It is the anonymous (process-private) memory the task needs.
- **`memory.peak`** (kept as `diag_memory_peak_bytes`) also counts **page cache** charged to the
  container. CheckM2 reads a 2.87 GiB database; that cache is charged to the Pod's cgroup, so
  `memory.peak` reached 2449–4096 MiB on the four real bins in Step 0 and hit the limit on the
  largest one, whatever the real need was (`docs/methodology/step0-findings.md`). Page cache is
  reclaimable, so it does not decide whether the task is OOM-killed. It is never used for sizing.
- **The target is a lower bound.** It is a sampled maximum: a peak shorter than 0.5 s can be
  missed. It also excludes shmem and kernel memory (not sampled; Phase 2 list).
- Valid only when `status == succeeded`, and then `anon_peak_source == wrapper` (the final
  `CAPSTONE_MEASURE` line). The wrapper also prints `CAPSTONE_PEAK` progress lines whenever the
  maximum grows by 16 MiB; they are only used for OOM rows (see 3).
- **Prometheus is not a source for the target.** cAdvisor samples every ~5–8 s and under-reports
  short peaks (README, "Known limitations"). The per-run Parquet export is kept as a diagnostic
  (`diag_prom_rss_max_bytes`, `diag_prom_working_set_max_bytes`) and as the CPU source for OOM rows.
- Swap must be 0: the host has zram swap, and swapped anon memory would disappear from the target.
  The dataset check requires `diag_swap_peak_bytes ∈ {0, null}`.
- requests == limits (Guaranteed QoS) for every strategy, so a container OOM is caused only by the
  decided value. Real VPA does not do this; it is a deliberate deviation (`docs/methodology/strategies.md`).

## 2. Warm page cache at start, and the I/O counters

- Before round 1 the engine runs a warm-up Pod that reads the whole database (`warmup:` hook in
  `workflow.yaml`), so every run starts with the database in the page cache. `run.json` records
  `warmup: {duration_s, bytes, pod_uid, status, detail}`. A failed warm-up aborts the run.
- Whether the database **stays** cached is not controlled. Two tasks of about 2 GiB anon leave
  less cache room than the 2.87 GiB database, and this differs with the number of parallel Pods.
  So wall time and CPU time can contain cache effects. They do not affect the anon target.
- To attribute such differences the wrapper records, per attempt, at exit: `io.stat` `rbytes`
  (`diag_io_rbytes`), `memory.stat` `pgmajfault` (`diag_pgmajfault`) and `workingset_refault_file`
  (`diag_workingset_refault_file`). They are null when the kernel does not expose them, and for
  OOM-killed attempts (no final line).
- `run.json` also records the CPU frequency governor (`cpu_governor`) and `/proc/loadavg`
  (`loadavg`) at run start. CPU is not isolated between Pods or from the host (README, "Known
  limitations"), so CPU and wall-time columns carry that noise.

## 3. OOM detection and censoring

- An attempt is `oom` if `memory.events oom_kill > 0` **or** the container's termination reason is
  `OOMKilled`. The rule is one function, `measurement.classify(raw)`; the engine and `make dataset`
  both call it.
- "Wrapper line missing" is **not** an OOM signal. In Docker the OOM killer killed DIAMOND (a child)
  and the wrapper survived; in the cluster the kubelet sets `memory.oom.group`, the kernel kills
  the whole container and the final line is lost.
- Consequence of the rule: an attempt that exits with code 0 but has `oom_kill > 0` is classified
  `oom` (tested: `test_classify_oom_kill_counter_wins_over_exit_zero`). It is censored and retried
  even though the command reported success.
- **Censoring.** OOM rows have `censored = true`, `target_anon_peak_bytes = null` and
  `target_censor_bound_bytes` = the **applied** memory limit (the true need is at least that).
  The last sampled/progress anon of such a row is kept only as `diag_anon_sampled_bytes`
  (up to 16 MiB below the sampled maximum; diagnostic only), with CPU time from Prometheus
  (`cpu_source = prometheus`). Every other non-succeeded status has target and bound null and
  `censored = false`; those rows are not training rows.
- Only `oom` is retried (`engine.max_attempts`, default 3 attempts in total, first included).
- **No censored rows came from the three collection runs** (all 260 attempts `succeeded`;
  `phase1-collection-results.md`). The only OOM rows among the runs in `runs/` are from the dummy
  smoke test, not from CheckM2. The forced-OOM acceptance run has not been done
  (`phase1-acceptance.md`), so the censoring path is covered by unit tests only
  (`test_oom_is_censored_with_applied_limit_as_bound_not_target`, `test_classify_*`).

## 4. SELinux deviation

The dev host is Fedora with SELinux **enforcing**. Plain Docker containers cannot read the data
folders there without a relabel or `label=disable` (Step 0: `Permission denied`).

- We add **no** SELinux bypass of our own: no `:z`/`:Z` relabel, no `label=disable` in our scripts,
  no `sudo`.
- What makes it work is that **k3d always starts its node containers privileged**. Docker then
  applies `label=disable` to them, so k3s and `docker exec` run in unconfined domains
  (`container_runtime_t`, `spc_t`) and can read the read-only bind mount. Pods read the data through
  the node (`hostPath` below `WORKLOAD_DATA_NODE_DIR`). Our measurements therefore depend on a
  property of k3d that we do not control.
- `make check` prints the SELinux mode; once a cluster exists it verifies that the agent node
  container is privileged with `label=disable` and can read the data directory, and fails
  otherwise. `host-spec` records `host.selinux` and the node's privileged flag, security options and
  labels. Hosts without SELinux (e.g. a cloud VM) are unaffected.
- The spec rule "no `label=disable`" means "none that we add". Test containers started by hand with
  plain `docker run` on this host still need `--security-opt label=disable` (README).
- Not verified: that SELinux has no effect on the measured numbers (anon memory, CPU time). There
  is no run on a non-SELinux host to compare with. TODO(owner): compare one run on a host without
  SELinux if the report needs this claim.

## 5. Limits of the synthetic input

- **Real inputs: 4 bins.** The 100 *copy bins* are byte copies (25 per real bin): 4 distinct
  feature vectors. The two SemiBin2 bins are contained in `metabat2_rice_medium_bin1`, so the real
  bins overlap.
- **Generated bins** (60 bins, 0.5–3.4 Mbp, seed 42) are subsamples or merges of those 4 bins. They
  all come from one biological source, are **not biologically realistic**, and are valid only for
  studying resource use.
- `input_group` stops byte-identical files from straddling a train/test split (sha256 for every
  input, generated bins included: CheckM2 defines no `input_group` hook). It does **not** stop overlapping *content*: a subsample and
  a merge of the same bin are different groups but share contigs. Enforcing a grouped split is Phase 2.
- **Trustworthy range: 0.5–3.4 Mbp.** 3.4 Mbp = the unique-sequence pool of the 4 real bins
  (3,400,184 bp), the largest size without repeated contigs. In the pilot the anon peak rose up to
  3.9 Mbp and fell back to a plateau at 4.5 Mbp, where contigs repeat
  (`synthetic-range-pilot.md`); 5.1–6.0 Mbp bins gave a flat ≈ 2.2 GiB. Behaviour outside
  0.5–3.4 Mbp is unknown; do not extrapolate.
- The generator writes `file_size_bytes` differently from real bins (80-column lines, longer
  headers); a Phase 2 item.

## 6. `make dataset` checks

All run in `src/scaler/dataset.py`; a failure names the rows and the rule and `make dataset` exits
non-zero. "Test" = the unit test that makes the check **fail** on bad data (tests are in
`tests/test_dataset.py`). Checks marked *no test* are untested on their failing path.

| # | Check (function) | Test |
|---|---|---|
| 1 | Row count == records in `attempts.jsonl` (`check_rows`, `expected_attempts`) | *no test* (only the passing path runs, in `test_make_dataset_end_to_end_checks_decisions`) |
| 2 | Rows with a `pod_uid` == `launched` lines in `decisions.jsonl` (`make_dataset`) | `test_make_dataset_end_to_end_checks_decisions` |
| 3 | Every task in `tasks.jsonl` has at least one row (`make_dataset`) | *no test* |
| 4 | Attempts of a task are 1..n without gaps (`check_rows`) | `test_checks_catch_nulls_and_gaps` |
| 5 | Required columns not null: identity/decision columns always; Pod, applied, `submitted_at` and exit code on rows with a Pod (`check_rows`) | *no test* for a failing row (`test_no_pod_statuses_keep_stored_status_and_null_pod_columns` covers the allowed-null side) |
| 6 | `pre_*` columns never null (`check_rows`) | `test_checks_catch_nulls_and_gaps` |
| 7 | `target_anon_peak_bytes` is non-null exactly when `status == succeeded` (`check_rows`) | `test_checks_catch_nulls_and_gaps` |
| 8 | `target_censor_bound_bytes` is non-null exactly when `status == oom` (`check_rows`) | *no test* |
| 9 | `censored == (status == oom)` (`check_rows`) | *no test* |
| 10 | OOM row: censor bound == applied memory limit (`check_rows`) | `test_checks_catch_swap_and_oom_bound_mismatch` |
| 11 | Succeeded row: `anon_peak_source == wrapper` and exit code 0 (`check_rows`) | *no test* |
| 12 | `target_anon_peak_bytes ≤ diag_memory_peak_bytes` (`check_rows`) | *no test* |
| 13 | `posthoc_*` values only on succeeded rows (`check_rows`) | *no test* (`test_oom_is_censored_with_applied_limit_as_bound_not_target` asserts the column is not built, not that the check fires) |
| 14 | `diag_swap_peak_bytes ∈ {0, null}` (`check_rows`) | `test_checks_catch_swap_and_oom_bound_mismatch` |
| 15 | `diag_memory_max_bytes == applied_memory_bytes` (`check_rows`) | *no test* |
| 16 | `applied_memory_bytes == decided_memory_bytes` (`check_rows`) | *no test* |
| 17 | Stored `status` == `classify(raw)` for rows with a Pod (`build_rows`) | `test_stored_status_disagreeing_with_classify_fails` |
| 18 | Records without a Pod must have status `unschedulable` or `skipped_upstream_failed` (`build_rows`) | `test_no_pod_record_with_a_pod_status_fails` |

What these checks are, and are not:

- **Check 17 is not an independent re-derivation.** The engine and `make dataset` call the same
  `classify()`, so it detects stored values that changed afterwards, not a wrong rule. The rule
  itself is covered by `tests/test_measurement.py` (`test_classify_*`).
- **`pre_*` columns = the stored features** of the task (`test_pre_columns_are_exactly_the_stored_features`
  covers row building). There is **no check against the workload's `FEATURE_NAMES`**.
- Each column's allowed nulls are listed in the dictionary written next to the dataset
  (`dataset.columns.csv`, column `nullable`); only the checks above enforce them.

### Checks in the spec that `make dataset` does not implement

Found while writing this document; the code was not changed. They are in Step 5 of
`docs/prompts/phase1.md` but not in `src/scaler/dataset.py`:

1. **No `Evicted` / `MemoryPressure` check.** Nothing in `dataset.py` reads `events.jsonl`.
   `checks.prom_rss_tolerance` exists in `config/strategies.yaml` and is validated by `config.py`,
   but nothing uses it.
2. **No Prometheus consistency check** (rss and working-set series exist per `pod_uid`; max rss ≤
   target + tolerance). Only the maxima are exported, as `diag_prom_*` columns.
3. **No check that the feature columns equal the workload's `FEATURE_NAMES`.**

TODO(owner): implement these three checks in a later step, or amend the spec. Until then none of
them has protected any dataset, including the gate run and the three collection runs.

### `events.jsonl`

- The engine appends to `events.jsonl` only when something happens (`engine.py`, end of each
  round): `MemoryPressure` if the agent node condition is `True` when read, and one `Evicted` line
  per attempt whose status is `evicted`. A clean run does **not** create the file. Runs 1–3
  (`20261117t144835z-b015`, `20261117t212859z-034a`, `20261118t032242z-c3dc`) have no
  `events.jsonl`.
- "No file = no `Evicted` / `MemoryPressure`" is therefore correct about what the engine wrote, but
  **`make dataset` does not check it** (see above). The statement "no eviction" for runs 1–3 rests
  on (a) no `events.jsonl`, and (b) every attempt row having `status == succeeded`. The node
  condition is read once per round, after the barrier, so a short `MemoryPressure=True` between two
  reads would not be seen. `agent_memstat.jsonl` (agent cgroup `memory.stat` every 5 s) exists for
  these runs but was not analysed for this document.

## 7. Known limitations

**Hard-coded values in `src/`** (not in config; changing one changes the measurement and needs a
code change):
- sample interval **0.5 s** (`measurement.py` `sample_seconds`; `measure.sh` default, env
  `CAPSTONE_SAMPLE_SECONDS`) and progress step **16 MiB** (`measurement.py` `peak_step_bytes`);
- wrapper init container **100m CPU / 32Mi** (`measurement.py`, `init_resources` default);
- fallback resources **1Gi** and timeout **3600 s** when a `workflow.yaml` has no `defaults`
  (`spec.py`); a 20 s wait before the metrics export (`cli.py` `EXPORT_SETTLE_SECONDS`).

**Unpinned tools.** `apt-get install curl ca-certificates` in the CheckM2 Dockerfile has no package
versions (the base image and Miniforge are pinned). k3d has only a minimum version
(`MIN_K3D_VERSION=5.7.0`, checked by `make check`), not an exact pin, although other text calls
v5.9 "pinned".

**Image contract.** The wrapper needs, inside the workload image: `/bin/sh` (POSIX sh),
`date +%s%N` (GNU date; wall time is null otherwise) and `sleep` accepting fractions (`0.5`). The
Pod's `command` replaces the image's `ENTRYPOINT`, so the workflow's command template must repeat it
(`/workspace/process_one_bin.sh …` in `workloads/checkm2/workflow.yaml`).

**Exposure of data.** The CheckM2 `inputs` volume mounts the whole `checkm2` data directory, so the
database is also visible to every task Pod (read-only). The default `WORKLOAD_DATA_DIR=workloads`
is the repository's own `workloads/` directory, so the data folders live inside the repo (gitignored).

**Ctrl-C / abort** (read from `cli.py`; not tested). `KeyboardInterrupt` marks the run `aborted`,
deletes the run's Pods by label, still tries the metrics export and exits 1; `attempts.jsonl` holds
only finished attempts. `make dataset` on such a run should fail (check 3, tasks without rows).
Other signals (SIGTERM, SIGKILL) are not handled: `run.json` stays `status: running` with no
`finished_at`, and Pods labelled with the run id may stay in the cluster.

**The O1 test.** O1 = the Phase 0 smoke test could pass falsely (`docs/explained/99-observations.md`):
it selected Prometheus series by namespace/pod/container name over a 30-minute window, with fixed
Pod names, so a second `make smoke` within 30 minutes could read the **previous run's** series.
Now Pod names contain the run id, and series are selected by Pod uid within the Pod's lifetime. The
acceptance scenario: run `make smoke` twice within 30 minutes; the second run must see only its own
series. Unit tests: `tests/test_prometheus.py` (`test_container_selector_regex_matches_only_that_uid`,
`test_export_keeps_only_the_runs_pod_instances`). The two-runs-in-30-minutes scenario itself has not
been re-checked for Phase 1 (`phase1-acceptance.md`).

**Other.**
- `measure.sh` reads a counter without forking, but its loop calls the external `sleep` once per
  sample (the comment said "sampling does not fork"; corrected).
- CPU time of OOM rows comes from Prometheus and is under-reported (the last sample can be seconds old).
- Wall-time and CPU-time differences between runs include page-cache and CPU-noise effects (section 2).
