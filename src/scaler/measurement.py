"""In-container measurement: wrapper injection, wrapper output parsing, OOM/censoring rule.

Everything here is pure (no cluster access) so it can be unit-tested with fixture data.

Rules (docs/prompts/phase1.md, Step 1):
- An attempt is OOM if the cgroup's memory.events `oom_kill` > 0 OR Kubernetes reports the
  termination reason `OOMKilled`. A missing wrapper line is NOT an OOM signal by itself.
- OOM attempts are censored: their anon peak is only a lower bound of the true need; the censor
  bound is the applied memory limit (the true need is at least that).
- Pod-level `status.reason` Evicted / DeadlineExceeded give the `evicted` / `timeout` statuses.
- `classify(raw)` is the ONE mapping from stored raw facts to status (engine and `make dataset`).
- The anon peak of a censored attempt is the wrapper's final value if it printed one, else the
  highest `CAPSTONE_PEAK` progress line (the container was killed as a group), else unknown.
- CPU time comes from the wrapper; without a wrapper line it falls back to Prometheus, flagged.
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass
from importlib import resources

MEASURE_LINE = "CAPSTONE_MEASURE "
PEAK_LINE = "CAPSTONE_PEAK "
WRAPPER_PATH = "/capstone/measure.sh"
WRAPPER_VOLUME = "capstone-measure"
WRAPPER_INIT_CONTAINER = "capstone-measure-init"
OOM_REASON = "OOMKilled"
BARRIER_TIMEOUT = "BarrierTimeout"   # engine-made pod_reason: the Pod outlived the round deadline


def wrapper_script() -> str:
    return resources.files("scaler").joinpath("measure.sh").read_text()


# ---------------------------------------------------------------- injection


def inject_wrapper(
    pod: dict,
    container_name: str,
    command: list[str],
    *,
    sample_seconds: str = "0.5",
    peak_step_bytes: int = 16 * 2**20,
    init_resources: dict[str, str] | None = None,
) -> dict:
    """Return a copy of `pod` whose container `container_name` runs `command` under the wrapper.

    `command` is the full workload command (entrypoint + args): the wrapper replaces the
    image's entrypoint, so it must be explicit. The init container uses the workload's own
    image (only `/bin/sh` and `chmod` are needed), so no extra image has to be present.
    Its requests == limits, so the Pod keeps Guaranteed QoS.
    """
    if not command:
        raise ValueError("command must not be empty")
    pod = copy.deepcopy(pod)
    spec = pod["spec"]
    containers = [c for c in spec["containers"] if c["name"] == container_name]
    if len(containers) != 1:
        raise ValueError(f"pod has no single container named {container_name!r}")
    container = containers[0]
    init_res = init_resources or {"cpu": "100m", "memory": "32Mi"}

    spec.setdefault("volumes", []).append({"name": WRAPPER_VOLUME, "emptyDir": {}})
    mount_dir = WRAPPER_PATH.rsplit("/", 1)[0]
    spec.setdefault("initContainers", []).append({
        "name": WRAPPER_INIT_CONTAINER,
        "image": container["image"],
        "imagePullPolicy": container.get("imagePullPolicy", "IfNotPresent"),
        "command": ["/bin/sh", "-c", f'printf "%s\\n" "$CAPSTONE_MEASURE_SCRIPT" > {WRAPPER_PATH}'
                                     f" && chmod 0555 {WRAPPER_PATH}"],
        "env": [{"name": "CAPSTONE_MEASURE_SCRIPT", "value": wrapper_script()}],
        "volumeMounts": [{"name": WRAPPER_VOLUME, "mountPath": mount_dir}],
        "resources": {"requests": dict(init_res), "limits": dict(init_res)},
    })
    container["command"] = [WRAPPER_PATH, "--", *command]
    container.pop("args", None)
    container.setdefault("env", []).extend([
        {"name": "CAPSTONE_SAMPLE_SECONDS", "value": str(sample_seconds)},
        {"name": "CAPSTONE_PEAK_STEP_BYTES", "value": str(peak_step_bytes)},
    ])
    container.setdefault("volumeMounts", []).append(
        {"name": WRAPPER_VOLUME, "mountPath": mount_dir, "readOnly": True})
    return pod


# ---------------------------------------------------------------- parsing


@dataclass(frozen=True)
class WrapperOutput:
    final: dict | None              # the CAPSTONE_MEASURE JSON, or None if the line is missing
    progress_anon_max: int | None   # highest CAPSTONE_PEAK value, or None
    malformed_lines: int = 0


def parse_wrapper_output(log: str) -> WrapperOutput:
    """Extract the wrapper's lines from a container log.

    Lines are matched anywhere in a log line (the workload may not end its output with a
    newline). If several final lines exist, the last one wins.
    """
    final = None
    progress = None
    malformed = 0
    for line in log.splitlines():
        for marker in (MEASURE_LINE, PEAK_LINE):
            pos = line.find(marker)
            if pos < 0:
                continue
            try:
                data = json.loads(line[pos + len(marker):])
            except ValueError:
                malformed += 1
                continue
            if marker == MEASURE_LINE:
                final = data
            elif isinstance(data.get("anon_bytes"), int):
                progress = max(progress or 0, data["anon_bytes"])
    return WrapperOutput(final=final, progress_anon_max=progress, malformed_lines=malformed)


# ---------------------------------------------------------------- OOM / censoring rule


@dataclass(frozen=True)
class AttemptOutcome:
    status: str                      # "succeeded" | "oom" | "evicted" | "timeout" | "failed"
    oom: bool
    oom_signals: tuple[str, ...]     # subset of ("oom_kill", "k8s_reason")
    censored: bool
    wrapper_line: bool
    exit_code: int | None
    termination_reason: str | None
    anon_peak_bytes: int | None
    anon_peak_source: str | None     # "wrapper" | "wrapper_progress" | None
    memory_peak_bytes: int | None    # kept as a column, never used for sizing
    oom_kill: int | None
    cpu_usage_seconds: float | None
    cpu_source: str | None           # "wrapper" | "prometheus" | None
    nr_periods: int | None
    nr_throttled: int | None
    throttled_seconds: float | None
    swap_peak_bytes: int | None
    pod_reason: str | None = None
    target_anon_peak_bytes: int | None = None       # succeeded only, from the wrapper's final line
    target_censor_bound_bytes: int | None = None    # oom only: the applied memory limit

    def to_dict(self) -> dict:
        d = asdict(self)
        d["oom_signals"] = list(self.oom_signals)
        return d


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def classify_attempt(
    *,
    termination_reason: str | None,
    exit_code: int | None,
    wrapper: WrapperOutput,
    prometheus_cpu_seconds: float | None = None,
    pod_reason: str | None = None,
    applied_memory_bytes: int | None = None,
) -> AttemptOutcome:
    final = wrapper.final or {}
    has_line = wrapper.final is not None
    oom_kill = _int_or_none(final.get("oom_kill"))

    signals = []
    if oom_kill is not None and oom_kill > 0:
        signals.append("oom_kill")
    if termination_reason == OOM_REASON:
        signals.append("k8s_reason")
    oom = bool(signals)

    if has_line and _int_or_none(final.get("anon_peak_bytes")) is not None:
        anon, anon_src = final["anon_peak_bytes"], "wrapper"
        if wrapper.progress_anon_max is not None and wrapper.progress_anon_max > anon:
            anon = wrapper.progress_anon_max  # cannot happen with a correct wrapper; be safe
    elif wrapper.progress_anon_max is not None:
        anon, anon_src = wrapper.progress_anon_max, "wrapper_progress"
    else:
        anon, anon_src = None, None

    usage = _int_or_none(final.get("usage_usec"))
    if usage is not None:
        cpu, cpu_src = usage / 1e6, "wrapper"
    elif prometheus_cpu_seconds is not None:
        cpu, cpu_src = prometheus_cpu_seconds, "prometheus"
    else:
        cpu, cpu_src = None, None

    wrapper_exit = _int_or_none(final.get("exit_code"))
    code = wrapper_exit if wrapper_exit is not None else exit_code
    if oom:
        status = "oom"
    elif pod_reason == "Evicted":
        status = "evicted"
    elif pod_reason in ("DeadlineExceeded", BARRIER_TIMEOUT):
        status = "timeout"
    elif code == 0 and termination_reason in (None, "Completed"):
        status = "succeeded"
    else:
        status = "failed"

    throttled_usec = _int_or_none(final.get("throttled_usec"))
    return AttemptOutcome(
        status=status,
        oom=oom,
        oom_signals=tuple(signals),
        censored=oom,
        wrapper_line=has_line,
        exit_code=code,
        termination_reason=termination_reason,
        anon_peak_bytes=anon,
        anon_peak_source=anon_src,
        memory_peak_bytes=_int_or_none(final.get("memory_peak_bytes")),
        oom_kill=oom_kill,
        cpu_usage_seconds=cpu,
        cpu_source=cpu_src,
        nr_periods=_int_or_none(final.get("nr_periods")),
        nr_throttled=_int_or_none(final.get("nr_throttled")),
        throttled_seconds=None if throttled_usec is None else throttled_usec / 1e6,
        swap_peak_bytes=_int_or_none(final.get("swap_peak_bytes")),
        pod_reason=pod_reason,
        target_anon_peak_bytes=anon if status == "succeeded" and anon_src == "wrapper" else None,
        target_censor_bound_bytes=applied_memory_bytes if oom else None,
    )


def classify(raw: dict) -> AttemptOutcome:
    """Status, censoring and target from the raw facts stored in an attempt record.

    Keys (all optional): wrapper_final (the CAPSTONE_MEASURE dict), wrapper_peak_anon_max (last
    CAPSTONE_PEAK value), termination_reason, exit_code, pod_reason, applied_memory_bytes,
    prom_cpu_seconds.
    """
    return classify_attempt(
        termination_reason=raw.get("termination_reason"),
        exit_code=raw.get("exit_code"),
        wrapper=WrapperOutput(final=raw.get("wrapper_final"),
                              progress_anon_max=raw.get("wrapper_peak_anon_max")),
        prometheus_cpu_seconds=raw.get("prom_cpu_seconds"),
        pod_reason=raw.get("pod_reason"),
        applied_memory_bytes=raw.get("applied_memory_bytes"),
    )
