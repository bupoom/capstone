"""Prometheus over the API server's service proxy (no port-forward), plus the per-run export.

Series are tied to one Pod *instance* by its uid, never by name alone (O1): cAdvisor's `id`
label is the container's cgroup path, which contains `pod<uid>` (cgroupfs driver) or
`pod<uid with _>` (systemd driver).
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from kubernetes import client

MAX_POINTS = 10_000  # Prometheus refuses > 11,000 points per series in one query_range

EXPORT_METRICS = (
    "container_cpu_usage_seconds_total",
    "container_memory_working_set_bytes",
    "container_memory_rss",
    "container_cpu_cfs_periods_total",
    "container_cpu_cfs_throttled_periods_total",
    "container_cpu_cfs_throttled_seconds_total",
    "container_memory_swap",
)

_UID_RE = re.compile(r"pod([0-9a-f]{8}[-_][0-9a-f]{4}[-_][0-9a-f]{4}[-_][0-9a-f]{4}[-_][0-9a-f]{12})")


def uid_from_cgroup_id(cgroup_id: str) -> str | None:
    m = _UID_RE.search(cgroup_id or "")
    return m.group(1).replace("_", "-") if m else None


def container_selector(namespace: str, pod: str, uid: str, container: str) -> str:
    """PromQL label matchers for one container of one Pod instance."""
    uid_u = uid.replace("-", "_")
    return (f'namespace="{namespace}",pod="{pod}",container="{container}",'
            f'id=~".*pod({uid}|{uid_u})(/|\\\\.slice/).+"')


def promql_regex_literal(text: str) -> str:
    """`text` as a literal inside a PromQL regex string ("..."): regex-escape it, then escape
    the backslashes for the PromQL string literal (which rejects e.g. a bare \\-)."""
    return re.escape(text).replace("\\", "\\\\")


def to_unix(t: dt.datetime) -> float:
    return t.timestamp()


@dataclass
class Prometheus:
    api: client.ApiClient
    namespace: str
    service: str
    port: int = 9090

    def _get(self, path: str, params: list[tuple[str, str]]) -> dict:
        method, url, headers, _, _ = self.api.param_serialize(
            "GET", "/api/v1/namespaces/{ns}/services/{svc}/proxy" + path,
            path_params={"ns": self.namespace, "svc": f"http:{self.service}:{self.port}"},
            query_params=params, auth_settings=["BearerToken"],
        )
        resp = self.api.call_api(method, url, header_params=headers, _request_timeout=120)
        resp.read()
        body = json.loads(resp.data)
        if resp.status != 200 or body.get("status") != "success":
            raise RuntimeError(f"Prometheus {path} failed ({resp.status}): {body}")
        return body["data"]

    def query(self, expr: str, at: dt.datetime | None = None) -> list[dict]:
        params = [("query", expr)]
        if at is not None:
            params.append(("time", f"{to_unix(at):.3f}"))
        return self._get("/api/v1/query", params)["result"]

    def query_range(self, expr: str, start: dt.datetime, end: dt.datetime, step_s: float) -> list[dict]:
        """query_range split into chunks of at most MAX_POINTS steps; series are merged."""
        merged: dict[str, dict] = {}
        t0, t_end = to_unix(start), to_unix(end)
        chunk = step_s * MAX_POINTS
        while t0 <= t_end:
            t1 = min(t0 + chunk, t_end)
            data = self._get("/api/v1/query_range", [
                ("query", expr), ("start", f"{t0:.3f}"), ("end", f"{t1:.3f}"), ("step", f"{step_s:g}"),
            ])
            for series in data["result"]:
                key = json.dumps(series["metric"], sort_keys=True)
                merged.setdefault(key, {"metric": series["metric"], "values": []})
                merged[key]["values"].extend(series["values"])
            t0 = t1 + step_s
        for s in merged.values():  # chunk edges can repeat a timestamp
            seen: dict[float, str] = {}
            for ts, v in s["values"]:
                seen[float(ts)] = v
            s["values"] = sorted(seen.items())
        return list(merged.values())

    def max_over_window(self, metric: str, selector: str, start: dt.datetime, end: dt.datetime,
                        step_s: float) -> tuple[float | None, set[str]]:
        """Max of a metric over [start, end] for the matching series, and the uids it came from."""
        series = self.query_range(f"{metric}{{{selector}}}", start, end, step_s)
        values = [float(v) for s in series for _, v in s["values"]]
        uids = {u for s in series if (u := uid_from_cgroup_id(s["metric"].get("id", "")))}
        return (max(values) if values else None), uids


def parse_duration_seconds(value: str) -> float:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(ms|s|m|h)", value.strip())
    if not m:
        raise ValueError(f"cannot parse duration {value!r}")
    return float(m.group(1)) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[m.group(2)]


def _chunks(items: list[str], size: int) -> Iterable[list[str]]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def export_run_metrics(
    prom: Prometheus,
    *,
    run_id: str,
    namespace: str,
    start: dt.datetime,
    end: dt.datetime,
    step_s: float,
    out_dir: Path,
    expected_uids: set[str] | None = None,
    metrics: Iterable[str] = EXPORT_METRICS,
) -> dict:
    """F4: save every container series of the run's Pods as Parquet, one file per metric.

    The run's Pods are found from kube-state-metrics (`kube_pod_labels` with the
    capstone/run-id label, allow-listed in monitoring-values.yaml), then cAdvisor series are
    kept only if the uid in their cgroup path belongs to one of those Pods.
    """
    import pandas as pd

    out_dir.mkdir(parents=True, exist_ok=True)
    pod_series = prom.query_range(
        f'kube_pod_labels{{namespace="{namespace}",label_capstone_run_id="{run_id}"}}', start, end, step_s)
    pods: dict[str, dict] = {}
    for s in pod_series:
        m = s["metric"]
        if m.get("uid"):
            pods[m["uid"]] = {"pod": m.get("pod"), "uid": m["uid"],
                              "task_id": m.get("label_capstone_task_id"),
                              "attempt": m.get("label_capstone_attempt")}
    pd.DataFrame(list(pods.values()), columns=["pod", "uid", "task_id", "attempt"]).to_parquet(
        out_dir / "pods.parquet", index=False)

    summary: dict = {
        "window": [start.isoformat(), end.isoformat()], "step_s": step_s,
        "pods_in_kube_state_metrics": len(pods), "metrics": {},
        "expected_pods_missing": sorted((expected_uids or set()) - set(pods)),
    }
    names = sorted({p["pod"] for p in pods.values() if p["pod"]})
    for metric in metrics:
        rows = []
        for group in _chunks(names, 40):
            expr = (f'{metric}{{namespace="{namespace}",container!="",container!="POD",'
                    f'pod=~"{"|".join(promql_regex_literal(n) for n in group)}"}}')
            for s in prom.query_range(expr, start, end, step_s):
                m = s["metric"]
                uid = uid_from_cgroup_id(m.get("id", ""))
                if uid not in pods:
                    continue  # same name, other Pod instance: never mix (O1)
                for ts, v in s["values"]:
                    rows.append({"run_id": run_id, "task_id": pods[uid]["task_id"],
                                 "attempt": pods[uid]["attempt"], "namespace": m.get("namespace"),
                                 "pod": m.get("pod"), "uid": uid, "container": m.get("container"),
                                 "metric": metric, "timestamp": float(ts), "value": float(v)})
        df = pd.DataFrame(rows, columns=["run_id", "task_id", "attempt", "namespace", "pod", "uid",
                                         "container", "metric", "timestamp", "value"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)
        df.to_parquet(out_dir / f"{metric}.parquet", index=False)
        summary["metrics"][metric] = {
            "rows": len(df), "pods": int(df["uid"].nunique()),
            "max": None if df.empty or math.isnan(df["value"].max()) else float(df["value"].max()),
        }
    (out_dir / "export.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary
