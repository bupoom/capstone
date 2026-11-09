"""Series selection by Pod uid (O1) and the per-run export, with a fake Prometheus."""

import datetime as dt
import json
import re

import pandas as pd
import pytest

from scaler.prometheus import (
    Prometheus,
    container_selector,
    export_run_metrics,
    parse_duration_seconds,
    promql_regex_literal,
    uid_from_cgroup_id,
)

UID_NEW = "2ce40961-2bab-4c81-bba7-da88d382158c"
UID_OLD = "f153c6fa-b554-442d-8409-7511b9779844"


def test_uid_from_cgroupfs_and_systemd_paths():
    assert uid_from_cgroup_id(f"/kubepods/burstable/pod{UID_NEW}/7c76") == UID_NEW
    assert uid_from_cgroup_id(f"/kubepods/pod{UID_NEW}/7c76") == UID_NEW
    systemd = f"/kubepods.slice/kubepods-pod{UID_NEW.replace('-', '_')}.slice/cri-containerd-7c.scope"
    assert uid_from_cgroup_id(systemd) == UID_NEW
    assert uid_from_cgroup_id("/system.slice/docker.service") is None


def test_container_selector_regex_matches_only_that_uid():
    sel = container_selector("experiments", "p", UID_NEW, "work")
    assert 'pod="p"' in sel and 'container="work"' in sel
    # PromQL string unescaping turns \\. into \. ; check the regex itself.
    regex = re.search(r'id=~"(.*)"', sel).group(1).replace("\\\\", "\\")
    assert re.fullmatch(regex, f"/kubepods/burstable/pod{UID_NEW}/abc")
    assert re.fullmatch(regex, f"/kubepods.slice/kubepods-pod{UID_NEW.replace('-', '_')}.slice/x.scope")
    assert not re.fullmatch(regex, f"/kubepods/burstable/pod{UID_OLD}/abc")
    assert not re.fullmatch(regex, f"/kubepods/burstable/pod{UID_NEW}")  # pod-level cgroup


def test_promql_regex_literal():
    lit = promql_regex_literal("smoke-ok-20261109t162250z-ad9b.x")
    regex = lit.replace("\\\\", "\\")  # what PromQL hands to the regex engine
    assert "\\\\-" in lit                    # backslash itself escaped for the string literal
    assert re.fullmatch(regex, "smoke-ok-20261109t162250z-ad9b.x")
    assert not re.fullmatch(regex, "smoke-ok-20261109t162250z-ad9bXx")


def test_parse_duration():
    assert parse_duration_seconds("5s") == 5
    assert parse_duration_seconds("1m") == 60
    assert parse_duration_seconds("500ms") == 0.5
    with pytest.raises(ValueError):
        parse_duration_seconds("5")


class FakeProm(Prometheus):
    """Answers query_range from canned series; records the queries."""

    def __init__(self, series_by_metric):
        super().__init__(api=None, namespace="monitoring", service="kps-prometheus")
        self.series_by_metric = series_by_metric
        self.queries = []

    def query_range(self, expr, start, end, step_s):
        self.queries.append(expr)
        return self.series_by_metric.get(expr.split("{", 1)[0], [])


def cad(pod, uid, values, container="work"):
    return {"metric": {"namespace": "experiments", "pod": pod, "container": container,
                       "id": f"/kubepods/pod{uid}/c0ffee"}, "values": values}


def test_export_keeps_only_the_runs_pod_instances(tmp_path):
    t = dt.datetime(2026, 11, 10, 8, 0, tzinfo=dt.UTC)
    fake = FakeProm({
        "kube_pod_labels": [{"metric": {"pod": "p1", "uid": UID_NEW, "label_capstone_task_id": "a",
                                        "label_capstone_attempt": "1"}, "values": [[1, "1"]]}],
        "container_memory_working_set_bytes": [
            cad("p1", UID_NEW, [[1000.0, "100"], [1005.0, "150"]]),
            cad("p1", UID_OLD, [[900.0, "999"]]),     # same name, earlier instance: must be dropped
        ],
    })
    summary = export_run_metrics(fake, run_id="r1", namespace="experiments", start=t, end=t, step_s=5,
                                 out_dir=tmp_path, expected_uids={UID_NEW, UID_OLD},
                                 metrics=["container_memory_working_set_bytes", "container_memory_swap"])
    df = pd.read_parquet(tmp_path / "container_memory_working_set_bytes.parquet")
    assert set(df["uid"]) == {UID_NEW}
    assert list(df["value"]) == [100.0, 150.0]
    assert str(df["timestamp"].dt.tz) == "UTC"
    assert summary["metrics"]["container_memory_working_set_bytes"] == {"rows": 2, "pods": 1, "max": 150.0}
    assert summary["metrics"]["container_memory_swap"]["rows"] == 0
    assert summary["expected_pods_missing"] == [UID_OLD]
    assert 'label_capstone_run_id="r1"' in fake.queries[0]
    assert json.loads((tmp_path / "export.json").read_text())["pods_in_kube_state_metrics"] == 1
    assert len(pd.read_parquet(tmp_path / "pods.parquet")) == 1
