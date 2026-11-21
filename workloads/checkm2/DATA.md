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

### Provenance (A15)

Only what the file names say is recorded here. Nothing else about the origin of the bins is
documented anywhere in this repository.

| Bin | Binning tool (from the name) | Sample token (from the name) | Other name tokens |
|---|---|---|---|
| `semibin2_rice_medium_bin1` | SemiBin2 | `rice` | `medium`, `bin1` |
| `semibin2_rice_medium_bin2` | SemiBin2 | `rice` | `medium`, `bin2` |
| `metabat2_rice_ce1_bin1` | MetaBAT2 | `rice` | `ce1`, `bin1` |
| `metabat2_rice_medium_bin1` | MetaBAT2 | `rice` | `medium`, `bin1` |

- The meaning of `medium` and `ce1` (assembly, sample or parameter set?) is not known.
- The contigs of both SemiBin2 bins are contained in `metabat2_rice_medium_bin1` (measured with
  the generator tooling, see below), so the 4 bins are not independent inputs.
- An earlier version of this file said the bins come from "rice rhizosphere metagenomes (NCBI
  BioProject PRJNA632564)". No source for that statement is recorded in the repository, so it is
  **not repeated here** until the owner confirms it.

TODO(owner): ยืนยันแหล่งตัวอย่าง/วิธีเก็บ/สิทธิ์ใช้ข้อมูลกับผู้สนับสนุน genomics
(sample source, how the sample was collected, assembler and binning commands and versions,
whether the data may be used and shared, and whether `rhizosphere` / `PRJNA632564` is correct).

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
- **Bins:** TODO(owner): the exact download/binning procedure for the 4 bins is not recorded
  (see "Provenance" above). Until it is, the checksums above are the only identity of these inputs.
- **Generated bins:** regenerate them with the command below. The output is byte-identical
  for the same seed and real bins, as the sha256 column of the manifest shows.

## Generated bins (`generated_bins/`, not in git)

Synthetic inputs made from the 4 real bins by `tools/make_synthetic.py` to widen
the range of input sizes (methodology and limits: `README.md`). **They are not
biologically realistic** and are valid only for studying resource use.

### Current default set [r3.2]: 0.5–3.4 Mbp

The gate run showed anon peak flat (≈ 2.2 GiB) for 5.1–6.0 Mbp bins, so the generator's defaults
are now `--count 60 --min-bp 500000 --max-bp 3400000` (seed 42). 3.4 Mbp is the unique-sequence
pool of the 4 real bins (3,400,184 bp), the largest size at which no contig repeats. The real bins
share contigs (both semibin2 bins are fully contained in metabat2_rice_medium_bin1: 892,046 bp,
279 contigs), so total length 4.29 Mbp overstates the pool. `merge` now pools contigs by sequence
hash. Per-bin table: `docs/methodology/default-set-r32.md`.

```bash
cd workloads/checkm2
python3 tools/make_synthetic.py set --bins bins --out generated_bins/default --seed 42
python3 tools/make_synthetic.py set --bins bins --out generated_bins/pilot --seed 42 --count 8  # pilot
```

Regenerating `generated_bins/default/` overwrites the r3.1 set; to keep it, use another `--out`.

### r3.1 default set (0.2–6.0 Mbp; superseded by 0.5–3.4 Mbp [r3.2], see below)

```bash
cd workloads/checkm2
python3 tools/make_synthetic.py set --bins bins --out generated_bins/default \
    --seed 42 --count 60 --min-bp 200000 --max-bp 6000000
```

- The 60 target lengths are spread evenly over 0.2–6.0 Mbp. 17 bins are subsamples
  of one real bin (targets up to 1.84 Mbp). 43 are merges of 2–4 bins. 18 of these
  exceed the 4.29 Mbp of all real bins together, so they repeat contigs (2 copies,
  headers suffixed `__copy2`).
- **Size range check:** before this range was fixed, the largest kind of bin was tested
  in the cluster. That was a 6.0 Mbp merge of all 4 bins with 2 copies, 7,663 predicted
  proteins (post-hoc, CheckM2 output): `merge --target-bp 6000000 --seed 42`, sha256 `54d5ba92…`. It ran
  `--lowmem` under a 4Gi limit with 1 CPU: anon peak 2209.5 MiB, CPU time 676 s, wall time
  679 s, no OOM.
- Same seed twice gives identical sha256 for all 61 files (60 bins + manifest).

Manifest (`generated_bins/default/manifest.csv`):

```csv
file,method,source_bins,fraction,target_bp,total_bp,n_contigs,copies,seed,key,sha256
syn_000.fa,subsample,semibin2_rice_medium_bin1,0.4730,200000,202736,62,1,42,set-000,33f69e6e213e43c88aa451ba39bf984017eda8e1c560b6e30a6172deacb88c45
syn_001.fa,subsample,semibin2_rice_medium_bin2,0.6489,298305,300684,95,1,42,set-001,9dfb3177f7593beba023087490e514aecca08f7b004c3229ff7805dfa1737a23
syn_002.fa,subsample,semibin2_rice_medium_bin2,0.8569,396610,397062,125,1,42,set-002,bc5ba356545527afadd04cfc581d42e69af9641e061dcd25cbf3102ef0bd068f
syn_003.fa,subsample,metabat2_rice_ce1_bin1,0.3180,494915,496716,199,1,42,set-003,98bb113419036fc2053b6ae083834f6a7e3bcd679c5d70f34c7076cb5704a31c
syn_004.fa,subsample,metabat2_rice_ce1_bin1,0.3808,593220,594936,233,1,42,set-004,40425b57997630d7d7397a240844d90f1544cc649f30d43f732ddbc1371d3a54
syn_005.fa,subsample,metabat2_rice_medium_bin1,0.3768,691525,692488,258,1,42,set-005,ecd89a83a4e28469ff71e87b20111c697e887f037e6725e3abfa0119f526710e
syn_006.fa,subsample,metabat2_rice_medium_bin1,0.4304,789831,791105,297,1,42,set-006,8a4c46345f168defe15a9131f987471bd0e81432ab643268eae698ecef24f11f
syn_007.fa,subsample,metabat2_rice_medium_bin1,0.4833,888136,888233,335,1,42,set-007,c9d9a42f047755fe7959f44e8bcebaf22172b25df36491958392a0edfe30d757
syn_008.fa,subsample,metabat2_rice_medium_bin1,0.5367,986441,986494,370,1,42,set-008,c957cb1789bb8ed77224bae7c16e873730fc41d92d2dcbc4a25e1b8591240af5
syn_009.fa,subsample,metabat2_rice_ce1_bin1,0.6946,1084746,1085101,425,1,42,set-009,22a9306f2b9494e71778f1a708827d0fbb42b752ab70f3ad799dea6e3cac2f3d
syn_010.fa,subsample,metabat2_rice_ce1_bin1,0.7583,1183051,1184585,462,1,42,set-010,65aa4bbde894585a1d8735e1d683b23c919159b3a5d0b209617be2bec02dfc39
syn_011.fa,subsample,metabat2_rice_ce1_bin1,0.8212,1281356,1282862,497,1,42,set-011,12369478c961d061f4d156469e3d7892ec1aac2300ec6aaaaaa168d6f2b8b2d6
syn_012.fa,subsample,metabat2_rice_medium_bin1,0.7509,1379661,1380039,526,1,42,set-012,15aa4cf84d1115dcbc8f5f1aa599a208f5098e3344aa6de23422d9e45ee2e72c
syn_013.fa,subsample,metabat2_rice_medium_bin1,0.8045,1477966,1478674,563,1,42,set-013,95d3b464a6f1ebae9a2c4d186ec0037e20fa2bf89fcce7eff162f2cddc2fd6e7
syn_014.fa,subsample,metabat2_rice_medium_bin1,0.8587,1576271,1578175,597,1,42,set-014,bd549a3846f2a8ab7a678238bc0c5652a7adaab40bf85abfe1f428413a145e9d
syn_015.fa,subsample,metabat2_rice_medium_bin1,0.9115,1674576,1675334,637,1,42,set-015,f1ea61f731ca5c64335230c685098a5e279fa55d3903b047eea3d6864328831d
syn_016.fa,subsample,metabat2_rice_medium_bin1,0.9665,1772881,1776424,677,1,42,set-016,232aa36877ed9797d284768d5a209288a0da155ac4ef4933a99ebfc52dc11683
syn_017.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,1871186,1872275,693,1,42,set-017,7c06aba207b93ffeb1e6925c9c12931e6fec12336b839f69a259600c74fb7e58
syn_018.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1,,1969492,1970308,759,1,42,set-018,ff117d0f0dbf183a9217ef02b9378b27bc7569197bd07ae837141b337d242492
syn_019.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,2067797,2068986,772,1,42,set-019,d5b08208bb8738bbb42b48da80f4b9c385454cdfae08137e3746d714d4db9e6a
syn_020.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1,,2166102,2167252,815,1,42,set-020,82098ed7334dc12f1e5f53bc86d63c004303779ab97e7a575a6ab33897c34cf1
syn_021.fa,merge,metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,2264407,2265897,831,1,42,set-021,c9562ce1762f99c1faace5ae02e19f0875be52f573040a166f426b5601711f21
syn_022.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1,,2362712,2362732,882,1,42,set-022,de5267f97e83bbbf010c65d7b3fa2d6da840ce4a3a13386ac06bbacdfc0e1125
syn_023.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1,,2461017,2463298,924,1,42,set-023,68510d210d96ba916d5cf28763353b8100c6a1d49a9c26d0a57c69c0e8ab9bd9
syn_024.fa,merge,metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,2559322,2561412,914,1,42,set-024,714926e779f7b78fd22c5536848a3a0163832fa2e7d0003800753d20890a44ac
syn_025.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1,,2657627,2659758,1021,1,42,set-025,90d51407183c38f6c5d1942b2579cf8f68b7be7b5a74a96c4acb591bbe528109
syn_026.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,2755932,2756072,1016,1,42,set-026,a3242ebf94ee15a057694fd2973f727ea4905205e90013e6a8fc7499bce78bb2
syn_027.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1,,2854237,2855010,1074,1,42,set-027,a21cb16b967ea4944b10107686582db626e4eca50c58bcf0052e8c33f9971b19
syn_028.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,2952542,2952730,1097,1,42,set-028,0d3c0028f73e4c620ea764438ac88025c272d5d563f70f4d5ab18d4869d0390a
syn_029.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,3050847,3051562,1148,1,42,set-029,73d7cc0bd0cdc317f8ea1cab891ac376f4531725b7f2e4bae736a1f062894ce5
syn_030.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,3149153,3151206,1161,1,42,set-030,7f601ec9d22600802323d9d89530e603c1e65667ba88a88bc92eee32642114c6
syn_031.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1,,3247458,3248244,1224,1,42,set-031,9fd105515affacedc6a3e489d4034c30e71e58288bcc978ce82d54b5816fdf57
syn_032.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,3345763,3348180,1262,1,42,set-032,48fdda6b59ede423d72d2da9ca30e004ad484b121ae5715113f126e320f196ba
syn_033.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,3444068,3446067,1299,1,42,set-033,e4926e27fe7f8172a062845731fa348beebf40ef93f4544d3278f3dc6861471c
syn_034.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,3542373,3542466,1308,1,42,set-034,e61f07eb98ceb4640e2c519889d50a8b468c014d5affa433c6d7d22d3bfb8814
syn_035.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,3640678,3640767,1344,1,42,set-035,1d1151e4607fae719afbcdce2ce60aa8b436494d342cff7030ba797688fe3e3c
syn_036.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin2,,3738983,3739095,1406,1,42,set-036,bfbbdb7b8f973ddb1f18827dacc69016fb4ae924264387a343a8b723126d3e5b
syn_037.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,3837288,3838625,1423,1,42,set-037,69bdd0da0ac6ff3f4373cefadb975ee7342877a6023a9c76d92ef4941732b674
syn_038.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,3935593,3937893,1459,1,42,set-038,1c3438575029d4aa5282c9affb1658aedc83c86659467831b23ed46af84451cb
syn_039.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4033898,4037375,1494,1,42,set-039,561ae2106ab642690800dd24e91f52b2a22b125d2fccdd241769173ff33a049a
syn_040.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4132203,4133601,1529,1,42,set-040,10e3bbad2baf1cec3ff260fadebf64822476435c3daee47119672c2ddb1e3c47
syn_041.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4230508,4231215,1566,1,42,set-041,b5f3d9adc1ce0f42454fc0f7ecda39926c6190b80958acec341b975633244cf2
syn_042.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4328814,4330060,1600,2,42,set-042,f416616cbbc58cad80d39612463d18c6f0ffd031fdb1c1f3cd7fc1bc1777dd94
syn_043.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4427119,4427129,1636,2,42,set-043,d7ff3d0e7dd04f63559c4c912362c1fc3ba95b20c37f501d1f35d99e84d8a295
syn_044.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4525424,4525427,1673,2,42,set-044,4f90f7b896732be2430281ae3bf014302bab505a364ae7ab80fcc564c94b7417
syn_045.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4623729,4625457,1710,2,42,set-045,54f4104f96d9052065451164baa2dd14b4e4ffd2d547df18bf3eb126901fec1d
syn_046.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4722034,4724002,1742,2,42,set-046,792f57ef0d73612f29ce14cad7c186a44c27a4744631a646195ab74013873008
syn_047.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4820339,4821081,1783,2,42,set-047,d95ffd2e99d95bb8dfbcc8952ff8ba24f912bd26f591f0228a1d2bdae1de4817
syn_048.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,4918644,4919606,1817,2,42,set-048,3a7706204f4fbfe9d130452235224d65b4ff68257656d88113f0c8c8b90887e2
syn_049.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5016949,5017591,1855,2,42,set-049,51d0c4657aa75da186b78d8726f5c9d4d43888315dfacebc5c8458ca4fff9140
syn_050.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5115254,5116211,1885,2,42,set-050,4a57288ca89637a31b4f15ccea898a70a8877b392091c1c87099be76dd0b5b9f
syn_051.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5213559,5214898,1929,2,42,set-051,ab99948cd325ab94f7778f7c54ac21b7e6dc6e78ae8ce149b038b2454ce2b2c1
syn_052.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5311864,5312619,1962,2,42,set-052,3905e22c25a0a42067ed1083f584a1e6ad4d156361a1689e0c82f53c48ba3f7d
syn_053.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5410169,5412800,2005,2,42,set-053,21fa07ecb335b6383fdcd976b264a9e66c08cee4238b1fe15db3d8c3a08b3ba7
syn_054.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5508475,5508901,2033,2,42,set-054,931cfb818d18a60b9ae2acb377f3d029b609fdd4fa3518b07b769bb353d09697
syn_055.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5606780,5609626,2073,2,42,set-055,e8dd608d848b78c0f78418559bdfb16c9cc970f213cb76d067149dee2030a0f3
syn_056.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5705085,5705190,2098,2,42,set-056,495c606bbfad57f93a763e827235ce50f9de4cca1cccaee0e9f8db1bf734d43c
syn_057.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5803390,5804212,2144,2,42,set-057,634273c00a2fa50aaa49216940cd008c3778a20709d377587f65828cde81107a
syn_058.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,5901695,5902617,2184,2,42,set-058,70877e0adf0887de4ad067f547a180f6f9a54a8f4057a8f4f6cd9391db23134c
syn_059.fa,merge,metabat2_rice_ce1_bin1;metabat2_rice_medium_bin1;semibin2_rice_medium_bin1;semibin2_rice_medium_bin2,,6000000,6001416,2214,2,42,set-059,19fc0b218415c92740e14fff30e45e3b8a9a8885e88e0639bdfdb7cd2edf821a
```
