# CheckM2 Genome Quality Assessment — Standalone Package

## Overview

Assesses genome bin quality. Input: one bin FASTA file. Output: one row of
completeness/contamination estimates.

CheckM2 calls genes on each bin, searches them against a reference protein
database (DIAMOND), and feeds the resulting gene content into a trained
model that predicts completeness (fraction of expected gene content
present) and contamination (signal of more than one organism's sequences
in the same bin).

## Scaling characteristics

Each bin is assessed independently — no shared state, no ordering
dependency between bins. One bin maps to one pod. The database (~3GB) is **not** baked into the
image: it is mounted read-only at `/database` (see `DATA.md`).

## Contents

```
01-checkm2-standalone/
├── Dockerfile.checkm2-standalone  -- image: CheckM2 1.0.2, DIAMOND 2.0.4
├── process_one_bin.sh             -- entrypoint; assesses one bin
├── bins/                          -- 4 real genome bins (3 independent binning runs)
├── synthetic_bins_for_scaling/    -- 100 files, duplicated content, for queue-depth testing
└── checkm2_database/              -- reference database (~3GB, mounted read-only, not in git)
```

## Build

```bash
docker build -f Dockerfile.checkm2-standalone -t checkm2-standalone .
```

## Run

```bash
docker run --rm \
    -v /path/to/bins:/input \
    -v /path/to/output:/output \
    -v $(pwd)/checkm2_database:/database \
    checkm2-standalone /input/bin_name.fa
```

## Data

`bins/`: `metabat2_rice_medium_bin1.fa`, `metabat2_rice_ce1_bin1.fa`
(MetaBat2, two independent biological replicates), `semibin2_rice_medium_bin1.fa`,
`semibin2_rice_medium_bin2.fa` (SemiBin2, same sample as the first MetaBat2
bin). Rice rhizosphere data (BioProject PRJNA632564) — see the top-level
README's Dataset section.

`synthetic_bins_for_scaling/`: 100 copies of the same 4 bins, renamed.
Provides queue depth for scaling tests independent of real bin availability.

## Output

`process_one_bin.sh` writes `<bin_name>_result.tsv` per run. Concatenating
all output rows reproduces a batch quality report.
