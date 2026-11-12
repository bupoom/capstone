"""Run ID, labels, config snapshot and run.json lifecycle (no cluster)."""

import datetime as dt
import json
import re
import subprocess

import pytest

from scaler.runrecord import (
    Run,
    git_info,
    image_record_path,
    new_run_id,
    parse_env_file,
    pod_labels,
    read_image_record,
)

LABEL_VALUE = re.compile(r"^(([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9])?$")
DNS_1123 = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")


def test_run_id_format_and_validity():
    rid = new_run_id(dt.datetime(2026, 11, 10, 8, 30, 5, tzinfo=dt.UTC), suffix="0a1b")
    assert rid == "20261110t083005z-0a1b"
    assert LABEL_VALUE.match(rid) and len(rid) <= 63
    assert DNS_1123.match(f"task-{rid}-a1")
    assert new_run_id() != new_run_id()  # random suffix
    with pytest.raises(ValueError):
        new_run_id(suffix="XYZ!")


def test_pod_labels_are_valid():
    labels = pod_labels("20261110t083005z-0a1b", "bin_synth_1", 2, "vpa")
    assert labels == {"capstone/run-id": "20261110t083005z-0a1b", "capstone/task-id": "bin_synth_1",
                      "capstone/attempt": "2", "capstone/strategy": "vpa"}
    assert all(LABEL_VALUE.match(v) for v in labels.values())


def test_parse_env_file_redacts_secrets(tmp_path):
    f = tmp_path / "x.env"
    f.write_text("# c\nAGENT_MEMORY=6g\nexport A=\"q\"\nGRAFANA_ADMIN_PASSWORD=hunter2\nAPI_TOKEN='t'\n\n")
    assert parse_env_file(f) == {"AGENT_MEMORY": "6g", "A": "q",
                                 "GRAFANA_ADMIN_PASSWORD": "<redacted>", "API_TOKEN": "<redacted>"}


def test_git_info_unknown_outside_a_repo(tmp_path):
    assert git_info(tmp_path) == {"commit": None, "dirty": None}


def test_git_info_in_a_repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "f").write_text("x")
    info = git_info(tmp_path)
    assert info["commit"] is None          # no commit yet
    assert info["dirty"] is True


def test_image_record_round_trip(tmp_path):
    path = image_record_path(tmp_path, "capstone/dummy-stress:0.1.0")
    assert path.name == "capstone_dummy-stress_0.1.0.json"
    assert read_image_record(tmp_path, "capstone/dummy-stress:0.1.0") is None
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"agent_image_id": "sha256:abc"}))
    assert read_image_record(tmp_path, "capstone/dummy-stress:0.1.0") == {"agent_image_id": "sha256:abc"}


def test_run_lifecycle(tmp_path):
    (tmp_path / "cluster").mkdir()
    (tmp_path / "cluster" / "cluster.env").write_text("AGENT_MEMORY=6g\nGRAFANA_ADMIN_PASSWORD=x\n")
    run = Run.start(tmp_path, kind="test", workload="dummy", strategy="na",
                    strategy_params={"memory": "1Gi"}, images=["img:1"], run_id="20261110t083005z-0a1b",
                    collect_host_spec=False)
    rec = json.loads((run.dir / "run.json").read_text())
    assert rec["status"] == "running" and rec["finished_at"] is None
    assert rec["config"]["cluster.env"]["GRAFANA_ADMIN_PASSWORD"] == "<redacted>"
    assert rec["config"]["versions.env"] is None
    assert rec["images"] == {"img:1": None}
    assert run.logs_dir.is_dir() and run.metrics_dir.is_dir()

    run.add_attempt({"task_id": "t", "image": "img:1", "image_id": "sha256:abc"})
    run.add_attempt({"task_id": "t", "image": "img:1", "image_id": "sha256:abc"})
    run.finish("passed")
    rec = json.loads((run.dir / "run.json").read_text())
    assert rec["status"] == "passed" and rec["finished_at"] is not None
    assert rec["attempts"] == 2
    assert rec["pod_image_ids"] == {"img:1": ["sha256:abc"]}
    assert len((run.dir / "attempts.jsonl").read_text().splitlines()) == 2

    with pytest.raises(FileExistsError):  # a run id is never reused
        Run.start(tmp_path, kind="test", workload="dummy", strategy="na",
                  run_id="20261110t083005z-0a1b", collect_host_spec=False)


def test_cpu_governors_distinct_sorted_or_none(tmp_path):
    from scaler.runrecord import cpu_governors
    assert cpu_governors(tmp_path) is None
    for i, gov in enumerate(["powersave", "performance", "powersave"]):
        d = tmp_path / f"cpu{i}" / "cpufreq"
        d.mkdir(parents=True)
        (d / "scaling_governor").write_text(gov + "\n")
    (tmp_path / "cpufreq").mkdir()                      # not a cpuN directory
    assert cpu_governors(tmp_path) == ["performance", "powersave"]


def test_loadavg(tmp_path):
    from scaler.runrecord import read_loadavg
    f = tmp_path / "loadavg"
    f.write_text("0.52 0.40 0.31 1/812 12345\n")
    assert read_loadavg(f) == "0.52 0.40 0.31 1/812 12345"
    assert read_loadavg(tmp_path / "nope") is None


def test_run_record_has_governor_and_loadavg_keys(tmp_path):
    run = Run.start(tmp_path, kind="run", workload="w", strategy="s", collect_host_spec=False)
    assert "cpu_governor" in run.record and "loadavg" in run.record
