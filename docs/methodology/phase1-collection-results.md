# Phase 1 collection results

Raw material for progress report #1. Three runs on the CheckM2 workload (`--lowmem`, 1 CPU per
task, agent node 6g, warm-up on). Definitions: `docs/glossary.md`; method and limits:
`docs/methodology/measurement.md`. All three ran at commit `7f29ad5` with a clean tree, and each
passed `make dataset` (re-run on 2026-11-21: exit 0).

## Summary table

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Strategy | NA | NA, 2560Mi, `engine.max_attempts=1` | VPA-analog |
| Inputs | 100 copy bins | 60 generated bins (0.50–3.40 Mbp) | 100 copy bins |
| Run id | `20261117t144835z-b015` | `20261117t212859z-034a` | `20261118t032242z-c3dc` |
| Tasks / attempts / rounds | 100 / 100 / 50 | 60 / 60 / 30 | 100 / 100 / 50 |
| Wall time | ≈ 3 h 18 min (3.306 h) | 2 h 12 min | 3.323 h |
| Succeeded | 100 | 60 | 100 |
| OOM | none | none | none |
| `cpu_governor` | performance | performance | performance |
| Evicted / MemoryPressure | none seen¹ | none seen¹ | none seen¹ |

¹ No `events.jsonl` was written and every attempt is `succeeded`. `make dataset` does **not** check
this itself (`measurement.md`, section 6).

### Run 1: NA over the copy bins (run-to-run variation)

- 25 copies of each of the 4 real bins. Anon peak per real bin (range over its 25 copies):
  1412.6–1418.4 / 1437.9–1442.1 / 1992.2–1996.2 / 2071.9–2081.7 MiB. Std per bin: 0.98–1.75 MiB.
- CPU time std per bin: 1.66–5.70 s.
- Wall time and CPU time per task each fell by 1.3–2.3 % over the course of the run (mean of the
  first 5 vs the last 5 copies), in the same direction for every bin; their ratio stayed within
  ±0.2 % (−0.18 / −0.14 / +0.10 / +0.01 %). Recomputed from `attempts.jsonl` (`wall_ns`,
  `usage_usec`) on 2026-12-06; an earlier version wrongly said the ratio fell by 1–2 %.

### Run 2: NA over the generated bins

- NA at 2560Mi, parallelism 2, one attempt per task. No OOM, so the planned re-run at 3Gi was not needed.
- Anon peak min / median / max: **1444.6 / 2093.2 / 2483.7 MiB**.
- Smallest margin (limit − anon peak): **76.3 MiB** (the 3,400,184 bp bin). **7 bins** have a margin below 150 MiB.
  The largest generated bins are close to the NA limit.
- `pre_total_length` vs anon peak: Pearson **0.9879**, Spearman **0.9996**.
- Wall time 181.3–325.1 s per task; CPU time 179.8–323.0 s.

### Run 3: VPA-analog over the copy bins

- Decided memory: **2560 MiB** in rounds 1–3 (cold start, 6 tasks), then **2422 MiB** from round 4.
- Parallelism **2** in every round: three Pods of 2422 MiB do not fit the free Allocatable of the agent.
- Mean over-provision (limit − anon peak): **699.1 MiB (44.9 %)**; run 1 (NA): **828.7 MiB (52.6 %)**.
- Wall time 3.323 h against 3.306 h for run 1.
- Anon peak per bin matches run 1 within about 2 MiB.

## Conclusions that can be reported

1. **The measurement is repeatable.** The same input gives an anon peak within a few MiB
   (std ≤ 1.75 MiB over 25 copies), and run 3 reproduces run 1 within about 2 MiB, so the target
   is a stable property of the input (on this host, with the 0.5 s sampling).
2. **Memory need depends on input size inside the tested range.** On the generated bins
   `pre_total_length` and anon peak correlate strongly (Pearson 0.9879, Spearman 0.9996). That
   supports the proposal's hypothesis that per-input prediction is possible, for this workload and
   range. It is not evidence that a model generalises (see limits).
3. **NA at 2560Mi never OOM-killed anything**, but its margin is only 76.3 MiB on the largest
   generated bin; 7 of 60 bins have less than 150 MiB.
4. **The VPA-analog reduces the decided memory by about 5 %** (2422 vs 2560 MiB) and the mean
   over-provision from 828.7 to 699.1 MiB on the copy bins. On this machine it does **not** raise
   parallelism or throughput (3.323 h vs 3.306 h): the agent fits two tasks at either size.
   The hypothesis that sizing **per file** (Predictive) fits a third task is untested: Phase 2.
5. **No censored rows came from the collection runs.** All 260 attempts are `succeeded`. OOM rows
   exist only as unit-test fixtures and in the dummy smoke runs; the forced-OOM acceptance run is
   not done (`phase1-acceptance.md`).
6. **Admission stops at the first decision that does not fit.** The engine admits decisions in plan
   order and defers the rest to the next round; it never reorders a plan to fill a gap.
7. **The target is the sampled anon peak**, a lower bound of the true peak (0.5 s sampling), not
   `memory.peak`.

## Limitations (state them with the results)

- **Low diversity of real inputs.** There are 4 real bins, they overlap (both SemiBin2 bins are
  contained in `metabat2_rice_medium_bin1`), and the copy bins add repeats, not new inputs: runs 1
  and 3 have 4 distinct feature vectors.
- **One biological source.** All generated bins are subsamples/merges of the same 4 bins; they are
  not biologically realistic and are valid only for studying resource use.
- **`input_group` is weak against overlap.** It is the sha256 for every input (generated bins are not
  grouped by `source_bins`), so it keeps only byte-identical files together and does not stop overlapping content from landing on both sides of a split.
- **Trustworthy range 0.5–3.4 Mbp.** Behaviour outside it is unknown; above ≈ 3.9 Mbp the pilot
  showed a different (plateau) behaviour caused by repeated contigs, and 5–6 Mbp bins were flat.
- **ML is a proof of concept.** Any model on this data validates the pipeline, not a general claim.
- **Single host, one run per condition.** One machine (SELinux enforcing, CPU not isolated); no
  repeats of runs 2 and 3, so there is no run-to-run variation estimate for them.
- **The target is a lower bound** (sampled every 0.5 s; excludes shmem and kernel memory).
- **"No eviction / no MemoryPressure"** rests on the absence of `events.jsonl` and on all rows
  being `succeeded`; it is not enforced by a dataset check, and the node condition is read once per
  round (`measurement.md`).
- **Nothing here tests Predictive or HPA-analog**; both are definitions only (Phase 2).
