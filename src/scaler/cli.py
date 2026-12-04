"""`python -m scaler run --workload <w> --strategy <s> [--input <glob>] [--param section.key=v ...]`.

Normally started through `make run` (cluster/run.sh), which exports the environment this reads.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from scaler import config as cfg
from scaler import engine, kube, spec
from scaler.logging import setup_logging
from scaler.prometheus import Prometheus, export_run_metrics, parse_duration_seconds
from scaler.runrecord import Run
from scaler.strategy import build_strategy

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_ENV = ("KUBE_CONTEXT", "EXPERIMENTS_NAMESPACE", "AGENT_NODE", "EXPERIMENT_NODE_LABEL",
                "WORKLOAD_DATA_DIR", "WORKLOAD_DATA_NODE_DIR", "MONITORING_NAMESPACE", "PROM_SERVICE",
                "PROM_SCRAPE_INTERVAL")
# Prometheus scrapes cAdvisor every few seconds; wait this long after the last Pod before exporting.
EXPORT_SETTLE_SECONDS = 20


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m scaler")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run a workload through the engine")
    run.add_argument("--workload", required=True)
    run.add_argument("--strategy", required=True)
    run.add_argument("--input", help="glob relative to the for_each volume's data_path (quote it)")
    run.add_argument("--param", action="append", default=[], metavar="SECTION.KEY=VALUE")
    ds = sub.add_parser("dataset", help="build the dataset of one or more finished runs")
    ds.add_argument("--run", action="append", required=True, metavar="RUN_ID")
    ds.add_argument("--out", help="name of the merged dataset (several runs)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging()
    if args.command == "dataset":
        from scaler import dataset
        try:
            return dataset.make_dataset(ROOT, args.run, args.out)
        except dataset.DatasetError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    missing = [v for v in REQUIRED_ENV if not os.environ.get(v)]
    if missing:
        print(f"ERROR: missing environment: {', '.join(missing)} (start through 'make run')",
              file=sys.stderr)
        return 2
    try:
        config = cfg.load(ROOT, args.param)
        strategy = build_strategy(args.strategy, config, ROOT)
        workflow = spec.load_workflow(ROOT / "workloads" / args.workload)
        data_dir = Path(os.environ["WORKLOAD_DATA_DIR"])
        instances = spec.expand(workflow, data_dir, args.input)
        views = engine.task_views(instances, features=spec.load_features(workflow),
                                  input_group=spec.load_input_group(workflow))
    except (cfg.ConfigError, spec.SpecError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    label_key, label_value = os.environ["EXPERIMENT_NODE_LABEL"].split("=", 1)
    namespace = os.environ["EXPERIMENTS_NAMESPACE"]
    api = kube.api_client(os.environ["KUBE_CONTEXT"])
    run = Run.start(ROOT, kind="run", workload=workflow.name, strategy=strategy.name,
                    strategy_params=config.get(strategy.name, {}),
                    workload_config={"input_glob": args.input, "tasks": len(instances),
                                     "resources": workflow.resources,
                                     "timeout_seconds": workflow.timeout_seconds},
                    images=[workflow.image])
    if provenance := getattr(strategy, "provenance", None):
        run.record["config"]["strategy_provenance"] = provenance
    run.record["config"]["engine"] = config["engine"]
    run.record["config"]["checks"] = config["checks"]
    run.record["config"]["params_overridden"] = args.param
    run.save()
    for _, row in views.values():
        run.append("tasks.jsonl", row)
    print(f"==> run {run.run_id} -> {run.dir.relative_to(ROOT)}: {len(instances)} task(s), "
          f"strategy {strategy.name}", flush=True)

    cluster = kube.KubeCluster(api, namespace, os.environ["AGENT_NODE"], run.run_id)
    eng = engine.Engine(workflow=workflow, instances=instances, views={i: v for i, (v, _) in views.items()},
                        strategy=strategy, config=config, cluster=cluster, run=run, namespace=namespace,
                        node_label=(label_key, label_value),
                        data_node_dir=os.environ["WORKLOAD_DATA_NODE_DIR"], data_dir=data_dir)
    started = dt.datetime.now(dt.UTC)
    status, summary = "failed", {}
    try:
        summary = eng.run_all()
        status = "completed"
    except KeyboardInterrupt:
        status = "aborted"
        print("ERROR: interrupted; Pods of this run are deleted", file=sys.stderr)
    except Exception as exc:
        run.record["error"] = repr(exc)
        print(f"ERROR: {exc!r}", file=sys.stderr)
    finally:
        cluster.cleanup()
    try:
        time.sleep(EXPORT_SETTLE_SECONDS if eng.history else 0)
        prom = Prometheus(api, os.environ["MONITORING_NAMESPACE"], os.environ["PROM_SERVICE"])
        uids = {r.pod_uid for r in eng.history if r.pod_uid}
        run.record["metrics_export"] = export_run_metrics(
            prom, run_id=run.run_id, namespace=namespace, start=started - dt.timedelta(seconds=5),
            end=dt.datetime.now(dt.UTC), step_s=parse_duration_seconds(os.environ["PROM_SCRAPE_INTERVAL"]),
            out_dir=run.metrics_dir, expected_uids=uids)
    except Exception as exc:  # the measurements in attempts.jsonl stand on their own
        run.record["metrics_export"] = {"error": repr(exc)}
        print(f"WARNING: Prometheus export failed: {exc!r}", file=sys.stderr)
    run.finish(status, summary=summary)
    print(f"==> run {run.run_id} {status}: {json.dumps(summary)}")
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
