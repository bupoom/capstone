# Glossary

Terms used across the README, `docs/prompts/phase1.md` and `docs/methodology/`.

| Term | Meaning |
|---|---|
| **O#** | An issue id from the Phase 0 review, `docs/explained/99-observations.md` (e.g. O1: the smoke test could pass on the previous run's metrics; O6: image identity). |
| **F#** | A feature id from the same file, section 3 (e.g. F4: per-run metrics export; F11: strategy interface; F15: dataset for ML). Not to be confused with *features* below. |
| **A#** | An action item of the rev 2 spec review, `docs/reviews/2026-11-10-phase1-spec-rev2/consolidated_review_report.md` (A15: bin provenance; A17: post-hoc wording). |
| **The proposal** | The original project proposal that this work follows (round-based predict–execute loop, HPA/VPA-analog and Predictive strategies; Argo Workflows was in it, we do not use it). TODO(owner): the proposal document is not in this repository; add its location or a copy. |
| **Run** | One `make run`: one workload, one strategy, one set of parameters. Written to `runs/<run-id>/`. |
| **Attempt** | One try of one task, i.e. one Pod (or a record without a Pod: `unschedulable`, `skipped_upstream_failed`). One dataset row = one attempt. A task has 1..`engine.max_attempts` attempts; only `oom` is retried. |
| **Task** | One unit of work with one input file (CheckM2: one bin). |
| **Round** | One pass of the engine loop: plan, admit, launch, wait for all Pods (barrier), observe. |
| **Bin** | A genome bin: a FASTA file of contigs that are assumed to come from one organism, the input of one CheckM2 task. |
| **Real bin** | One of the 4 bins in `workloads/checkm2/bins/`. |
| **Copy bin** | One of the 100 files in `workloads/checkm2/synthetic_bins_for_scaling/`: a byte-identical copy of a real bin (25 each). They add queue depth and repeats, not new inputs. |
| **Generated bin** | A synthetic bin made by `workloads/checkm2/tools/make_synthetic.py` (subsample or merge of the real bins). Not biologically realistic. |
| **Features** | Model inputs only: the `pre_*` dataset columns, = the workload's `features.FEATURE_NAMES`, computable from the input file before the task runs. Nothing measured or produced by the task is a feature. |
| **Post-hoc** | Known only after the task ran. The `posthoc_*` columns (e.g. CheckM2's predicted protein count, `Total_Coding_Sequences`) are post-hoc and never model inputs. "Predicted proteins" always means this post-hoc output, not a feature. |
| **Anon peak** | Maximum of the container cgroup's `memory.stat` `anon`, sampled every 0.5 s. The sizing target (`target_anon_peak_bytes`), a lower bound of the true peak. See `docs/methodology/measurement.md`. |
| **Censored** | An OOM attempt: the true memory need is at least the applied limit (`target_censor_bound_bytes`), so the target is unknown (null). |
| **`input_group`** | Leakage group of an input (default: its sha256, so identical files share a group; CheckM2 defines no override, so generated bins are grouped by sha256 too, not by `source_bins`). A train/test split must keep a group on one side (enforced in Phase 2). It does not detect overlapping content between different groups. |
| **NA** | No Autoscaling: fixed resources and parallelism (the control group). |
| **VPA-analog** | Strategy that sizes memory from a decaying histogram of past anon peaks (P90 × 1.15, OOM bump). |
| **HPA `current` / slot** | In the HPA formula `desired = ceil(current × metric / target)`, `current` is the current number of **slots**: tasks running in parallel (concurrent Pods of a round), the batch analog of replicas. The HPA-analog is defined, not implemented (`docs/methodology/strategies.md`). |
| **Allocatable (free)** | The agent node's Allocatable minus the requests of its non-terminal Pods; what admission checks decisions against. |
