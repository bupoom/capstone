# mlfit data

The data is **not in git** (`workloads/mlfit/.gitignore` ignores `generated_data/`; it is also
excluded from the image by `.dockerignore`). It is fully generated; nothing is downloaded.

## Generate (default set: 24 files, 4.4 GB, ~5 min)

```bash
.venv/bin/python workloads/mlfit/tools/make_dataset.py --out workloads/mlfit/generated_data/default
# = --seed 42 --count 24 --min-rows 60000 --max-rows 1100000 --min-cols 10 --max-cols 60
```

Needs numpy (the repo `.venv` has numpy 2.5.5; the generator is not stdlib-only). Each file has its
own `numpy.random.Generator` seeded from `sha256("<seed>:ds-NNN")`; the same seed gives the same
sha256 (tested for tiny sets in `tests/test_mlfit_workload.py`; byte-identity across numpy versions is
not guaranteed, so the manifest below pins the numpy 2.5.5 output). Rows are spread evenly over
[min-rows, max-rows]; the column count of each file is drawn from [min-cols, max-cols], so rows and
cols are not perfectly correlated. Columns in `manifest.csv`: `file,rows,cols,seed,sha256`
(`cols` = feature columns; the CSV has `cols + 1` columns, the last one is the label).
The run's `pre_n_cols` counts header columns, so it is `cols + 1`.

## Calibration (plain `docker run`, 4 GiB limit, 1 CPU, no wrapper; anon polled from the cgroup every 0.2 s)

| Data | Anon peak | Wall |
|---|---|---|
| 20,000 x 10 | 109 MiB | 2.2 s |
| 100,000 x 60 | 252 MiB | 6.2 s |
| 400,000 x 60 | 735 MiB | 18.2 s |
| 1,000,000 x 60 | 1832 MiB | 40.8 s |
| ds_000 (60,000 x 34) | 157 MiB | 4.8 s |
| ds_012 (602,609 x 58) | 1103 MiB | 30.3 s |
| ds_023 (1,100,000 x 56) | 1891 MiB | 44.6 s |

Roughly 26 bytes per cell (rows x cols) above a ~100 MiB Python + pandas base. The range
60,000-1,100,000 rows was chosen for ~150 MiB .. ~2000 MiB and <= ~90 s per task. In the cluster
(run `20261206t102204z-9a1c`, NA, 2560Mi) the measured `target_anon_peak_bytes` was
157.7 / 561.8 / 1663.3 MiB (min / median / max); the largest one is lower than in the docker poll,
the two measurements were not made the same way. The workflow timeout is 180 s (slowest ~45 s x 3, rounded).

## Manifest (`generated_data/default/manifest.csv`)

```csv
file,rows,cols,seed,sha256
ds_000.csv,60000,34,42,d2aab969691080c134798d78709ae1958cf5c3652203f580a42a77f27f5330b4
ds_001.csv,105217,32,42,90245fa01e0ed3986ce5cb1abc7173bc20a634f8745e7e0446d7f2a700579a89
ds_002.csv,150435,55,42,7d88f6c1a54d8ea9d854a52be34cb2bc738633b519e8d19c4c5033bb38eb574e
ds_003.csv,195652,44,42,d7993c739259a757a4373a9e7790b39008748c82779f20b6e84e498bd6c175a0
ds_004.csv,240870,41,42,079d1ebf980fe5072d97310332f11a3a43a1a48f97c9b74abfad11d71cf2507a
ds_005.csv,286087,46,42,72af5a328f30b06ef93bc898b8307fd0e11d9bfee39056238b002a6e78ecb7b2
ds_006.csv,331304,52,42,097a6d562dbcb66daacc7982702b24a46702f10d032e85c1370040391990caac
ds_007.csv,376522,34,42,bb49204c9098734d96285a6e5003f6c3ff106efcd3029aa52060cb326255e610
ds_008.csv,421739,40,42,70453e2fa7f4d7698389808795deefbfd254c398a1c5574de0a581e79cd5ff35
ds_009.csv,466957,14,42,eadab19a543a1c6b72add2d2fa1e186824830e30f37fa4c15325571e5746f1e0
ds_010.csv,512174,32,42,9ccffe354c885a31772565a5ef20d0e9ce0e4c1c33b4ca13cc6947114b574fc2
ds_011.csv,557391,46,42,4a54110024b8b9257ef7007c0a7aeaaffb00c362c68614be22470e7be64e9bca
ds_012.csv,602609,58,42,a8fd4ed49301116f9e89108abbf7c978dd46d486e55aa41db926201305f6c8e2
ds_013.csv,647826,13,42,7852bad6f81b43c77204e55f22c921147eef71097fa80a08c71a664c565a815d
ds_014.csv,693043,34,42,4bd5befbfb4f6cfea6afb5a2d01774396829495984893d04aefb51cc0457e6e6
ds_015.csv,738261,34,42,01be93c184c50bb1f81b12feba67e6f35d78ac25ce0e3cb68a57d36f17198aff
ds_016.csv,783478,58,42,acbf8a557929b53072f29f9422025d80c227b5a8c320915f0776c02001168fb2
ds_017.csv,828696,51,42,37d3a9b9dcecbd59a420896824e8ecdbc7b2993103cb3c503fc96bfffeb1cd8b
ds_018.csv,873913,16,42,2aa80fcb5bac0eb92443af4ef52f11189c0e293c43dca0bf701ab945e93a1b8a
ds_019.csv,919130,37,42,6e36e3b7c127c095acefe570d7e57bfbdb11c89a0b73c298df2cb1003ba22bbf
ds_020.csv,964348,51,42,db472ca40939f0796f838262788a8f88165a8055caf4459647766d55864d5abf
ds_021.csv,1009565,44,42,3f78a3cc2460c212e72cb7c98fc6dbb3d29a0da2e5026c40a1bc716bfafc227f
ds_022.csv,1054783,21,42,0a72e1da9f50f538907961834dd1c6d720eec1d90f7565fcf2b06ab541120263
ds_023.csv,1100000,56,42,3a02d7853a6f54ce0e4ef89e1edf5205e1968fda7b7b5b05c8099b1dc4199ec0
```

## Runs on this set (2026-12-06, same 24 files, files run in name order = ascending rows)

| Run | Strategy | Result |
|---|---|---|
| `20261206t102204z-9a1c` | na (2560Mi, parallelism 2) | 24/24 succeeded, 24 attempts, no OOM |
| `20261206t102833z-319f` | vpa | 15 succeeded, 9 tasks failed after 3 OOM attempts; 49 attempts, 34 OOM; decided memory 561..2560 MiB (median 770), parallelism 2 -> 7 |

The VPA result is for this ordering only: the first rounds teach it small peaks, so the large
files that come later start under-provisioned and exhaust `engine.max_attempts=3`.
