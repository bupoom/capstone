"""Strategy interface and the data the engine hands to it (all frozen dataclasses).

A strategy returns ORDERED decisions and a REQUESTED parallelism. It never talks to Kubernetes
and it never decides what fits: the engine admits decisions in order while they fit the free
Allocatable and defers the rest (docs/prompts/phase1.md, Step 3).
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Protocol

from scaler.measurement import AttemptOutcome
from scaler.units import parse_cpu_millis, parse_memory


@dataclass(frozen=True)
class TaskResult:
    run_id: str
    task_id: str
    attempt: int
    round: int
    status: str                          # Dataset contract: attempt status
    decided_cpu_millis: int | None
    decided_memory_bytes: int | None
    applied_cpu_millis: int | None       # None when no Pod was created
    applied_memory_bytes: int | None
    pod_name: str | None
    pod_uid: str | None
    outcome: AttemptOutcome | None       # classify() of the raw facts; None when no Pod
    enqueued_at: dt.datetime | None
    submitted_at: dt.datetime | None
    scheduled_at: dt.datetime | None
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    features: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)   # the raw facts stored in attempts.jsonl


@dataclass(frozen=True)
class TaskView:
    id: str
    task: str
    input_path: str | None
    input_sha256: str | None
    input_group: str | None
    features: dict
    resolved_cpu_millis: int
    resolved_memory_bytes: int
    attempts: tuple[TaskResult, ...] = ()    # previous attempts of this task


@dataclass(frozen=True)
class RoundContext:
    round: int
    ready: tuple[TaskView, ...]              # in task order
    free_cpu_millis: int
    free_memory_bytes: int
    allocatable_cpu_millis: int
    allocatable_memory_bytes: int
    history: tuple[TaskResult, ...]          # every finished attempt of this run
    params: dict


@dataclass(frozen=True)
class Decision:
    task_id: str
    cpu_millis: int
    memory_bytes: int
    reason: str


@dataclass(frozen=True)
class RoundPlan:
    parallelism: int                         # requested; the engine may admit fewer
    decisions: tuple[Decision, ...]          # launch order


class Strategy(Protocol):
    name: str

    def plan_round(self, ctx: RoundContext) -> RoundPlan: ...

    def observe(self, results: list[TaskResult]) -> None: ...


class NoAutoscaling:
    """NA: every task gets its resolved workflow resources (or the na.cpu / na.memory override),
    a retry gets the same size, and `na.parallelism` tasks run per round. The control group."""

    name = "na"

    def __init__(self, params: dict):
        self.parallelism = int(params["parallelism"])
        if self.parallelism < 1:
            raise ValueError("na.parallelism must be >= 1")
        self.cpu = None if params.get("cpu") is None else parse_cpu_millis(params["cpu"])
        self.memory = None if params.get("memory") is None else parse_memory(str(params["memory"]))

    def plan_round(self, ctx: RoundContext) -> RoundPlan:
        decisions = []
        for t in ctx.ready:
            cpu = self.cpu if self.cpu is not None else t.resolved_cpu_millis
            mem = self.memory if self.memory is not None else t.resolved_memory_bytes
            source = "na override" if (self.cpu, self.memory) != (None, None) else "workflow resources"
            retry = f", retry (attempt {len(t.attempts) + 1}) at the same size" if t.attempts else ""
            decisions.append(Decision(t.id, cpu, mem, f"NA: {source}{retry}"))
        return RoundPlan(parallelism=self.parallelism, decisions=tuple(decisions))

    def observe(self, results: list[TaskResult]) -> None:
        pass


MIB = 2**20
HIST_FIRST_BUCKET = 1e7     # bytes, as in the VPA recommender's memory histogram
HIST_RATIO = 1.05


class DecayingHistogram:
    """Exponential-bucket histogram with weights halving every `half_life` seconds (VPA source:
    first bucket 1e7 bytes, ratio 1.05). Bucket i covers [start(i), start(i+1)); a percentile is
    reported as the END of its bucket, like the VPA recommender."""

    def __init__(self, half_life_seconds: float, first: float = HIST_FIRST_BUCKET,
                 ratio: float = HIST_RATIO):
        self.half_life, self.first, self.ratio = half_life_seconds, first, ratio
        self.buckets: dict[int, float] = {}

    def start(self, i: int) -> float:
        return self.first * (self.ratio ** i - 1) / (self.ratio - 1)

    def bucket_of(self, value: float) -> int:
        i = int(math.log(value * (self.ratio - 1) / self.first + 1) / math.log(self.ratio))
        # float rounding can land one bucket off at an exact boundary
        while i > 0 and self.start(i) > value:
            i -= 1
        while self.start(i + 1) <= value:
            i += 1
        return i

    def add(self, value: float, age_seconds: float) -> None:
        """`age_seconds` = how long before the newest sample this one was taken (>= 0)."""
        w = 2 ** (-age_seconds / self.half_life)
        i = self.bucket_of(max(value, 0.0))
        self.buckets[i] = self.buckets.get(i, 0.0) + w

    def percentile(self, p: float) -> float:
        total = sum(self.buckets.values())
        if total <= 0:
            return 0.0
        threshold, cum = p * total, 0.0
        for i in sorted(self.buckets):
            cum += self.buckets[i]
            if cum >= threshold:
                return self.start(i + 1)
        return self.start(max(self.buckets) + 1)


def _ceil_mib(num_bytes: float) -> int:
    return int(math.ceil(num_bytes / MIB - 1e-9)) * MIB


def _sample(r: TaskResult) -> int | None:
    """Anon peak of a succeeded attempt; censored (oom) and other rows give nothing."""
    if r.status != "succeeded" or r.outcome is None:
        return None
    return r.outcome.target_anon_peak_bytes


class VpaAnalog:
    """VPA-analog v1 (memory only). Recommendation = P90 of the decaying histogram of anon peaks
    of succeeded attempts x (1 + margin); before `min_samples` such samples, `initial_memory`
    (default: the task's resolved resources). An OOM retry gets max(prev x factor, prev + min)
    for that task's next attempt only. Reads ctx.history only; observe is a no-op. It asks for as
    many slots as there are ready tasks (capped by max_parallelism); the ENGINE decides what fits."""

    name = "vpa"

    def __init__(self, params: dict):
        self.percentile = float(params["percentile"])
        self.margin = float(params["margin"])
        self.half_life_seconds = float(params["half_life_hours"]) * 3600
        self.min_samples = int(params["min_samples"])
        self.bump_factor = float(params["oom_bump_factor"])
        self.bump_min = parse_memory(str(params["oom_bump_min"]))
        self.max_parallelism = int(params["max_parallelism"])
        self.initial = (None if params.get("initial_memory") is None
                        else parse_memory(str(params["initial_memory"])))
        if not 0 < self.percentile <= 1:
            raise ValueError("vpa.percentile must be in (0, 1]")
        if self.max_parallelism < 1 or self.min_samples < 1 or self.half_life_seconds <= 0:
            raise ValueError("vpa.max_parallelism, vpa.min_samples and vpa.half_life_hours "
                             "must be positive")

    def recommendation(self, history: tuple[TaskResult, ...]) -> tuple[int, int] | None:
        """(memory_bytes, n_samples), or None while there are fewer than min_samples."""
        samples = [(r.finished_at, v) for r in history if (v := _sample(r)) is not None]
        if len(samples) < self.min_samples:
            return None
        stamps = [t for t, _ in samples if t is not None]
        newest = max(stamps) if stamps else None
        hist = DecayingHistogram(self.half_life_seconds)
        for t, v in samples:
            hist.add(v, (newest - t).total_seconds() if (t is not None and newest) else 0.0)
        return _ceil_mib(hist.percentile(self.percentile) * (1 + self.margin)), len(samples)

    def bump(self, prev: int) -> int:
        return _ceil_mib(max(prev * self.bump_factor, prev + self.bump_min))

    def plan_round(self, ctx: RoundContext) -> RoundPlan:
        rec = self.recommendation(ctx.history)
        decisions = []
        for t in ctx.ready:
            last = t.attempts[-1] if t.attempts else None
            if last is not None and last.status == "oom" and last.applied_memory_bytes:
                mem = self.bump(last.applied_memory_bytes)
                why = (f"VPA: OOM bump of attempt {last.attempt}: max({last.applied_memory_bytes // MIB} "
                       f"MiB x {self.bump_factor:g}, +{self.bump_min // MIB} MiB)")
            elif rec is not None:
                mem = rec[0]
                why = (f"VPA: P{self.percentile * 100:g} of {rec[1]} anon peaks x "
                       f"{1 + self.margin:g}")
            else:
                mem = self.initial if self.initial is not None else t.resolved_memory_bytes
                n = sum(1 for r in ctx.history if _sample(r) is not None)
                why = f"VPA: cold start ({n}/{self.min_samples} samples), initial memory"
            decisions.append(Decision(t.id, t.resolved_cpu_millis, mem, why))
        parallelism = max(1, min(self.max_parallelism, len(ctx.ready)))
        return RoundPlan(parallelism=parallelism, decisions=tuple(decisions))

    def observe(self, results: list[TaskResult]) -> None:
        pass


def build_strategy(name: str, config: dict) -> Strategy:
    if name == "na":
        return NoAutoscaling(config["na"])
    if name == "vpa":
        return VpaAnalog(config["vpa"])
    raise ValueError(f"unknown strategy {name!r} (available: na, vpa)")
