# Predictive strategy: memory margin, smoke runs on the 4 real bins

Command: `make run WORKLOAD=checkm2 STRATEGY=predictive INPUT='bins/*.fa'`. Model:
`ml/models/linear_total_length.json`. The two semibin2 bins are shorter than the model's valid range
and got the resolved 2560 MiB in both runs; the rows below are the two bins sized by the model.

| Run | Margin | Bin | Predicted (MiB) | Limit, attempt 1 (MiB) | Attempt 1 | Anon peak of the succeeded attempt (MiB) |
|---|---|---|---|---|---|---|
| `20261204t211617z-d25a` | 64.2 (model) | metabat2_rice_ce1_bin1 | 1928.8 | 1993 | **oom** | 1993 (attempt 2, 2392) |
| `20261204t211617z-d25a` | 64.2 (model) | metabat2_rice_medium_bin1 | 2022.1 | 2087 | **oom** | 2084 (attempt 2, 2505) |
| `20261205t041631z-2202` | 200Mi | metabat2_rice_ce1_bin1 | 1928.8 | 2129 | succeeded | 1990.5 |
| `20261205t041631z-2202` | 200Mi | metabat2_rice_medium_bin1 | 2022.1 | 2223 | succeeded | 2075.3 |

- **Margin 64.2 MiB: OOM on 2 of 2 first attempts** (run `d25a`). Both were retried with the OOM bump
  and succeeded.
- Likely cause (inferred from these numbers, not isolated by an experiment): the anon peak was about
  as large as the limit, leaving about 0 and 3 MiB for the non-anon memory the limit also counts.
  The model's margin was derived from errors in predicting the anon peak only.
- **Margin 200 MiB was chosen after seeing this result.** In run `2202`: 4 of 4 tasks succeeded in
  4 attempts, no OOM; limit minus anon peak was about 138 and 148 MiB for the two model-sized bins.
- **Limits:** 200 MiB rests on one run of 2 model-sized bins. It is not a validated margin and these
  two bins cannot serve as an independent test of it. The smallest margin that avoids OOM was not
  searched for.
- Runs `2202` and `e777` set it per run (`PARAMS="predictive.margin=200Mi"`). Since 2026-12-06
  200Mi is also the config default (`config/strategies.yaml`); the model file still holds
  `margin_mib` 64.2; `PARAMS="predictive.margin=64.2Mi"` reproduces run `d25a`'s margin.
