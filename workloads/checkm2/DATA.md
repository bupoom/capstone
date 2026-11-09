# CheckM2 workload data

The data is **not in git** (see `.gitignore`), and it is not baked into the image
(`.dockerignore`). It lives next to this file:

```
workloads/checkm2/
  checkm2_database/CheckM2_database/uniref100.KO.1.dmnd   3,082,500,605 bytes (~2.9 GiB)
  bins/                          4 real genome bins (FASTA, ~4.2 MB)
  synthetic_bins_for_scaling/    100 FASTA files (~105 MB), copies of the 4 real bins
```

The database is mounted read-only at `/database` at run time.

> **Note:** the 100 files in `synthetic_bins_for_scaling/` are byte-identical
> copies of the 4 real bins in `bins/` (25 copies each, mapping below). They add
> queue depth, not new inputs: any dataset built from them has only 4 distinct
> feature vectors.

## Verify

```bash
cd workloads/checkm2
sha256sum -c DATA.sha256
```

`DATA.sha256` lists all 105 files. The key ones are:

| File | sha256 |
|---|---|
| `checkm2_database/CheckM2_database/uniref100.KO.1.dmnd` | `aff3badcd2bd389539e833b5a0d446c13fb257d71abcb6c73fac38e8ab070acb` |
| `bins/metabat2_rice_ce1_bin1.fa` | `a083e5271536005394bde5e7d48e68119bffb86d7ba1bed6f7cf83f0f568e696` |
| `bins/metabat2_rice_medium_bin1.fa` | `bcf0e7f637c023c6e15681a0cc806138cd207a7a9ef3a709b44690c8b716acd9` |
| `bins/semibin2_rice_medium_bin1.fa` | `35283262826212409b815cf2857821f7361c2e119757d4dc9960305a69162410` |
| `bins/semibin2_rice_medium_bin2.fa` | `3f35029b4c93afec0b96161d47885d379e59f5d0e565cf025a878103ee2e8f0e` |

## The bins

| Bin | Contigs | Total length (bp) | GC | N50 | Longest contig |
|---|---|---|---|---|---|
| `metabat2_rice_ce1_bin1` | 609 | 1,562,239 | 0.678 | 2,475 | 5,410 |
| `metabat2_rice_medium_bin1` | 698 | 1,837,945 | 0.680 | 2,545 | 7,170 |
| `semibin2_rice_medium_bin1` | 133 | 428,652 | 0.687 | 3,095 | 7,170 |
| `semibin2_rice_medium_bin2` | 146 | 463,394 | 0.676 | 3,083 | 5,830 |

The bins come from rice rhizosphere metagenomes (NCBI BioProject PRJNA632564),
binned with MetaBAT2 and SemiBin2. See `README.md` in this directory.

**Synthetic bins are exact copies, not new data.** `bin_synth_N.fa` is
byte-identical to real bin number `((N-1) mod 4) + 1`, in this order:
`metabat2_rice_ce1_bin1`, `metabat2_rice_medium_bin1`,
`semibin2_rice_medium_bin1`, `semibin2_rice_medium_bin2`. Each real bin appears
25 times. They give queue depth, but only **4 distinct inputs** for a
prediction model.

## How to obtain

- **Database:** the CheckM2 DIAMOND database `uniref100.KO.1.dmnd`, used with
  CheckM2 1.0.2. CheckM2 can download it itself (`checkm2 database --download
  --path <dir>`, from Zenodo). After downloading, check that the sha256 matches the
  one above. If it doesn't, it is a different database version and the
  results are not comparable.
- **Bins:** TODO, not recorded yet: the exact download/binning procedure for the 4 bins.
  Until it is, the checksums above are the only identity of these inputs.
