#!/usr/bin/env python3
"""List the runs under runs/, oldest first (`make runs`). Reads run.json only; stdlib only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FMT = "{:<22} {:<6} {:<10} {:<8} {:<11} {:>5} {:>7}  {}"


def row(run_dir: Path) -> str:
    try:
        record = json.loads((run_dir / "run.json").read_text())
    except (OSError, ValueError) as exc:
        return f"{run_dir.name:<22} unreadable run.json: {exc}"
    workload = record.get("workload") or {}
    config = workload.get("config") or {}
    return FMT.format(
        run_dir.name,
        record.get("kind") or "-",
        record.get("status") or "-",
        workload.get("name") or "-",
        (record.get("strategy") or {}).get("name") or "-",
        config.get("tasks", "-"),
        "yes" if (run_dir / "dataset.parquet").exists() else "no",
        config.get("input_glob") or "-",
    )


def main(runs: Path = ROOT / "runs") -> int:
    found = sorted(p.parent for p in runs.glob("*/run.json"))
    if not found:
        print(f"no runs in {runs}")
        return 0
    print(FMT.format("RUN ID", "KIND", "STATUS", "WORKLOAD", "STRATEGY", "TASKS", "DATASET", "INPUT"))
    for run_dir in found:
        print(row(run_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
