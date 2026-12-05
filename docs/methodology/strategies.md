# Strategies

Four strategies are defined; NA, VPA-analog and Predictive are implemented (`src/scaler/strategy.py`),
HPA-analog is a definition only. Parameters are written `<section>.<key>`,
set in `config/strategies.yaml`, overridden per run with `PARAMS="vpa.margin=0.2"`.

## What every strategy does (and does not) decide

A strategy gets a `RoundContext` (ready tasks, free/allocatable resources, the run's finished
attempts as `history`) and returns a `RoundPlan`: **ordered decisions** (task, CPU, memory, reason)
and a **requested parallelism**. It never talks to Kubernetes and **never decides what fits**: the
engine admits decisions in order while they fit the free Allocatable, up to the requested
parallelism, and defers the rest. The engine never lowers a decided size.
Common to all: **requests == limits** (Guaranteed QoS; deliberate deviation from real VPA/HPA),
CPU = 1 core per task (memory is what is sized), history is per run, only `oom` is retried
(`engine.max_attempts` total attempts), the sizing target is the **anon peak**.

## NA — No Autoscaling (implemented, control group)

- **Inputs:** the task's resolved resources (`workflow.yaml` `resources:` else `defaults.resources`;
  CheckM2: 1 CPU, 2560Mi).
- **Decides:** every task gets the same size; a retry gets the same size; a fixed number of
  tasks per round.
- **Parameters:** `na.parallelism` (2), `na.cpu` (null = resolved), `na.memory` (null = resolved).
- **Deviation:** none, it is the baseline.

## HPA-analog (definition only, Phase 2)

- **Inputs:** ready tasks, running slots, free Allocatable.
- **Formula:** `desired = ceil(current × metric / target)` with `metric` = ready tasks per running
  slot, `target` the desired ready-per-slot, tolerance 0.1 (no change while `|metric/target − 1| ≤ 0.1`).
- **Decides:** requested parallelism only (horizontal); memory per task stays the resolved size.
  Bounded by free Allocatable (the engine's job).
- **Parameters (planned):** `hpa.target`, `hpa.tolerance` (0.1), `hpa.min_parallelism`, `hpa.max_parallelism`.
- **Deviation:** the real HPA scales replicas of one Deployment on a metric; here slots are
  concurrent batch Pods in a barrier loop, and the metric is queue-based, not CPU utilisation.

## VPA-analog (implemented)

- **Inputs:** `ctx.history` only (one source of truth; no private state; `observe` is a no-op, so a
  strategy object can be rebuilt at any round). History is per run.
- **Recommendation:** P`vpa.percentile` of a decaying histogram of the **anon peak of succeeded
  attempts** (censored/OOM and other rows are excluded), × (1 + `vpa.margin`), rounded up to whole MiB.
  - Histogram: exponential buckets, first bucket 1e7 bytes, ratio 1.05 (as in the VPA recommender);
    the percentile is reported as the end of its bucket (as VPA does).
  - Weights halve every `vpa.half_life_hours` of `finished_at` time (relative to the newest sample).
    In a few-hour run decay barely matters.
- **Cold start:** fewer than `vpa.min_samples` succeeded samples → `vpa.initial_memory`, else the
  task's resolved memory.
- **OOM bump:** for that task's next attempt only, `new = max(prev × vpa.oom_bump_factor, prev +
  vpa.oom_bump_min)`, rounded up to whole MiB, `prev` = the applied limit of the OOM attempt
  (1 GiB → 1229 MiB).
- **Decides:** memory per task (same value for all non-retry tasks in a round). Requested
  parallelism = `min(vpa.max_parallelism, ready tasks)`; the **engine** admits as many as fit in free
  Allocatable at the decided size (≈2385 MiB → 2 Pods on the 5.5 GiB agent).
- **Parameters:** `vpa.percentile` (0.90), `vpa.margin` (0.15), `vpa.half_life_hours` (24),
  `vpa.min_samples` (5), `vpa.oom_bump_factor` (1.2), `vpa.oom_bump_min` (100Mi),
  `vpa.max_parallelism` (8), `vpa.initial_memory` (null).
- **Deviations from the real VPA:** works on batch Pods in rounds, not on a running workload;
  no eviction/in-place update (the size applies to new Pods only); sizes requests == limits;
  samples are anon peaks of finished attempts, not a stream of usage samples; no lower bound, no
  confidence multiplier, CPU is not sized; history is not kept across runs; the OOM bump is not
  combined with the histogram.

## Predictive (implemented, v1)

- **Inputs:** one `pre_*` feature of the task and its own previous attempts. The model is the saved
  file `predictive.model` (default `ml/models/linear_total_length.json`: total length → anon peak),
  fitted offline; it is not retrained during a run.
- **Formula:** `memory = min(ceil_MiB(prediction + margin), resolved memory)`; `margin` is
  `predictive.margin` (default **200Mi**); `null` in the file uses the model's `margin_mib`
  (64.2 MiB), and per run `PARAMS="predictive.margin=64.2Mi"` gives the same bytes.
- **Two margins, on purpose:** the model file keeps `margin_mib` 64.2 MiB, the largest
  under-prediction of the **anon peak** in the offline evaluation (`ml-results.md`). Used as the
  limit it OOM-killed 2 of 2 first attempts, likely because the limit must also hold non-anon
  memory (`predictive-margin-smoke.md`). The config default 200Mi was chosen **after** that result,
  from one run of 2 tasks: it is not validated and the smallest safe margin was not searched for.
- **Fallback:** a missing or non-numeric feature, or a value outside the model's
  `valid_<feature>` range, gives the resolved memory (the NA value; `na.memory` does not apply).
- **OOM bump:** as VPA-analog (`predictive.oom_bump_factor` 1.2, `predictive.oom_bump_min` 100Mi);
  the bumped size may exceed the resolved memory.
- **Decides:** memory per input; CPU is the resolved CPU. Requested parallelism = number of ready
  tasks; the **engine** admits, in task order, as many as fit in free Allocatable.
- **Log:** every entry of `decisions.jsonl` has `reason` and `predicted_memory_bytes` (without
  margin; null if no prediction was possible). `run.json` records the model path and sha256.
- **Deviation:** no Kubernetes counterpart; it is the proposal's contribution. The model knows
  only the workload and settings it was fitted on (`trained_on` in the model file).
