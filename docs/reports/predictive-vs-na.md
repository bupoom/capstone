# Predictive vs NA on the 60 generated bins

**This is an in-sample comparison, and the Predictive margin was chosen after seeing a smoke run.**

- The model (`ml/models/linear_total_length.json`) was fitted on the 60 rows of the NA run below,
  the same 60 inputs (sha256 identical 60/60, same task order). Nothing here shows how it predicts
  new inputs.
- The margin of 200 MiB was chosen after the model's own margin (64.2 MiB) OOM-killed 2 of 2 first
  attempts on the real bins (`predictive-margin-smoke.md`). It was not changed after this run.
- One run per strategy, no repeats.

## Runs

| | NA | Predictive |
|---|---|---|
| Run id | `20261117t212859z-034a` | `20261205t050833z-e777` |
| Setting | 2560Mi, parallelism 2 | `predictive.margin=200Mi` |
| `engine.max_attempts` | 1 | 3 |
| Commit | `7f29ad5` | `1abdb4e` |
| Host kernel | 7.3.3-300.fc45 | 7.3.6-300.fc45 |
| `cpu_governor` | performance | performance |

Same workload image, cluster node sizes and Allocatable settings. `make dataset` passed for the
Predictive run (exit 0, 60 rows).

## Results

| | NA | Predictive |
|---|---|---|
| Succeeded tasks | 60 / 60 | 60 / 60 |
| OOM on the first attempt | 0 | 0 |
| Attempts | 60 | 60 |
| Total wall time (run start to finish) | 7940 s (2 h 12 min 20 s) | 8076 s (2 h 14 min 36 s), **+1.7 %** |
| Rounds | 30 | 29 |
| Rounds with 3 or more Pods | 0 | 2 (rounds 1 and 2) |
| Mean memory limit per attempt | 2560 MiB | 2241 MiB (1770–2560), −12.5 % |
| Mean sum of limits per round | 5120 MiB | 4637 MiB |
| Mean over-provision (limit − anon peak) | 499.5 MiB (27.0 %) | 180.4 MiB (9.2 %) |
| Smallest limit − anon peak | 76.3 MiB | 78.3 MiB |
| Attempts with limit − anon peak below 150 MiB | 7 | 14 |
| Evicted attempts | 0 | 0 |
| MemoryPressure events (`events.jsonl`) | none (file absent) | none (file absent) |
| Sum of task CPU time | 15478 s | 16207 s, +4.7 % |
| Task wall time / CPU time | 1.008 | 1.007 |

Over-provision is defined as in `docs/methodology/phase1-collection-results.md`: limit − anon peak
over succeeded attempts; the percentage is the mean of the per-attempt ratio to the anon peak.

## Reading

- **Memory:** Predictive allocated less and wasted less, with no OOM, on inputs the model was fitted on.
- **Throughput did not improve.** A third Pod fitted only in rounds 1 and 2. In round 3 the next
  three decisions summed to 5661 MiB (1871 + 1887 + 1903, `decisions.jsonl`) against about
  5659 MiB free. Tasks run in input order, which for this set is roughly ascending size, and
  admission does not reorder to fill gaps.
  - *Where 5659 MiB comes from:* free Allocatable is **not recorded** in the run files. 5659.5 MiB
    is derived: agent Allocatable 5828050Ki = 5691.5 MiB (`run.json`, `host_spec.nodes`) minus the
    32Mi request of node-exporter, the only other Pod on the agent (`cluster/monitoring-values.yaml`,
    `prometheus-node-exporter.resources.requests.memory`). It agrees with what the engine did:
    replaying admission with 5659.5 MiB reproduces every launched/deferred action of the run,
    while the full 5691.5 MiB would have launched the third Pod of round 3. (An earlier version of
    this sentence said 5662 MiB.)
- **Total time was slightly longer despite one round less.** Per-task CPU time was higher in the
  Predictive run (mean ratio per task 1.05, range 0.99–1.16) while anon peaks agreed within about
  3.3 MiB. The cause is not identified; the runs differ in date, kernel and commit.
- **Less headroom more often:** 14 attempts below 150 MiB against 7. 12 attempts were capped at the
  resolved 2560 MiB (7 of them below 150 MiB, smallest 78.3 MiB, the 3,400,184 bp bin); among the 48
  uncapped attempts 7 were below 150 MiB (smallest 137.2 MiB). No input fell back to the NA value.

## Limits

- In-sample, margin selected after a smoke result, synthetic inputs from 4 overlapping real bins
  (`phase1-collection-results.md`, limitations), one host, one run per strategy.
- "No eviction / MemoryPressure" rests on attempt statuses and the absence of `events.jsonl`; the
  node condition is read once per round and `make dataset` does not check it.
- A different `engine.max_attempts` did not matter here only because neither run had an OOM.
