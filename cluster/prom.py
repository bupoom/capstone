"""Query the in-cluster Prometheus through the API server's service proxy.

Stdlib only, so it runs with the host python3 and needs no port-forward.
Configuration comes from the environment exported by cluster/lib.sh.

    python3 prom.py query 'up'
    python3 prom.py targets [--wait SECONDS]
"""

import argparse
import json
import os
import subprocess
import sys
import time
from urllib.parse import urlencode


def prom_get(path: str, params: dict[str, str] | None = None) -> dict:
    """GET a Prometheus HTTP API path and return the decoded `data` field."""
    namespace = os.environ["MONITORING_NAMESPACE"]
    service = os.environ["PROM_SERVICE"]
    url = f"/api/v1/namespaces/{namespace}/services/http:{service}:9090/proxy{path}"
    if params:
        url += "?" + urlencode(params)
    result = subprocess.run(
        ["kubectl", "--context", os.environ["KUBE_CONTEXT"], "get", "--raw", url],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Prometheus request failed: {result.stderr.strip()}")
    body = json.loads(result.stdout)
    if body.get("status") != "success":
        raise RuntimeError(f"Prometheus returned an error: {body}")
    return body["data"]


def query(expr: str) -> list[dict]:
    """Run an instant query and return the result vector."""
    return prom_get("/api/v1/query", {"query": expr})["result"]


def active_targets() -> list[dict]:
    return prom_get("/api/v1/targets", {"state": "active"})["activeTargets"]


def print_targets(targets: list[dict]) -> None:
    print(f"{'JOB':<28} {'INSTANCE':<24} {'HEALTH':<8} PATH")
    for t in sorted(targets, key=lambda t: (t["labels"].get("job", ""), t["scrapeUrl"])):
        labels = t["labels"]
        path = "/" + t["scrapeUrl"].split("/", 3)[-1]
        print(f"{labels.get('job', ''):<28} {labels.get('instance', ''):<24} {t['health']:<8} {path}")


def cmd_targets(wait: int) -> int:
    deadline = time.monotonic() + wait
    while True:
        try:
            targets = active_targets()
            error = None
        except RuntimeError as exc:
            targets, error = [], str(exc)
        down = [t for t in targets if t["health"] != "up"]
        if targets and not down:
            print_targets(targets)
            print(f"all {len(targets)} Prometheus targets are up")
            return 0
        if time.monotonic() >= deadline:
            break
        time.sleep(3)
    if error:
        print(f"ERROR: {error}", file=sys.stderr)
    else:
        print_targets(targets)
        print(f"ERROR: {len(down)} of {len(targets)} Prometheus targets are not up", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_query = sub.add_parser("query", help="run an instant query and print the JSON result")
    p_query.add_argument("expr")
    p_targets = sub.add_parser("targets", help="list active targets; exit 1 if any is not up")
    p_targets.add_argument("--wait", type=int, default=0, help="seconds to wait for all targets")
    args = parser.parse_args()

    if args.command == "query":
        print(json.dumps(query(args.expr), indent=2))
        return 0
    return cmd_targets(args.wait)


if __name__ == "__main__":
    sys.exit(main())
