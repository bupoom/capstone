# Synthetic range pilot [r3.2]

Why: gate run 20261112t212009z-5b68 (10 bins, 5.1–6.0 Mbp) gave anon peak 2202–2215 MiB for CDS 6455–7595.

## Step 1: existing data (NA, anon peak)
| Input | Total bp | CDS | Peak MiB |
|---|---|---|---|
| 4 real bins | 0.43–1.84 M | 509–2338 | 1416–2075 |
| 10 synthetic (gate) | 5.12–6.00 M | 6455–7595 | 2202–2215 |

From 2338 CDS to 6455+ CDS the peak rises by only ~130 MiB, against ~660 MiB between 509 and 2338 CDS: it flattens somewhere above ~2.3k CDS, and the gate bins sit on the plateau.

## Pilot: 8 bins, 0.5–4.5 Mbp (run 20261113t075717z-98a0, NA 2560Mi, 2 Pods)
`make_synthetic.py set --bins bins --out generated_bins/pilot --seed 42 --count 8`

| Bin | Total bp | CDS | Peak MiB | Wall s |
|---|---|---|---|---|
| syn_000 | 500,632 | 641 | 1445 | 222 |
| syn_001 | 1,072,636 | 1343 | 1767 | 257 |
| syn_002 | 1,643,518 | 2080 | 2010 | 308 |
| syn_003 | 2,216,229 | 2787 | 2076 | 332 |
| syn_004 | 2,786,654 | 3516 | 2272 | 374 |
| syn_005 | 3,358,540 | 4212 | 2360 | 400 |
| syn_006 | 3,928,776 | 5007 | 2443 | 404 |
| syn_007 | 4,501,535 | 5717 | 2194 | 745 |

Correlation of peak (all 8): length Pearson 0.870 / Spearman 0.857; CDS 0.867 / 0.857.
Excluding syn_007: length 0.971 / 1.000; CDS 0.969 / 1.000.

Peak rises monotonically to 3.9 Mbp (~5000 CDS), then syn_007 (4.5 Mbp, contigs repeated, 2 copies) drops to the ~2200 MiB plateau and its wall time jumps to 745 s, like the 5–6 Mbp gate bins (~745 s). That points to a regime change in CheckM2 between ~5000 and ~5700 CDS (not investigated; no tuning done). One bin per size, so run-to-run noise is not separated.

## Cause of the syn_007 drop and the new default range [r3.2]
The pilot generator (no dedupe) repeated contigs once the target exceeded the summed length of the 4 real bins (4,292,230 bp); syn_007 (4,501,535 bp) has 78 contigs with a `__copy2` header. Also, the real bins overlap: both semibin2 bins are entirely contained in metabat2_rice_medium_bin1, so the unique-sequence pool is only 3,400,184 bp. Merges of 3 or more bins above ~1.84 Mbp (syn_003 onward in the pilot) already contained byte-identical contigs under different headers (127-357 per bin). Repeated content is therefore a plausible reason for syn_007 falling to the plateau and its 745 s wall time, but the cause in CheckM2 was not tested.

New defaults: `--max-bp 3400000` (largest no-repeat value, below the 4000000 cap), `merge` pools unique sequences, seed 42. The pilot peaks above 3.4 Mbp (2272-2443 MiB at 2.8-3.9 Mbp) were measured on bins with duplicated sequence, so they may not carry over to the deduplicated bins.

## Validation on deduplicated bins [r3.2] (gate run 20261113t161528z-23bb)
`make run WORKLOAD=checkm2 STRATEGY=na INPUT='generated_bins/default/syn_05*.fa'`: the 10 largest bins of the new default set, NA 2560Mi, 2 Pods, warm-up on, `agent-memstat.sh` every 5 s, machine otherwise idle. All 10 tasks succeeded (1 attempt each), no `events.jsonl` (no eviction, no MemoryPressure), `make dataset` passed (10 rows, `anon_peak_source=wrapper`). Node cgroup `memory.events`: `oom`/`oom_kill` unchanged between first and last sample (4/16, from before the run).

| Bin | Total bp | Contigs | Peak anon MiB | Wall s | Margin to 2560 MiB |
|---|---|---|---|---|---|
| syn_050 | 2,959,139 | 1143 | 2372.8 | 450 | 187 |
| syn_051 | 3,010,475 | 1161 | 2385.6 | 451 | 174 |
| syn_052 | 3,059,045 | 1175 | 2400.1 | 432 | 160 |
| syn_053 | 3,105,340 | 1190 | 2414.8 | 432 | 145 |
| syn_054 | 3,155,196 | 1215 | 2429.5 | 460 | 131 |
| syn_055 | 3,204,015 | 1232 | 2440.8 | 466 | 119 |
| syn_056 | 3,254,783 | 1251 | 2455.0 | 401 | 105 |
| syn_057 | 3,302,618 | 1271 | 2460.8 | 401 | 99 |
| syn_058 | 3,352,816 | 1290 | 2469.1 | 501 | 91 |
| syn_059 | 3,400,184 | 1307 | 2482.8 | 501 | 77 |

Peak min / median / max: 2372.8 / 2435.1 / 2482.8 MiB. Peak is monotonic in total length (Spearman 1.000, Pearson 0.995), about +0.25 MiB per kbp (~110 MiB over 440 kbp).

Against the pilot (duplicated sequence): pilot syn_004 (2.79 Mbp) 2272 MiB / 374 s, syn_005 (3.36 Mbp) 2360 MiB / 400 s. The deduplicated bins of similar size (2.96 and 3.35 Mbp) peak about 100-110 MiB higher (2373 and 2469 MiB) and take about 450-500 s instead of 374-400 s. So duplicated sequence lowered peak and time somewhat, but not to the plateau seen at 4.5 Mbp, and the pilot's 745 s was not reproduced. Wall times are not strictly monotonic (two Pods run in parallel and share the node).

Margin below 150 MiB: syn_053 to syn_059 (7 bins; 77 MiB at syn_059, the largest). None reached the limit. Because the default set tops out at 3.4 Mbp, the largest bins use ~97% of the 2560 MiB limit: an OOM in the full collection run is possible only at the top of the range, and run-to-run variation (not measured here) is the main uncertainty. No tuning was done.

