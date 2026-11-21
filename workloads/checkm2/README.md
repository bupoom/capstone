# CheckM2 genome quality assessment (reference workload)

Assesses genome bin quality. Input: one bin FASTA file. Output: one row of
completeness/contamination estimates.

CheckM2 calls genes on each bin (Prodigal), searches them against a reference
protein database (DIAMOND), and feeds the resulting gene content into a trained
model that predicts completeness (fraction of expected gene content present)
and contamination (signal of more than one organism's sequences in the same bin).

## Scaling characteristics

Each bin is assessed independently: no shared state, no ordering dependency
between bins. One bin = one task = one Pod (a flat DAG).

- **Always run with `--lowmem`** (in the command template). Default mode
  needs more than 5.5 GiB per task and does not fit the 6g agent; with `--lowmem`
  one task needs 1.4–2.2 GiB anon. Numbers: `docs/methodology/step0-findings.md`.
- Single-threaded and CPU-bound (`--threads 1`): 1 CPU per task.
- Reading the ~2.9 GB database fills the page cache, which is charged to the
  container, so `memory.peak` reaches the limit whatever the real need.
  Size by the anon peak instead.

## Contents

```
workloads/checkm2/
├── Dockerfile             image: CheckM2 1.0.2, DIAMOND 2.0.4, Python 3.8 (pinned, see below)
├── conda-linux-64.lock    exact conda packages (URLs + md5) installed into the image
├── process_one_bin.sh     entrypoint: one bin, extra args passed to `checkm2 predict`
├── workflow.yaml          workload spec for the engine (src/scaler/spec.py)
├── features.py            pre-run input features (FASTA only)
├── tools/make_synthetic.py  deterministic synthetic input generator
├── DATA.md, DATA.sha256   data checksums, provenance, generated sets
├── bins/                  4 real genome bins                     (not in git)
├── synthetic_bins_for_scaling/  100 byte copies of the 4 bins   (not in git)
├── generated_bins/        output of make_synthetic.py            (not in git)
└── checkm2_database/      DIAMOND database, ~2.9 GB              (not in git)
```

## Build and run

```bash
make build WORKLOAD=checkm2     # build, import into the agent node only, record image identity
```

The build is reproducible: the base image is pinned by digest and Miniforge by
version + sha256 (`cluster/versions.env`, passed as build args), and the conda
environment is created from `conda-linux-64.lock` without a solver. The lock
was taken from the image measured in Step 0, so the package set is identical.

In the cluster, the data comes from `WORKLOAD_DATA_DIR` (default: `workloads/`),
mounted read-only into the agent. `workflow.yaml` mounts:

| Volume | Source (under `WORKLOAD_DATA_DIR`) | In the Pod |
|---|---|---|
| `database` | `checkm2/checkm2_database` | `/database` (read-only) |
| `inputs` | `checkm2` | `/data` (read-only), e.g. `/data/bins/x.fa` |
| `output` | emptyDir | `/output` |

The task fans out over `bins/*.fa` by default; an input glob relative to
`WORKLOAD_DATA_DIR/checkm2` (e.g. `synthetic_bins_for_scaling/*.fa`,
`generated_bins/default/*.fa`) replaces it.

Plain Docker, for debugging. On an SELinux host, add `--security-opt label=disable`
to this test container only:

```bash
docker run --rm -v "$PWD/checkm2_database:/database:ro" -v "$PWD/bins:/data:ro" \
    -v /tmp/out:/output capstone/checkm2:0.1.0 /data/metabat2_rice_medium_bin1.fa --lowmem
```

## Output

`process_one_bin.sh` writes `/output/<bin>_result.tsv` and prints the same
report to stdout, each line prefixed `CHECKM2_REPORT<TAB>` (header + one row),
so it can be read back from the Pod log. These are **post-hoc** values (CheckM2
outputs such as `Total_Coding_Sequences`): they may be stored for analysis but
are never model features.

## Features (`features.py`)

`file_size_bytes`, `n_contigs`, `total_length`, `gc_content` (G+C over A+C+G+T),
`n50`, `longest_contig`. All are computed from the FASTA file before the task
runs. The predicted protein count (post-hoc, a CheckM2 output; not a feature) was the strongest signal in Step 0, but it needs a
gene caller. A pre-run Prodigal step is an option for Phase 2.

## Synthetic inputs (`tools/make_synthetic.py`)

The 4 real bins are too few and too alike to train or validate a model (see
`DATA.md`). The generator makes new bins from them by **subsampling** contigs
or **merging** 2–4 bins, deterministically (`--seed`). Its `manifest.csv`
records every file's method, sources and sha256.

**These bins are not biologically realistic.** Completeness and contamination
of a subsampled or merged bin are meaningless. Above 4.29 Mbp (all 4 real bins
together) a merge repeats contigs (at most 2 copies). The bins are valid only for
studying resource use against input size.
