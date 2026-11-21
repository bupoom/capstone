# Phase 1 Step 0 findings: CheckM2 bring-up

Measured 2026-11-09 with plain `docker run` on the development host, before any engine code.
These numbers sized the Phase 1 setup. They are **not** dataset rows: there is one run per
configuration and no run record.

## Setup

| | |
|---|---|
| Host | Fedora Linux 45 (native, **not WSL**), kernel 7.2.15, 8 cores, 15.4 GiB RAM, zram swap 8 GiB, SELinux enforcing |
| Docker | 29.9.2, cgroup v2, systemd cgroup driver |
| Image | `capstone/checkm2:step0`, built from `workloads/checkm2/Dockerfile.checkm2-standalone` at commit `6b1c5ce`; image ID `sha256:2f75c8ae7f10…`, 3.09 GB without the database |
| Tools in image | CheckM2 1.0.2, DIAMOND 2.0.4, Python 3.8.15, TensorFlow 2.4.0 |
| Database | `uniref100.KO.1.dmnd`, sha256 `aff3badc…` (see `workloads/checkm2/DATA.md`), mounted read-only |
| Limits | `--memory M --memory-swap M` (swap off for the container), `--cpus 1`, CheckM2 `--threads 1` |
| Measurement | POSIX-sh wrapper as entrypoint (draft of the Step 1 wrapper): samples `memory.stat` `anon` every 0.5 s, then reads `memory.peak`, `memory.swap.peak` and `cpu.stat` at exit. A host-side sampler reads the same cgroup from `/sys/fs/cgroup/system.slice/docker-<id>.scope/` every 0.5 s as a cross-check. |

Wrapper and host sampler agreed on the anon peak within 3 MiB on every successful run.
`memory.swap.peak` was 0 on every run.

## Table 1: default mode vs `--lowmem` (largest bin, `metabat2_rice_medium_bin1`)

| Mode | Memory limit | Result | Wall time | CPU time | `memory.peak` | Anon peak (sampled) |
|---|---|---|---|---|---|---|
| default | 4g | OOM-killed (DIAMOND) | 151.9 s | 149.3 s | 4096 MiB (= limit) | 3991 MiB |
| default | 5600m | OOM-killed (DIAMOND) | 153.5 s | 151.6 s | 5600 MiB (= limit) | 5472 MiB |
| `--lowmem` | 4g | OK | 307.7 s | 303.7 s | 4096 MiB (= limit) | 2074 MiB |

In default mode (DIAMOND `--block-size 2`), anon stays at about 2.75 GiB for around 2 minutes,
then grows by more than 2.8 GiB in the last ~13 s of the DIAMOND step. The real peak was never
reached: it is above 5.5 GiB, and so above what the agent can give a Pod (Allocatable 5691 MiB with
`AGENT_MEMORY=6g`).

## Decision: run CheckM2 with `--lowmem`

`--lowmem` makes CheckM2 run DIAMOND with `--block-size 0.5`. The options were:

| Option | Fits 6g agent | Cost |
|---|---|---|
| **A. `--lowmem`** (chosen) | Yes, 2 Pods at once | About 2× wall time |
| B. Default mode, larger agent | No, needs an unknown amount above 5.5 GiB | Not possible on the 15.4 GiB dev host; possible on a cloud VM |
| C. Patch CheckM2 for an in-between block size | — | Changes the workload; rejected |

`--lowmem` is a CheckM2 command-line flag. The image is unchanged.

## Table 2: per-bin results with `--lowmem` (4g, 1 CPU, warm cache, 1 run each)

| Bin | File size | Contigs | Total length (bp) | GC | N50 | Predicted proteins¹ | Anon peak | CPU time | Wall time | DIAMOND step² | `memory.peak` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| semibin2_rice_medium_bin1 | 430,466 B | 133 | 428,652 | 0.687 | 3,095 | 509 | 1417 MiB | 193.6 s | 195.9 s | 176 s | 2449 MiB |
| semibin2_rice_medium_bin2 | 465,385 B | 146 | 463,394 | 0.676 | 3,083 | 595 | 1439 MiB | 196.8 s | 198.9 s | 180 s | 2995 MiB |
| metabat2_rice_ce1_bin1 | 1,596,211 B | 609 | 1,562,239 | 0.678 | 2,475 | 2,005 | 1994 MiB | 258.1 s | 260.6 s | 236 s | 2848 MiB |
| metabat2_rice_medium_bin1 | 1,877,722 B | 698 | 1,837,945 | 0.680 | 2,545 | 2,338 | 2074 MiB | 303.7 s | 307.7 s | 281 s | 4096 MiB |

¹ CheckM2's `Total_Coding_Sequences` from `quality_report.tsv`. It is a CheckM2 output, so it is
  not available before the task runs.
² From CheckM2's log timestamps (start of "Annotating" to start of "Processing DIAMOND output"),
  rounded to whole seconds.

Other observations:
- **CPU-bound, single-threaded.** Wall time ≈ CPU time. CFS throttling was negligible
  (84–110 throttled periods out of about 2,000–3,000).
- **Every output is valid.** Each run produced exactly one `quality_report.tsv` row. CheckM2's own
  N50, contig count, genome size and GC match the values computed from the FASTA files.

## Linear fits

The lines go through the smallest bin (`semibin2_rice_medium_bin1`) and the largest bin
(`metabat2_rice_medium_bin1`); the other two bins are used as checks.

| Target | Fit | Check on `metabat2_rice_ce1_bin1` |
|---|---|---|
| Anon peak | ≈ 1234 MiB + 0.36 MiB × predicted proteins (post-hoc) | predicted 1956, measured 1994 MiB |
| CPU time | ≈ 163 s + 0.060 s × predicted proteins (post-hoc) | predicted 283, measured 258 s |

The fits are only a rough guide, not a model:
- **Both resources grow with input size, on top of a large fixed base.** Anon goes up +46% and
  CPU time +57% while the protein count grows 4.6×. The fixed part is most likely the DIAMOND
  database block.
- **The 4 points form two groups:** two small SemiBin2 bins and two large MetaBAT2 bins. File size,
  contigs, total length and (post-hoc) protein count all move together; GC and N50 are almost constant.
  The data shows that size matters, but cannot tell which input property matters most, or whether the
  relationship is really a straight line.
- **There is one run per bin, so run-to-run variation is unknown.** It will come from the 25 copies
  of each bin in the first NA collection. The `metabat2_rice_medium_bin1` run was done about
  75 min before the other three, under different desktop load; CPU is not isolated.

## Target variable for memory sizing: anon peak

`memory.peak` follows the page cache from reading the 2.9 GB database, not the input. Across
the four `--lowmem` runs it was 2449, 2995, 2848 and 4096 MiB (the last equal to the limit),
in no relation to bin size. Page cache is charged to the container's cgroup but can be
reclaimed. **The sizing target is the sampled anon peak.** `memory.peak` is kept as a column.

## Capacity estimates (6g agent, Allocatable 5691 MiB, `--lowmem`)

- **Same size for every Pod (NA):** about 2.4 GiB per Pod (largest anon peak + 15%), so
  **parallelism 2**.
- **Sized per bin:** small bins need about 1.65 GiB (anon + 15%), so 3 small bins fit at once.
  This is the kind of gain the VPA-analog and Predictive strategies are meant to show.
- **100 synthetic bins (NA, parallelism 2, barrier rounds):** about **3.5 h**. There are 50
  rounds, and each lasts as long as its slowest Pod. In file order the rounds alternate
  large/large (~308 s) and small/small (~199 s).

## SELinux (host-specific)

The dev host runs SELinux in enforcing mode, and Docker labels containers. Bind-mounted host
directories labelled `user_tmp_t` (the workload data folders) were unreadable inside the
container: `Permission denied`.

- **Step 0 used `--security-opt label=disable`** on the test containers only. Host files were not
  relabelled.
- **The alternative is `:z`/`:Z`,** which permanently relabels the host files to
  `container_file_t`.
- **This will affect Step 2:** the k3d `volumes:` mount of `WORKLOAD_DATA_DIR` into the agent, and
  the Pods' `hostPath` mounts, will likely hit the same problem on SELinux hosts. It has to be
  solved, and documented, without breaking WSL or a plain cloud VM, where SELinux is usually off.

## Change needed to the OOM rule in the spec

The Phase 1 spec assumes that when a container is OOM-killed, the wrapper's `CAPSTONE_MEASURE`
line is missing. **That was false here.**

- **What happened:** the kernel OOM killer picked DIAMOND, the largest process. The wrapper (PID 1)
  survived and printed its line with `exit_code: 1`, and Docker reported `OOMKilled: true`.
- **Rule change:** an OOM must be detected from the cgroup, by reading `memory.events` `oom_kill`
  (> 0) in the wrapper and including it in the JSON, and from the container's termination
  reason. It cannot be detected from the line being missing.
- **Censoring:** OOM rows are censored, even if a wrapper line exists. Their target is null and
  their censor bound is the applied memory limit (the true need is at least the limit); the
  sampled anon is kept only as a diagnostic. *(Updated 2026-11-12 to match the Dataset contract
  in `docs/prompts/phase1.md` rev 3.)*
- **Still to verify in Step 1:** whether Kubernetes/containerd reports `OOMKilled` as the
  termination reason when a child process, not the container's main process, is killed.

## Warm cache

All runs were "warm": the database was already in the host page cache, because computing its
sha256 read the whole file just before the runs. A true cold run would need
`echo 3 > /proc/sys/vm/drop_caches` (root), and that was not done. Warm-cache wall times are a
lower bound for the first task on a freshly booted host. On the agent, Pods share the host's
page cache, so after the first task the cache is warm in practice as well.

## Other notes

- **The Dockerfile had never built.** `checkm2=1.0.2` requires Python <3.9, and it asked for
  `python=3.11`. It is now pinned to `python=3.8` (commit `6b1c5ce`). Miniforge
  (`releases/latest`) and the `ubuntu:22.04` base are still unpinned (O6, Step 1).
- **This host is native Linux, not WSL,** so collected data will carry `host_spec.is_wsl=false`.
