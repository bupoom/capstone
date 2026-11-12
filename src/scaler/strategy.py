"""Strategy interface and the data the engine hands to it (all frozen dataclasses).

A strategy returns ORDERED decisions and a REQUESTED parallelism. It never talks to Kubernetes
and it never decides what fits: the engine admits decisions in order while they fit the free
Allocatable and defers the rest (docs/prompts/phase1.md, Step 3).
"""

from __future__ import annotations

import datetime as dt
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


def build_strategy(name: str, config: dict) -> Strategy:
    if name == "na":
        return NoAutoscaling(config["na"])
    if name == "vpa":
        raise ValueError("strategy 'vpa' is Step 4 and not implemented yet")
    raise ValueError(f"unknown strategy {name!r} (available: na)")
