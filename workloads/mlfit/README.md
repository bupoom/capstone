# mlfit: small scikit-learn fit per CSV dataset (second reference workload)

Purpose: show that the scaling engine (`src/scaler/`) is workload-agnostic. checkm2 has FASTA
input and a large shared database; mlfit has tabular CSV input, no shared data and a different
memory/CPU pattern: both scale with rows x columns of one file. The engine was not edited for it.

One CSV file = one task = one Pod (flat DAG, 1 CPU, 1 thread). The task reads the file with
pandas, treats the last column as a binary label, splits 80/20 (`random_state=42`), fits
`HistGradientBoostingClassifier(max_iter=100, early_stopping=False, random_state=0)` and prints
`MLFIT_REPORT<TAB>rows=..<TAB>cols=..<TAB>accuracy=..<TAB>n_iter=..`.

## Contents

```
workloads/mlfit/
├── Dockerfile          python:3.12-slim-bookworm (digest) + numpy 2.5.5, pandas 3.1.2, scikit-learn 1.9.1
├── train.py            entrypoint inside the image
├── workflow.yaml       workload spec for the engine
├── features.py         pre-run features: file_size_bytes, n_rows, n_cols (stdlib only)
├── posthoc.py          parses MLFIT_REPORT from the Pod log (rows, cols, accuracy, n_iter)
├── tools/make_dataset.py  deterministic synthetic dataset generator
├── DATA.md             generator command, seed, manifest, calibration numbers
└── generated_data/     output of make_dataset.py (not in git, see .gitignore)
```

## Run

```bash
.venv/bin/python workloads/mlfit/tools/make_dataset.py --out workloads/mlfit/generated_data/default   # ~5 min, 4.4 GB
make build WORKLOAD=mlfit
make run WORKLOAD=mlfit STRATEGY=na INPUT='generated_data/default/ds_*.csv'
make dataset RUN=<run-id>
```

`INPUT` is relative to `WORKLOAD_DATA_DIR/mlfit` (the `inputs` volume).

## Limitations

- Synthetic Gaussian features with a noisy linear label; not realistic, valid only for studying
  resource use.
- Binary classification only, one model type, fixed `max_iter`; wall time and memory depend on
  rows x columns, not on the data's difficulty.
- `n_cols` (feature) is the number of CSV header columns, i.e. features + 1 label.
- The engine's `predictive` strategy uses a model trained on checkm2 features
  (`ml/models/linear_total_length.json`); it does not apply to mlfit.
