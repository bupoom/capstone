"""Run ID and run record: every run gets runs/<run-id>/ with run.json, logs/ and metrics/.

run.json is rewritten atomically at start and at finish, so an aborted run still leaves a
record (status "running", no finished_at).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import secrets
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1
LABEL_PREFIX = "capstone/"
RUN_ID_RE = re.compile(r"^\d{8}t\d{6}z-[0-9a-f]{4}$")
REDACT_RE = re.compile(r"PASSWORD|SECRET|TOKEN", re.IGNORECASE)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def iso(t: dt.datetime | None) -> str | None:
    return None if t is None else t.astimezone(dt.UTC).isoformat(timespec="milliseconds")


def new_run_id(now: dt.datetime | None = None, suffix: str | None = None) -> str:
    """Sortable, unique, and valid both as a label value and inside a Pod name."""
    now = now or utcnow()
    run_id = f"{now.astimezone(dt.UTC):%Y%m%dt%H%M%Sz}-{suffix or secrets.token_hex(2)}"
    if not RUN_ID_RE.match(run_id):
        raise ValueError(f"invalid run id {run_id!r}")
    return run_id


def pod_labels(run_id: str, task_id: str, attempt: int, strategy: str) -> dict[str, str]:
    return {
        f"{LABEL_PREFIX}run-id": run_id,
        f"{LABEL_PREFIX}task-id": task_id,
        f"{LABEL_PREFIX}attempt": str(attempt),
        f"{LABEL_PREFIX}strategy": strategy,
    }


def _run(*cmd: str, cwd: Path | None = None) -> str | None:
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def git_info(root: Path) -> dict:
    """Commit and dirty flag; each is None when git cannot tell (O9)."""
    commit = _run("git", "-C", str(root), "rev-parse", "HEAD")
    status = _run("git", "-C", str(root), "status", "--porcelain")
    return {
        "commit": commit.strip() if commit else None,
        "dirty": None if status is None else bool(status.strip()),
    }


def parse_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of a simple env file; secrets are redacted."""
    out: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        out[key] = "<redacted>" if REDACT_RE.search(key) else value
    return out


def sanitize_image_name(image: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", image)


def image_record_path(root: Path, image: str) -> Path:
    return root / "runs" / "images" / f"{sanitize_image_name(image)}.json"


def read_image_record(root: Path, image: str) -> dict | None:
    """The identity written when the image was imported into the cluster (O6), or None."""
    path = image_record_path(root, image)
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def cpu_governors(sys_cpu: Path = Path("/sys/devices/system/cpu")) -> list[str] | None:
    """Distinct cpufreq scaling governors over all CPUs (sorted), or None if the host has none."""
    found = set()
    for f in sys_cpu.glob("cpu[0-9]*/cpufreq/scaling_governor"):
        with contextlib.suppress(OSError):
            found.add(f.read_text().strip())
    return sorted(found) or None


def read_loadavg(path: Path = Path("/proc/loadavg")) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def host_spec(root: Path) -> dict | None:
    out = _run(sys.executable, str(root / "cluster" / "host_spec.py"), cwd=root)
    try:
        return json.loads(out) if out else None
    except ValueError:
        return None


def _write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")
    os.replace(tmp, path)


@dataclass
class Run:
    root: Path
    run_id: str
    kind: str
    record: dict = field(default_factory=dict)

    @property
    def dir(self) -> Path:
        return self.root / "runs" / self.run_id

    @property
    def logs_dir(self) -> Path:
        return self.dir / "logs"

    @property
    def metrics_dir(self) -> Path:
        return self.dir / "metrics"

    @classmethod
    def start(
        cls,
        root: Path,
        *,
        kind: str,
        workload: str,
        strategy: str,
        strategy_params: dict | None = None,
        workload_config: dict | None = None,
        images: list[str] | None = None,
        run_id: str | None = None,
        collect_host_spec: bool = True,
    ) -> Run:
        run = cls(root=root, run_id=run_id or new_run_id(), kind=kind)
        run.dir.mkdir(parents=True, exist_ok=False)
        run.logs_dir.mkdir()
        run.metrics_dir.mkdir()
        cluster_dir = root / "cluster"
        config = {}
        for name in ("versions.env", "cluster.env"):
            path = cluster_dir / name
            config[name] = parse_env_file(path) if path.exists() else None
        run.record = {
            "schema_version": SCHEMA_VERSION,
            "run_id": run.run_id,
            "kind": kind,
            "status": "running",
            "started_at": iso(utcnow()),
            "finished_at": None,
            "git": git_info(root),
            "strategy": {"name": strategy, "params": strategy_params or {}},
            "workload": {"name": workload, "config": workload_config},
            "images": {img: read_image_record(root, img) for img in (images or [])},
            "pod_image_ids": {},
            "config": config,
            "host_spec": host_spec(root) if collect_host_spec else None,
            "cpu_governor": cpu_governors(),
            "loadavg": read_loadavg(),
            "warmup": None,
            "attempts": 0,
            "metrics_export": None,
        }
        run.save()
        return run

    def save(self) -> None:
        _write_json_atomic(self.dir / "run.json", self.record)

    def append(self, name: str, row: dict) -> None:
        """Append one JSON line to runs/<run-id>/<name> (tasks.jsonl, decisions.jsonl, ...)."""
        with (self.dir / name).open("a") as f:
            f.write(json.dumps(row, sort_keys=False, default=str) + "\n")

    def add_attempt(self, attempt: dict) -> None:
        self.append("attempts.jsonl", attempt)
        self.record["attempts"] += 1
        image, image_id = attempt.get("image"), attempt.get("image_id")
        if image and image_id:
            self.record["pod_image_ids"].setdefault(image, [])
            if image_id not in self.record["pod_image_ids"][image]:
                self.record["pod_image_ids"][image].append(image_id)
        self.save()

    def finish(self, status: str, **extra: object) -> None:
        self.record.update(extra)
        self.record["status"] = status
        self.record["finished_at"] = iso(utcnow())
        self.save()
