"""`make dataset`: one row per attempt record of a run (docs/prompts/phase1.md, Dataset contract).

Inputs are only the run files (attempts.jsonl, tasks.jsonl, decisions.jsonl, run.json, logs/,
metrics/). Status, censoring, the target and the censor bound all come from
`measurement.classify(raw)`; nothing here re-derives them. The two statuses without a Pod
(`unschedulable`, `skipped_upstream_failed`) are not observable facts, so they are taken from the
stored record.

Column prefixes: pre_ (known before the run), target_, diag_, posthoc_; no prefix = identity and
run design.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from scaler import spec
from scaler.measurement import classify

NO_POD_STATUSES = ("unschedulable", "skipped_upstream_failed")
HOST_SPEC_VOLATILE = ("generated_at", "git_commit", "git_dirty", "load", "loadavg")
TIME_COLUMNS = ("enqueued_at", "submitted_at", "scheduled_at", "started_at", "finished_at")


class DatasetError(RuntimeError):
    pass


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def host_spec_id(host_spec: dict | None) -> str | None:
    """First 12 hex of the sha256 of the canonical host-spec JSON without timestamps, git, load."""
    if not host_spec:
        return None
    stable = {k: v for k, v in host_spec.items() if k not in HOST_SPEC_VOLATILE}
    blob = json.dumps(stable, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _div(a: int | None, b: int | None) -> float | None:
    return None if a is None or not b else a / b


def _manifest(host_path: str | None, cache: dict[Path, dict[str, dict]]) -> dict:
    """`diag_manifest_*` values of a generated bin (row of the manifest.csv next to it), else {}."""
    if not host_path:
        return {}
    directory = Path(host_path).parent
    if directory not in cache:
        rows = {}
        path = directory / "manifest.csv"
        if path.exists():
            with path.open(newline="") as f:
                rows = {r["file"]: r for r in csv.DictReader(f)}
        cache[directory] = rows
    row = cache[directory].get(Path(host_path).name)
    return {} if row is None else {f"diag_manifest_{k}": v for k, v in row.items() if k != "file"}


def _prom_maxima(run_dir: Path) -> dict[str, dict[str, float]]:
    """Max rss / working-set of container `task` per pod uid, from the per-run Parquet export."""
    import pandas as pd

    out: dict[str, dict[str, float]] = {}
    for metric, key in (("container_memory_rss", "rss"),
                        ("container_memory_working_set_bytes", "working_set")):
        path = run_dir / "metrics" / f"{metric}.parquet"
        if not path.exists():
            continue
        df = pd.read_parquet(path)
        df = df[df["container"] == "task"]
        for uid, value in df.groupby("uid")["value"].max().items():
            out.setdefault(uid, {})[key] = int(value)
    return out


def _row(att: dict, task: dict, run: dict, hid: str | None, posthoc: Callable[[str], dict] | None,
         logs_dir: Path, prom: dict, manifests: dict) -> dict:
    has_pod = att.get("pod_uid") is not None
    row: dict = {}
    # --- identity and run design
    for key in ("run_id", "strategy", "task_id", "task", "attempt", "round"):
        row[key] = att.get(key)
    if has_pod:
        out = classify(att)
        status, censored = out.status, out.censored
        stored = att.get("status")
        if stored is not None and stored != status:
            raise DatasetError(f"{att['task_id']} attempt {att['attempt']}: stored status "
                               f"{stored!r} != classify() {status!r}")
    else:
        out = None
        status, censored = att.get("status"), False
        if status not in NO_POD_STATUSES:
            raise DatasetError(f"{att.get('task_id')}: record without a Pod has status {status!r}")
    row.update(status=status, task_status=att.get("task_status"),
               failure_reason=att.get("failure_reason"), censored=censored,
               input_path=att.get("input_path"), input_sha256=att.get("input_sha256"),
               input_group=task.get("input_group") or att.get("input_group") or att.get("input_sha256"),
               host_spec_id=hid, pod_name=att.get("pod_name"), pod_uid=att.get("pod_uid"),
               decided_cpu_millis=att.get("decided_cpu_millis"),
               decided_memory_bytes=att.get("decided_memory_bytes"),
               applied_cpu_millis=att.get("applied_cpu_millis"),
               applied_memory_bytes=att.get("applied_memory_bytes"),
               anon_peak_source=out.anon_peak_source if out else None,
               cpu_source=out.cpu_source if out else None)
    for key in TIME_COLUMNS:
        row[key] = att.get(key)
    # --- pre_: the stored input features, only
    for name, value in (att.get("features") or task.get("features") or {}).items():
        row[f"pre_{name}"] = value
    # --- target_
    row["target_anon_peak_bytes"] = out.target_anon_peak_bytes if out else None
    row["target_censor_bound_bytes"] = out.target_censor_bound_bytes if out else None
    # --- diag_
    w = att.get("wrapper_final") or {}
    wall_ns = w.get("wall_ns")
    s, f = att.get("started_at"), att.get("finished_at")
    duration = None
    if s and f:
        duration = (dt.datetime.fromisoformat(f) - dt.datetime.fromisoformat(s)).total_seconds()
    m = prom.get(att.get("pod_uid"), {})
    row.update(
        diag_anon_sampled_bytes=out.anon_peak_bytes if out else None,
        diag_memory_peak_bytes=out.memory_peak_bytes if out else None,
        diag_memory_max_bytes=w.get("memory_max"),
        diag_swap_peak_bytes=out.swap_peak_bytes if out else None,
        diag_oom_kill=out.oom_kill if out else None,
        diag_oom_signals=",".join(out.oom_signals) if out else None,
        diag_exit_code=out.exit_code if out else None,
        diag_termination_reason=att.get("termination_reason"),
        diag_pod_reason=att.get("pod_reason"),
        diag_pod_phase=att.get("pod_phase"),
        diag_cpu_seconds=out.cpu_usage_seconds if out else None,
        diag_throttled_seconds=out.throttled_seconds if out else None,
        diag_nr_periods=out.nr_periods if out else None,
        diag_nr_throttled=out.nr_throttled if out else None,
        diag_throttled_ratio=_div(out.nr_throttled, out.nr_periods) if out else None,
        diag_wall_seconds=None if wall_ns is None else wall_ns / 1e9,
        diag_duration_seconds=duration,
        diag_io_rbytes=w.get("io_rbytes"),
        diag_pgmajfault=w.get("pgmajfault"),
        diag_workingset_refault_file=w.get("workingset_refault_file"),
        diag_prom_rss_max_bytes=m.get("rss"),
        diag_prom_working_set_max_bytes=m.get("working_set"),
    )
    row.update(_manifest(task.get("host_path"), manifests))
    # --- posthoc_: succeeded attempts only
    if status == "succeeded" and posthoc is not None:
        log = logs_dir / f"{att['pod_name']}.log"
        if log.exists():
            for key, value in posthoc(log.read_text()).items():
                row[f"posthoc_{key}"] = value
    return row


def build_rows(run_dir: Path, root: Path) -> tuple[list[dict], dict]:
    """Rows of one run (in attempts.jsonl order) and the run record."""
    run = json.loads((run_dir / "run.json").read_text())
    attempts = read_jsonl(run_dir / "attempts.jsonl")
    tasks = {t["task_id"]: t for t in read_jsonl(run_dir / "tasks.jsonl")}
    hid = host_spec_id(run.get("host_spec"))
    posthoc = None
    workload_dir = root / "workloads" / run["workload"]["name"]
    if (workload_dir / spec.WORKFLOW_FILE).exists():
        posthoc = spec.load_posthoc(spec.load_workflow(workload_dir))
    prom = _prom_maxima(run_dir)
    manifests: dict = {}
    rows = [_row(a, tasks.get(a["task_id"], {}), run, hid, posthoc, run_dir / "logs", prom, manifests)
            for a in attempts]
    return rows, run


# ---------------------------------------------------------------- checks

# Present on every row that had a Pod; the rest may be null (wrapper-only fields, see the contract).
POD_REQUIRED = ("pod_name", "pod_uid", "decided_cpu_millis", "decided_memory_bytes",
                "applied_cpu_millis", "applied_memory_bytes", "submitted_at", "diag_exit_code")
ALWAYS_REQUIRED = ("run_id", "strategy", "task_id", "attempt", "round", "status", "censored",
                   "decided_cpu_millis", "decided_memory_bytes")


def check_rows(rows: list[dict], *, expected_attempts: int | None = None) -> list[str]:
    """Violations of the Dataset contract's null rules and basic invariants (empty list = ok)."""
    problems = []
    if expected_attempts is not None and len(rows) != expected_attempts:
        problems.append(f"row count {len(rows)} != attempts.jsonl records {expected_attempts}")
    by_task: dict[str, list[int]] = {}
    for r in rows:
        where = f"{r['task_id']} attempt {r['attempt']}"
        by_task.setdefault(r["task_id"], []).append(r["attempt"])
        status = r["status"]
        required = list(ALWAYS_REQUIRED)
        if r.get("pod_uid") is not None:
            required += POD_REQUIRED
        for col in required:
            if r.get(col) is None and not (r.get("pod_uid") is None and col.startswith(("decided", "diag"))
                                           and status in NO_POD_STATUSES):
                problems.append(f"{where}: {col} is null (status {status})")
        for col, value in r.items():
            if col.startswith("pre_") and value is None:
                problems.append(f"{where}: {col} is null (pre_ columns are never null)")
        if (status == "succeeded") != (r["target_anon_peak_bytes"] is not None):
            problems.append(f"{where}: target_anon_peak_bytes null-ness does not match status {status}")
        if (status == "oom") != (r["target_censor_bound_bytes"] is not None):
            problems.append(f"{where}: target_censor_bound_bytes null-ness does not match status {status}")
        if r["censored"] != (status == "oom"):
            problems.append(f"{where}: censored={r['censored']} with status {status}")
        if status == "oom" and r["target_censor_bound_bytes"] != r["applied_memory_bytes"]:
            problems.append(f"{where}: censor bound != applied memory limit")
        if status == "succeeded":
            if r["anon_peak_source"] != "wrapper" or r["diag_exit_code"] != 0:
                problems.append(f"{where}: succeeded row without wrapper source / exit code 0")
            peak, mem = r["target_anon_peak_bytes"], r["diag_memory_peak_bytes"]
            if mem is not None and peak is not None and peak > mem:
                problems.append(f"{where}: target {peak} > memory.peak {mem}")
        if r.get("status") != "succeeded" and any(k.startswith("posthoc_") and v is not None
                                                  for k, v in r.items()):
            problems.append(f"{where}: posthoc_ values on a non-succeeded row")
        if r["diag_swap_peak_bytes"] not in (None, 0):
            problems.append(f"{where}: swap peak {r['diag_swap_peak_bytes']} (target would be biased)")
        if (r["diag_memory_max_bytes"] is not None
                and r["diag_memory_max_bytes"] != r["applied_memory_bytes"]):
            problems.append(f"{where}: memory.max != applied memory limit")
        if (r.get("applied_memory_bytes") is not None
                and r["applied_memory_bytes"] != r["decided_memory_bytes"]):
            problems.append(f"{where}: applied != decided memory")
    for task, nums in by_task.items():
        if sorted(nums) != list(range(1, len(nums) + 1)):
            problems.append(f"{task}: attempts {sorted(nums)} are not 1..n")
    return problems


# ---------------------------------------------------------------- dictionary, output, summary

STATIC_COLUMNS: dict[str, tuple[str, str, str]] = {
    # name: (meaning, nullable)  -- prefix is derived from the name
    "run_id": ("Run id (runs/<run-id>/)", "no"),
    "strategy": ("Strategy that made the decision (na / vpa / predictive)", "no"),
    "task_id": ("Task instance id (task name + input stem)", "no"),
    "task": ("Workflow task name", "no"),
    "attempt": ("Attempt number of the task, 1..n", "no"),
    "round": ("Engine round of the decision", "no"),
    "status": ("Attempt status from classify(): succeeded/oom/evicted/timeout/failed/unschedulable/"
               "skipped_upstream_failed", "no"),
    "task_status": ("Final task status; written on the task's last attempt only", "yes: not last attempt"),
    "failure_reason": ("Why the task failed (max_attempts/evicted/timeout/error/bump_exceeds_allocatable)",
                       "yes: unless the task failed"),
    "censored": ("True for OOM attempts: the target is only bounded below", "no"),
    "input_path": ("Input path inside the container", "yes: tasks without an input"),
    "input_sha256": ("sha256 of the input file content", "yes: tasks without an input"),
    "input_group": ("Leakage group: sha256 of the content (copies share it) unless the workload "
                    "overrides it. Split train/test by it", "yes: tasks without an input"),
    "host_spec_id": ("12 hex of sha256 of the host spec without timestamps, git and load",
                     "yes: host spec unavailable"),
    "pod_name": ("Pod name", "yes: no Pod"),
    "pod_uid": ("Pod uid (key into metrics/*.parquet)", "yes: no Pod"),
    "decided_cpu_millis": ("CPU decided by the strategy, millicores", "yes: skipped_upstream_failed"),
    "decided_memory_bytes": ("Memory decided by the strategy, bytes", "yes: skipped_upstream_failed"),
    "applied_cpu_millis": ("CPU limit of the Pod, millicores", "yes: no Pod"),
    "applied_memory_bytes": ("Memory limit of the Pod, bytes", "yes: no Pod"),
    "anon_peak_source": ("Where the sampled anon value came from: wrapper / wrapper_progress",
                         "yes: no Pod or no wrapper line"),
    "cpu_source": ("Where diag_cpu_seconds came from: wrapper / prometheus", "yes: no CPU figure"),
    "enqueued_at": ("Task became ready (or OOM observed, for a retry)", "yes: skipped before ready"),
    "submitted_at": ("Pod created", "yes: no Pod"),
    "scheduled_at": ("PodScheduled", "yes: no Pod / barrier timeout"),
    "started_at": ("Workload container started", "yes: no Pod / never started"),
    "finished_at": ("Attempt finished", "no"),
    "target_anon_peak_bytes": ("Max sampled cgroup anon (wrapper, 0.5 s); lower bound of the true "
                               "peak. Valid only when status == succeeded", "yes: status != succeeded"),
    "target_censor_bound_bytes": ("OOM rows: the applied limit; the true need is at least this",
                                  "yes: status != oom"),
    "diag_anon_sampled_bytes": ("Sampled/progress-line anon of the attempt (for OOM rows this is "
                                "all that is known; never a target)", "yes: no Pod / no samples"),
    "diag_memory_peak_bytes": ("cgroup memory.peak (includes page cache; diagnostic only)",
                               "yes: no wrapper line"),
    "diag_memory_max_bytes": ("cgroup memory.max seen by the wrapper", "yes: no wrapper line"),
    "diag_swap_peak_bytes": ("cgroup swap peak (must be 0)", "yes: no wrapper line"),
    "diag_oom_kill": ("memory.events oom_kill", "yes: no wrapper line"),
    "diag_oom_signals": ("OOM signals seen: oom_kill, k8s_reason", "yes: no Pod"),
    "diag_exit_code": ("Container exit code", "yes: no Pod / never terminated"),
    "diag_termination_reason": ("Container termination reason", "yes: never terminated"),
    "diag_pod_reason": ("Pod status.reason (Evicted/DeadlineExceeded/BarrierTimeout)", "yes: usually"),
    "diag_pod_phase": ("Pod phase", "yes: no Pod / barrier timeout"),
    "diag_cpu_seconds": ("CPU time used", "yes: neither wrapper nor Prometheus"),
    "diag_throttled_seconds": ("CFS throttled time", "yes: no wrapper line"),
    "diag_nr_periods": ("CFS periods", "yes: no wrapper line"),
    "diag_nr_throttled": ("CFS throttled periods", "yes: no wrapper line"),
    "diag_throttled_ratio": ("nr_throttled / nr_periods", "yes: no wrapper line"),
    "diag_wall_seconds": ("Wrapper wall time of the workload command", "yes: no wrapper line"),
    "diag_duration_seconds": ("finished_at - started_at (Kubernetes, 1 s resolution)",
                              "yes: never started"),
    "diag_io_rbytes": ("io.stat rbytes of the cgroup (page-cache residency)", "yes: no wrapper line"),
    "diag_pgmajfault": ("memory.stat pgmajfault", "yes: no wrapper line"),
    "diag_workingset_refault_file": ("memory.stat workingset_refault_file", "yes: no wrapper line"),
    "diag_prom_rss_max_bytes": ("Max container_memory_rss of container `task` (Prometheus export)",
                                "yes: no export / no samples"),
    "diag_prom_working_set_max_bytes": ("Max working set of container `task` (includes page cache)",
                                        "yes: no export / no samples"),
}


def prefix_of(name: str) -> str:
    for p in ("pre_", "target_", "diag_", "posthoc_"):
        if name.startswith(p):
            return p
    return ""


def column_dictionary(columns: list[str]) -> list[dict]:
    out = []
    for name in columns:
        if name in STATIC_COLUMNS:
            meaning, nullable = STATIC_COLUMNS[name]
        elif name.startswith("pre_"):
            meaning, nullable = f"Pre-run input feature {name[4:]} (model input)", "no"
        elif name.startswith("posthoc_"):
            meaning, nullable = (f"Workload output {name[8:]}, parsed from the log (never a model input)",
                                 "yes: status != succeeded")
        elif name.startswith("diag_manifest_"):
            meaning, nullable = (f"Generator manifest.csv column {name[14:]}",
                                 "yes: input not in a manifest")
        else:
            meaning, nullable = "(undocumented)", "yes"
        out.append({"name": name, "prefix": prefix_of(name) or "(none)", "meaning": meaning,
                    "nullable": nullable})
    return out


def to_frame(rows: list[dict]):
    """DataFrame with nullable dtypes decided from the raw values (None must not turn ints into floats)."""
    import pandas as pd

    cols = list(dict.fromkeys(k for r in rows for k in r))
    data = {}
    for col in cols:
        raw = [r.get(col) for r in rows]
        values = [v for v in raw if v is not None]
        if col in TIME_COLUMNS:
            data[col] = pd.to_datetime(pd.Series(raw, dtype="object"), utc=True, format="ISO8601")
        elif values and all(isinstance(v, bool) for v in values):
            data[col] = pd.Series(raw, dtype="boolean")
        elif values and all(isinstance(v, int) and not isinstance(v, bool) for v in values):
            data[col] = pd.Series(raw, dtype="Int64")
        elif values and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            data[col] = pd.Series(raw, dtype="Float64")
        else:
            data[col] = pd.Series(raw, dtype="object")
    return pd.DataFrame(data)


def write_dataset(rows: list[dict], out_base: Path) -> list[Path]:
    """Write <out_base>.parquet (when pyarrow is importable), <out_base>.csv and the dictionary."""
    df = to_frame(rows)
    written = []
    try:
        import pyarrow  # noqa: F401
        df.to_parquet(out_base.with_suffix(".parquet"), index=False)
        written.append(out_base.with_suffix(".parquet"))
    except ImportError:
        print("WARNING: pyarrow is not available; writing CSV only")
    df.to_csv(out_base.with_suffix(".csv"), index=False)
    written.append(out_base.with_suffix(".csv"))
    dic = out_base.with_suffix(".columns.csv")
    with dic.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "prefix", "meaning", "nullable"])
        w.writeheader()
        w.writerows(column_dictionary(list(df.columns)))
    written.append(dic)
    return written


def summary(rows: list[dict]) -> str:
    n = len(rows)
    cols = list(dict.fromkeys(k for r in rows for k in r))
    lines = [f"rows: {n}", "per-status: " + ", ".join(f"{k}={v}" for k, v in
                                                       sorted(Counter(r["status"] for r in rows).items())),
             f"distinct input_groups: {len({r['input_group'] for r in rows if r['input_group']})}",
             "null rate per column:"]
    for c in cols:
        rate = sum(1 for r in rows if r.get(c) is None) / n if n else 0
        lines.append(f"  {c:40s} {rate:6.1%}")
    return "\n".join(lines)


def make_dataset(root: Path, run_ids: list[str], out: str | None = None) -> int:
    all_rows, expected = [], 0
    for rid in run_ids:
        run_dir = root / "runs" / rid
        if not (run_dir / "run.json").exists():
            raise DatasetError(f"no such run: {run_dir}")
        rows, _ = build_rows(run_dir, root)
        n_att = len(read_jsonl(run_dir / "attempts.jsonl"))
        launched = sum(1 for d in read_jsonl(run_dir / "decisions.jsonl") if d.get("action") == "launched")
        with_pod = sum(1 for r in rows if r["pod_uid"])
        problems = check_rows(rows, expected_attempts=n_att)
        if launched != with_pod:
            problems.append(f"rows with a pod_uid ({with_pod}) != launched decisions ({launched})")
        missing = {t["task_id"] for t in read_jsonl(run_dir / "tasks.jsonl")} - {r["task_id"] for r in rows}
        if missing:
            problems.append(f"tasks without rows: {sorted(missing)}")
        if problems:
            raise DatasetError(f"{rid}: {len(problems)} dataset check failure(s):\n  " +
                               "\n  ".join(problems[:30]))
        all_rows += rows
        expected += n_att
    if len(run_ids) == 1:
        out_base = root / "runs" / run_ids[0] / "dataset"
    else:
        (root / "runs" / "datasets").mkdir(parents=True, exist_ok=True)
        out_base = root / "runs" / "datasets" / (out or "merged")
    for path in write_dataset(all_rows, out_base):
        print(f"wrote {path.relative_to(root)}")
    print(summary(all_rows))
    return 0
