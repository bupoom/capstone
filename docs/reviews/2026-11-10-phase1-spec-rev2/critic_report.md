# Stage 7 — Critic Review Report

Target: `docs/prompts/phase1.md` (revision 2), FeatureRange lines 1-88. Code context: branch `phase1` (d25d72f, a9124d4).
Reviewers: egm-design (completed), egm-structural (completed), egm-style (completed). One round. Per your read-only instruction, no remediation was applied.
Known stale items excluded. The structural reviewer counted the `label=disable` reliance as part of "SELinux wording"; see Z-17 in `zoom_out_report.md` if that was not your intent.

Findings that repeat Stage 5/6 are merged here and cross-referenced (Z-# = zoom_out_report, C-# = comprehension_report).

## 🟡 Major

| ID | Lines | Finding | Raised by | Evidence | Also |
|---|---|---|---|---|---|
| K-1 | 46-47, 65-66, (109-114) | **In practice the OOM rule is only "reason == OOMKilled".** On k8s 1.36 with cgroup v2, `memory.oom.group` kills the wrapper as well, so in the cluster `oom_kill` is almost always null. The text in range (46-47) describes only the Docker behaviour. | design, structural, style | `measure.sh:12-15`; `measurement.py:9-10`; `step0-findings.md:132` | C-2 |
| K-2 | 65-66 | **"OOM and throttling are caused only by the decided values" does not hold.** Two other mechanisms can kill a task: an OOM of the whole agent (the 6g cgroup also holds k3s, containerd and the DB cache), and kubelet eviction at `memory.available<200Mi` on a node whose capacity is over-reported (6291.5 vs 6144 MiB). An agent-level OOM is censored and wrongly bumped. An eviction becomes `failed` and is not retried. No parallel CheckM2 run has been done in the cluster yet. | design, structural, style | `k3d-config.yaml:46`; `README.md:269-278`; `measurement.py:165-196` | Z-4, Z-12 |
| K-3 | 67 (113) | **The censoring threshold is not stored.** OOM is triggered by total charge against `memory.max`, not by anon. The stored value is the last `CAPSTONE_PEAK` line (16 MiB steps), which is lower than "max sampled". A Tobit or survival model needs the decided limit as the bound. Store `censor_limit_bytes` alongside the anon lower bound. | design, structural | `measurement.py:176-177`; `measure.sh:21,68-71`; `step0-findings.md:130` | Z-3, C-1 |
| K-4 | 42, 67-68 | **"Anon peak" is undefined and biased low.** The doc does not name the cgroup level, the `memory.stat` field or the interval. Uncensored rows are lower bounds too: 0.5 s sampling against growth of up to ~110 MiB per interval. Kernel memory, shmem and dirty pages count toward the limit but are not in the target. At a tight limit (anon × 1.15), reclaim and refaults may also inflate CPU and wall time. That has not been tested. | design, structural, style | `measure.sh:20,64-73`; `step0-findings.md:19,30-31` | Z-8, C-3 |
| K-5 | 72-73 | **Warm-cache policy fails inside a run.** NA running 2 Pods leaves ~1.4–1.6 GiB of the 5891 MiB pod cgroup for cache, less than the 2.9 GB DB, so the DB is partly re-read from disk every task. Whether it starts warm depends on host history. Residency differs between NA (2 Pods) and VPA (3 Pods), so wall time is biased between strategies. "Run" is also used for both a docker run and an engine run. | design, structural, style | `README.md:277-278`; `step0-findings.md:137-141` | Z-5, C-14 |
| K-6 | 85-87 | **The leakage rule is too narrow.** (a) It needs an allowlist (`features.FEATURE_NAMES`) instead of a `posthoc_` denylist: memory.peak, CPU, wall time, termination reason and decided memory are all unprefixed. (b) It needs splits grouped by input sha256 / source bins. (c) `file_size_bytes` carries a generator artefact (80-column wrap, long headers). (d) It is unclear whether Prodigal, attempt number or earlier attempts are allowed. | design, structural, style | `features.py:15,61`; `make_synthetic.py:37,97`; `DATA.md:15-18,82-85` | Z-6, Z-7, C-8 |
| K-7 | 30, 39-40, 144 | **The only input–resource relationship shown uses a post-hoc variable.** "Predicted proteins" is CheckM2's `Total_Coding_Sequences`. That is not marked post-hoc, and "hypothesis testable" rests on it. Say whether the pre-run proxies (total length, contig count) track the same trend. | style, structural | spec 86 | C-8 |
| K-8 | 59-88 | **Missing "Alternatives Considered" and "Risks & Mitigations" (feature-spec standard).** Rejected options are not recorded: working set (what real VPA uses, an undocumented deviation), warm vs cold cache, barrier vs rolling loop. K-1 to K-6 belong in a risks section. | design, structural | `step0-findings.md:39-43` | — |
| K-9 | 24, 10 | "Features" means functionality (24), backlog ids (10) and model inputs (85). Keep it for model inputs only. | style | — | — |
| K-10 | 56-57 | The sudo sentence contradicts itself: "only exception ... must be asked for". | style | — | — |
| K-11 | 28, 37-39, 41, 44 | **Mixed and wrong units.** `5600m` reads as millibytes in Kubernetes notation. Several conversions are wrong: 5600 MiB = 5.47 GiB, not >5.5; 1234 MiB = 1.21 GiB, not 1.23; 2074 MiB = 2.03 GiB, not 2.1. GB/MB are mixed with GiB/MiB. | style | `step0-findings.md` | C-17, Z-16 |

## 🟢 Nit

| ID | Lines | Finding | Evidence |
|---|---|---|---|
| K-12 | 41 | "`memory.peak` always reaches the limit" is false: the values were 2449/2995/2848/4096 MiB. *(Skip if this is your "memory saturation" stale item.)* | `step0-findings.md:51-54,91-93` |
| K-13 | 76, 78 | Pins also live in `pyproject.toml` and `conda-linux-64.lock`, not only in `versions.env`. Hard-coded values in `src/` are 0.5 s, 16 MiB, 100m/32Mi, and a 1Gi/3600 s fallback. | `measurement.py:41-43,60`; `spec.py:220-221` |
| K-14 | 82 | The image contract is unstated. The image needs `/bin/sh`, `chmod`, `date +%s%N`, fractional `sleep` and `kill`, so distroless fails. The template must repeat the ENTRYPOINT. | `measurement.py:64-70`; `workflow.yaml:26` |
| K-15 | — | An OOM with exit 0 (child killed, workload recovers) is classified `oom` and retried. Decide whether that is intended. | `measurement.py:191-192` (verified) |
| K-16 | 61-62 | `kube.py` uses one deadline per round; spec 170 asks for a per-task timeout. Timeout classification is undefined. | `kube.py:47-55` |
| K-17 | — | The `inputs` volume exposes the DB and every generated set. The default `WORKLOAD_DATA_DIR=workloads` exposes the repo source. | `workflow.yaml:17-19`; `cluster.env.example:54` |
| K-18 | 44-45 | "Synthetic" names both the 100 copies and the generated bins. Call the first "copy bins". | — |
| K-19 | 44, 28, 43, 40 | 1.88 MB does not say whether it is a file size or bp. Setup unnamed (plain `docker run`). Throttling not quantified. The 2-cluster caveat on "testable" is missing. | — |
| K-20 | 63, 78-80, 77, 13-15 | Python 3.8 vs ≥3.12 needs "(inside the image)". It is unclear whether the dependency list is closed. "checkm2" should be checked case-insensitively. "Clear error messages" is subjective. | — |
| K-21 | — | The rules are split up. OOM is at 46/109/113. The sizing target is stated twice (41, 67). Decisions and Hard constraints overlap (71 vs 82). Non-goals are far from goals. "P1" is undefined. | — |

## Checked and consistent (all three reviewers)
- No "checkm2" in `src/scaler/`.
- requests == limits, including the init container.
- The OOM rule matches the two spec signals.
- A missing wrapper line alone is not OOM.
- Prometheus CPU is used as a flagged fallback.
- The data mount is read-only and on the agent only.
- `--lowmem` and `--threads 1` are in the template.
- `memory.peak` is not used for sizing.
- Features are pre-run and FASTA-only.
- The generator is deterministic.
- The base image and Miniforge are pinned.
