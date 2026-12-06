#!/usr/bin/env python3
"""Build docs/viewer/index.html: one offline page to view and compare runs (`make viewer`).

Reads runs/<run-id>/{run.json,attempts.jsonl,decisions.jsonl,dataset.parquet} and
ml/results/predictions.csv, computes every number from those files and embeds the result as JSON
in a single HTML file (no CDN, no network; charts are hand-written SVG). Read only: it never writes
under runs/ or ml/.

Definitions follow docs/reports/predictive-vs-na.md and docs/methodology/phase1-collection-results.md:
headroom = applied memory limit - target anon peak, per succeeded attempt; over-provision is its
mean, the percentage is the mean of the per-attempt ratio headroom / anon peak.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
LOW_HEADROOM_MIB = 150.0

# Strategy pairs that ran on the same inputs. Only these are compared side by side.
PAIRS = [
    {"id": "gen60", "title": "NA vs Predictive: generated bins (60 inputs)",
     "runs": ["20261117t212859z-034a", "20261205t050833z-e777"]},
    {"id": "copy100", "title": "NA vs VPA-analog: copy bins (100 inputs)",
     "runs": ["20261117t144835z-b015", "20261118t032242z-c3dc"]},
]

_QTY = re.compile(r"^(\d+(?:\.\d+)?)(Ki|Mi|Gi)?$")
_UNIT = {None: 1, "Ki": 1024, "Mi": MIB, "Gi": 1024 * MIB}


def quantity_bytes(text: str) -> float:
    """Kubernetes memory quantity (binary suffixes only) to bytes."""
    m = _QTY.match(text.strip())
    if not m:
        raise ValueError(f"unsupported memory quantity: {text!r}")
    return float(m.group(1)) * _UNIT[m.group(2)]


def _ts(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)


def _mib(value) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value) / MIB


def read_jsonl(path: Path) -> list[dict]:
    with path.open() as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ---------------------------------------------------------------- free Allocatable of the agent

def node_exporter_request_bytes(values_path: Path) -> float | None:
    """prometheus-node-exporter.resources.requests.memory from cluster/monitoring-values.yaml."""
    try:
        import yaml
    except ImportError:  # pragma: no cover - pyyaml is a package dependency
        return None
    if not values_path.exists():
        return None
    values = yaml.safe_load(values_path.read_text()) or {}
    mem = (((values.get("prometheus-node-exporter") or {}).get("resources") or {})
           .get("requests") or {}).get("memory")
    return quantity_bytes(str(mem)) if mem else None


def free_allocatable(run: dict, agent_node: str | None, exporter_bytes: float | None) -> dict:
    """Agent Allocatable from run.json minus the node-exporter request (predictive-vs-na.md)."""
    nodes = (run.get("host_spec") or {}).get("nodes") or []
    node = next((n for n in nodes if n.get("name") == agent_node), None)
    if node is None:
        node = next((n for n in nodes if "agent" in (n.get("name") or "")), None)
    mem = ((node or {}).get("allocatable") or {}).get("memory")
    if not mem:
        return {"allocatable_mib": None, "free_mib": None, "exporter_mib": _mib(exporter_bytes)}
    alloc = quantity_bytes(mem) / MIB
    exp = _mib(exporter_bytes)
    return {"node": node.get("name"), "allocatable_mib": alloc, "exporter_mib": exp,
            "free_mib": alloc - exp if exp is not None else None}


# ---------------------------------------------------------------- one run

def attempt_rows(dataset, attempts: list[dict], reasons: dict) -> list[dict]:
    """One row per attempt. Target and features from dataset.parquet when present."""
    rows = []
    if dataset is not None:
        xcol = "pre_total_length" if "pre_total_length" in dataset.columns else "pre_file_size_bytes"
        for r in dataset.to_dict("records"):
            rows.append({
                "task_id": r["task_id"], "attempt": int(r["attempt"]), "round": int(r["round"]),
                "status": r["status"], "task_status": r.get("task_status"),
                "limit_mib": _mib(r.get("applied_memory_bytes")),
                "decided_mib": _mib(r.get("decided_memory_bytes")),
                "peak_mib": _mib(r.get("target_anon_peak_bytes")) if r["status"] == "succeeded" else None,
                "x": None if r.get(xcol) is None else float(r[xcol]), "x_name": xcol,
                "cpu_s": None if r.get("diag_cpu_seconds") is None else float(r["diag_cpu_seconds"]),
                "reason": reasons.get((r["task_id"], int(r["attempt"]))),
            })
        return rows
    for a in attempts:  # no dataset: no validated target, limits only
        rows.append({
            "task_id": a["task_id"], "attempt": int(a["attempt"]), "round": int(a["round"]),
            "status": a.get("status"), "task_status": a.get("task_status"),
            "limit_mib": _mib(a.get("applied_memory_bytes")),
            "decided_mib": _mib(a.get("decided_memory_bytes")),
            "peak_mib": None, "x": None, "x_name": None, "cpu_s": None,
            "reason": reasons.get((a["task_id"], int(a["attempt"]))),
        })
    return rows


def rounds_summary(rows: list[dict], decisions: list[dict], free_mib: float | None) -> list[dict]:
    """Per round: Pods launched, sum of limits, and whether the first three planned decisions fit."""
    by_round: dict[int, list[dict]] = {}
    for d in decisions:
        by_round.setdefault(int(d["round"]), []).append(d)
    pods: dict[int, list[dict]] = {}
    for r in rows:
        pods.setdefault(r["round"], []).append(r)
    out = []
    for rnd in sorted(set(pods) | set(by_round)):
        plan = by_round.get(rnd, [])
        first3 = plan[:3]
        first3_mib = sum(d["memory_bytes"] for d in first3) / MIB if len(first3) == 3 else None
        launched = pods.get(rnd, [])
        out.append({
            "round": rnd, "pods": len(launched),
            "sum_limit_mib": sum(p["limit_mib"] or 0 for p in launched),
            "sum_peak_mib": (sum(p["peak_mib"] for p in launched)
                             if launched and all(p["peak_mib"] is not None for p in launched) else None),
            "tasks": [p["task_id"] for p in launched],
            "limits_mib": [p["limit_mib"] for p in launched],
            "planned": len(plan),
            # The first planned decision that was not launched (what did not fit, or was capped).
            "next_mib": next((d["memory_bytes"] / MIB for d in plan if d.get("action") == "deferred"), None),
            "first3_mib": first3_mib,
            "three_do_not_fit": (len(launched) < 3 and first3_mib is not None and free_mib is not None
                                 and first3_mib > free_mib),
        })
    return out


def pair_metrics(run: dict) -> dict:
    """The comparison table of one run. Same definitions as predictive-vs-na.md."""
    rows = run["attempts"]
    tasks: dict[str, dict] = {}
    for r in rows:
        tasks.setdefault(r["task_id"], r)
        if r["attempt"] >= tasks[r["task_id"]]["attempt"]:
            tasks[r["task_id"]] = r
    ok = [r for r in rows if r["status"] == "succeeded" and r["peak_mib"] is not None]
    head = [r["limit_mib"] - r["peak_mib"] for r in ok]
    ratio = [(r["limit_mib"] - r["peak_mib"]) / r["peak_mib"] for r in ok]
    limits = [r["limit_mib"] for r in rows if r["limit_mib"] is not None]
    rnds = run["rounds"]
    cpu = [r["cpu_s"] for r in rows if r["cpu_s"] is not None]
    statuses: dict[str, int] = {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    return {
        "tasks": len(tasks),
        "succeeded": sum(1 for t in tasks.values() if t["task_status"] == "succeeded"),
        "oom_first": sum(1 for r in rows if r["attempt"] == 1 and r["status"] == "oom"),
        "attempts": len(rows),
        "statuses": statuses,
        "mean_limit_mib": sum(limits) / len(limits) if limits else None,
        "min_limit_mib": min(limits) if limits else None,
        "max_limit_mib": max(limits) if limits else None,
        "mean_round_sum_mib": (sum(x["sum_limit_mib"] for x in rnds if x["pods"]) /
                               sum(1 for x in rnds if x["pods"])) if rnds else None,
        "overprov_mib": sum(head) / len(head) if head else None,
        "overprov_pct": 100 * sum(ratio) / len(ratio) if ratio else None,
        "min_headroom_mib": min(head) if head else None,
        "low_headroom": sum(1 for h in head if h < LOW_HEADROOM_MIB),
        "n_headroom": len(head),
        "wall_s": run["wall_s"],
        "rounds": sum(1 for x in rnds if x["pods"]),
        "rounds_3plus": sum(1 for x in rnds if x["pods"] >= 3),
        "rounds_3plus_ids": [x["round"] for x in rnds if x["pods"] >= 3],
        "cpu_s": sum(cpu) if len(cpu) == len(rows) and cpu else None,
        "evicted": statuses.get("evicted", 0),
        "events_file": run["events_file"],
        "events_lines": run["events_lines"],
    }


def load_run(run_dir: Path, exporter_bytes: float | None) -> dict | None:
    try:
        meta = json.loads((run_dir / "run.json").read_text())
    except (OSError, ValueError):
        return None
    if meta.get("kind") != "run" or not (run_dir / "attempts.jsonl").exists():
        return None
    attempts = read_jsonl(run_dir / "attempts.jsonl")
    decisions = read_jsonl(run_dir / "decisions.jsonl") if (run_dir / "decisions.jsonl").exists() else []
    reasons = {(d["task"], int(d["attempt"])): d.get("reason")
               for d in decisions if d.get("action") == "launched"}
    dataset = None
    if (run_dir / "dataset.parquet").exists():
        import pandas as pd
        dataset = pd.read_parquet(run_dir / "dataset.parquet")
        dataset = dataset.astype(object).where(dataset.notna(), None)
    agent = next((a.get("node") for a in attempts if a.get("node")), None)
    free = free_allocatable(meta, agent, exporter_bytes)
    rows = attempt_rows(dataset, attempts, reasons)
    rows.sort(key=lambda r: (r["round"], r["task_id"], r["attempt"]))
    started, finished = meta.get("started_at"), meta.get("finished_at")
    host = (meta.get("host_spec") or {}).get("host") or {}
    strategy = meta.get("strategy") or {}
    run = {
        "id": run_dir.name,
        "strategy": strategy.get("name"),
        "params": strategy.get("params") or {},
        "overridden": ((meta.get("config") or {}).get("params_overridden")) or [],
        "max_attempts": ((meta.get("config") or {}).get("engine") or {}).get("max_attempts"),
        "workload": (meta.get("workload") or {}).get("name"),
        "input_glob": ((meta.get("workload") or {}).get("config") or {}).get("input_glob"),
        "resources": ((meta.get("workload") or {}).get("config") or {}).get("resources") or {},
        "status": meta.get("status"),
        "commit": ((meta.get("git") or {}).get("commit") or "")[:7],
        "kernel": host.get("kernel"),
        "started_at": started, "finished_at": finished,
        "wall_s": (_ts(finished) - _ts(started)).total_seconds() if started and finished else None,
        "has_dataset": dataset is not None,
        "events_file": (run_dir / "events.jsonl").exists(),
        "events_lines": (len(read_jsonl(run_dir / "events.jsonl"))
                         if (run_dir / "events.jsonl").exists() else None),
        "alloc": free,
        "attempts": rows,
    }
    run["rounds"] = rounds_summary(rows, decisions, free["free_mib"])
    run["metrics"] = pair_metrics(run)
    return run


# ---------------------------------------------------------------- ML

def ml_metrics(rows: list[dict]) -> dict:
    """MAE, MAPE, max under-prediction (actual - predicted) and count of under-predictions."""
    err = [r["actual"] - r["pred"] for r in rows]
    return {
        "n": len(rows),
        "mae": sum(abs(e) for e in err) / len(err),
        "mape": 100 * sum(abs(e) / r["actual"] for e, r in zip(err, rows, strict=True)) / len(err),
        "max_under": max(max(err), 0.0),
        "n_under": sum(1 for e in err if e > 0),
    }


def load_ml(results: Path) -> dict | None:
    path = results / "predictions.csv"
    if not path.exists():
        return None
    with path.open() as fh:
        rows = [{"evaluation": r["evaluation"], "split": r["split"], "model": r["model"],
                 "task_id": r["task_id"], "length": float(r["total_length"]),
                 "actual": float(r["actual_mib"]), "pred": float(r["predicted_mib"])}
                for r in csv.DictReader(fh)]
    table = []
    models = sorted({r["model"] for r in rows}, key=["linear", "xgboost", "mlp"].index)
    for ev in sorted({r["evaluation"] for r in rows}):
        sub = [r for r in rows if r["evaluation"] == ev]
        # A: each direction and both pooled; B: the folds pooled (out-of-fold predictions).
        splits = sorted({r["split"] for r in sub}) if ev == "A" else []
        for split in [*splits, "pooled"]:
            for m in models:
                part = [r for r in sub if r["model"] == m and split in ("pooled", r["split"])]
                if part:
                    table.append({"evaluation": ev, "split": split, "model": m, **ml_metrics(part)})
    info = None
    if (results / "info.json").exists():
        info = json.loads((results / "info.json").read_text())
    return {"rows": rows, "table": table, "models": models,
            "run_id": (info or {}).get("run_id"),
            "kfold_seen_frac": (info or {}).get("kfold_test_contigs_seen_in_train_frac"),
            "mlp_seeds": mlp_seed_spread(results / "mlp_seeds.csv")}


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def mlp_seed_spread(path: Path) -> list[dict]:
    """Min / median / max of MAE and max under-prediction over the MLP seeds, per A direction."""
    if not path.exists():
        return []
    with path.open() as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for split in sorted({r["split"] for r in rows}):
        part = [r for r in rows if r["split"] == split]
        mae = [float(r["mae_mib"]) for r in part]
        under = [float(r["max_under_mib"]) for r in part]
        out.append({"split": split, "seeds": len(part),
                    "mae": [min(mae), _median(mae), max(mae)],
                    "max_under": [min(under), _median(under), max(under)]})
    return out


# ---------------------------------------------------------------- page

def build(runs_dir: Path, results_dir: Path, values_path: Path) -> dict:
    exporter = node_exporter_request_bytes(values_path)
    runs = [r for r in (load_run(p, exporter) for p in sorted(runs_dir.iterdir()) if p.is_dir()) if r]
    by_id = {r["id"]: r for r in runs}
    pairs = []
    for p in PAIRS:
        if all(rid in by_id for rid in p["runs"]):
            pairs.append({**p, "metrics": [by_id[rid]["metrics"] for rid in p["runs"]],
                          "strategies": [by_id[rid]["strategy"] for rid in p["runs"]]})
        else:
            pairs.append({**p, "missing": [rid for rid in p["runs"] if rid not in by_id]})
    return {
        "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "low_headroom_mib": LOW_HEADROOM_MIB,
        "pairs": pairs,
        "runs": runs,
        "ml": load_ml(results_dir),
    }


def render(data: dict, template: Path) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("</", "<\\/")  # keep </script> out of the JSON
    return template.read_text().replace("/*__DATA__*/null", payload, 1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=Path, default=ROOT / "runs")
    ap.add_argument("--ml-results", type=Path, default=ROOT / "ml" / "results")
    ap.add_argument("--values", type=Path, default=ROOT / "cluster" / "monitoring-values.yaml")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "viewer" / "index.html")
    args = ap.parse_args(argv)
    data = build(args.runs, args.ml_results, args.values)
    html = render(data, Path(__file__).with_name("viewer_template.html"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html)
    print(f"wrote {args.out} ({len(data['runs'])} runs, {len(html) // 1024} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
