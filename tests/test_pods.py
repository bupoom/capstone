from pathlib import Path

from scaler import pods
from scaler.measurement import WRAPPER_PATH
from scaler.spec import expand, load_workflow

ROOT = Path(__file__).resolve().parent.parent


def checkm2_instance(tmp_path):
    (tmp_path / "checkm2" / "bins").mkdir(parents=True)
    (tmp_path / "checkm2" / "bins" / "a.fa").write_text(">c\nACGT\n")
    wf = load_workflow(ROOT / "workloads" / "checkm2")
    return wf, expand(wf, tmp_path)[0]


def build(tmp_path, attempt=1, mem=2560 * 2**20):
    wf, inst = checkm2_instance(tmp_path)
    return pods.build_pod(wf, inst, run_id="20261113t120000z-abcd", strategy="na", attempt=attempt,
                          cpu_millis=1000, memory_bytes=mem, namespace="experiments",
                          node_label=("workload", "experiment"), data_node_dir="/capstone-data",
                          timeout_seconds=1800)


def test_name_is_dns_safe_and_unique_per_task_and_attempt(tmp_path):
    a = pods.pod_name("20261113t120000z-abcd", "assess-weird_name.1", 1)
    assert a == pods.pod_name("20261113t120000z-abcd", "assess-weird_name.1", 1)
    assert a != pods.pod_name("20261113t120000z-abcd", "assess-weird_name.1", 2)
    assert a != pods.pod_name("20261113t120000z-abcd", "assess-other", 1)
    assert a.islower() and "_" not in a and "." not in a and len(a) <= 63
    assert build(tmp_path)["metadata"]["labels"]["capstone/task-id"] == "assess-a"


def test_pod_is_guaranteed_on_the_agent_with_the_decided_size(tmp_path):
    pod = build(tmp_path)
    spec = pod["spec"]
    c = next(c for c in spec["containers"] if c["name"] == pods.CONTAINER)
    assert c["resources"]["requests"] == c["resources"]["limits"] == {"cpu": "1", "memory": "2560Mi"}
    assert spec["restartPolicy"] == "Never" and spec["activeDeadlineSeconds"] == 1800
    assert spec["nodeSelector"] == {"workload": "experiment"}
    assert spec["tolerations"][0]["key"] == "workload"
    assert c["imagePullPolicy"] == "Never"
    for ctr in [*spec["containers"], *spec["initContainers"]]:       # wrapper init container too
        assert ctr["resources"]["requests"] == ctr["resources"]["limits"]


def test_volumes_data_read_only_hostpath_scratch_emptydir(tmp_path):
    pod = build(tmp_path)
    vols = {v["name"]: v for v in pod["spec"]["volumes"]}
    assert vols["database"]["hostPath"]["path"] == "/capstone-data/checkm2/checkm2_database"
    assert "emptyDir" in vols["output"]
    mounts = {m["name"]: m for m in pod["spec"]["containers"][0]["volumeMounts"]}
    assert mounts["database"]["readOnly"] is True and "readOnly" not in mounts["output"]


def test_command_runs_under_the_wrapper_and_attempt_is_labelled(tmp_path):
    pod = build(tmp_path, attempt=2)
    cmd = pod["spec"]["containers"][0]["command"]
    assert cmd[:2] == [WRAPPER_PATH, "--"] and cmd[-1] == "--lowmem"
    assert pod["metadata"]["labels"]["capstone/attempt"] == "2"
    assert pod["metadata"]["name"].endswith("-a2")


def test_odd_sizes_are_written_in_bytes(tmp_path):
    assert build(tmp_path, mem=1229 * 2**20 + 1)["spec"]["containers"][0]["resources"]["limits"][
        "memory"] == str(1229 * 2**20 + 1)


def test_warmup_pod_reads_the_listed_volumes_as_a_guaranteed_pod(tmp_path):
    wf = load_workflow(ROOT / "workloads" / "checkm2")
    pod = pods.build_warmup_pod(wf, run_id="20261113t120000z-abcd", strategy="na",
                                memory_bytes=3 * 2**30, namespace="experiments",
                                node_label=("workload", "experiment"), data_node_dir="/capstone-data",
                                timeout_seconds=1800)
    c = pod["spec"]["containers"][0]
    assert pod["metadata"]["name"] == "20261113t120000z-abcd-warmup"
    assert c["name"] == pods.WARMUP_CONTAINER
    assert c["resources"]["requests"] == c["resources"]["limits"] == {"cpu": "1", "memory": "3072Mi"}
    assert c["command"] == ["/bin/sh", "-c", "find /database -type f -exec cat {} + > /dev/null"]
    assert pod["spec"]["volumes"] == [{"name": "database", "hostPath": {
        "path": "/capstone-data/checkm2/checkm2_database", "type": "Directory"}}]
    assert c["volumeMounts"] == [{"name": "database", "mountPath": "/database", "readOnly": True}]
    assert "initContainers" not in pod["spec"] and pod["spec"]["nodeSelector"] == {"workload": "experiment"}
    assert pod["metadata"]["labels"]["capstone/run-id"] == "20261113t120000z-abcd"


def test_warmup_pod_needs_a_warmup_workflow():
    import pytest
    with pytest.raises(ValueError, match="no warmup"):
        pods.build_warmup_pod(load_workflow(ROOT / "workloads" / "dummy"), run_id="r", strategy="na",
                              memory_bytes=1, namespace="n", node_label=("a", "b"), data_node_dir="/d",
                              timeout_seconds=1)
