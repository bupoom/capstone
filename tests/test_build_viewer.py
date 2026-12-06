"""`make viewer`: metrics computed from a tiny fake run (no cluster, no real runs/)."""

import json

import pandas as pd
import pytest

import build_viewer as bv

MIB = 2**20
NODE = "k3d-capstone-agent-0"


def write_run(root, run_id="20260101t000000z-aaaa", events=False):
    d = root / "runs" / run_id
    d.mkdir(parents=True)
    run = {"kind": "run", "run_id": run_id, "status": "completed",
           "started_at": "2026-01-01T00:00:00.000+00:00", "finished_at": "2026-01-01T00:10:00.500+00:00",
           "strategy": {"name": "predictive", "params": {"margin": "200Mi"}},
           "workload": {"name": "checkm2",
                        "config": {"input_glob": "x/*.fa", "resources": {"memory": "2560Mi"}}},
           "config": {"engine": {"max_attempts": 3}, "params_overridden": []},
           "host_spec": {"host": {"kernel": "k"},
                         "nodes": [{"name": NODE, "allocatable": {"memory": "5828050Ki"}}]}}
    (d / "run.json").write_text(json.dumps(run))
    # round 1: a, b, c launched (3 Pods); round 2: d launched, e deferred because d + e + f do not fit;
    # round 3: e (OOM on attempt 1), round 4: e attempt 2 and f.
    att = [("a", 1, 1, 1800, 1500, "succeeded"), ("b", 1, 1, 1800, 1700, "succeeded"),
           ("c", 1, 1, 1800, 1600, "succeeded"), ("d", 1, 2, 2000, 1900, "succeeded"),
           ("e", 1, 3, 1000, None, "oom"), ("e", 2, 4, 1200, 1100, "succeeded"),
           ("f", 1, 4, 2400, 2300, "succeeded")]
    final = {"e": 2}
    (d / "attempts.jsonl").write_text("".join(
        json.dumps({"task_id": t, "attempt": n, "round": r, "node": NODE, "status": s,
                    "applied_memory_bytes": lim * MIB}) + "\n" for t, n, r, lim, _, s in att))
    dec = [(1, t, 1800, "launched") for t in "abc"] + [
        (2, "d", 2000, "launched"), (2, "e", 2000, "deferred"), (2, "f", 2400, "deferred"),
        (3, "e", 1000, "launched"), (3, "f", 2400, "deferred"),
        (4, "e", 1200, "launched"), (4, "f", 2400, "launched")]
    (d / "decisions.jsonl").write_text("".join(
        json.dumps({"round": r, "task": t, "attempt": 2 if (t == "e" and r == 4) else 1,
                    "memory_bytes": m * MIB, "reason": f"why {t}", "action": a}) + "\n"
        for r, t, m, a in dec))
    rows = [{"task_id": t, "attempt": n, "round": r, "status": s,
             "task_status": "succeeded" if n == final.get(t, 1) else None,
             "applied_memory_bytes": lim * MIB, "decided_memory_bytes": lim * MIB,
             "target_anon_peak_bytes": None if p is None else p * MIB,
             "pre_total_length": 1000 * ord(t), "diag_cpu_seconds": 10.0}
            for t, n, r, lim, p, s in att]
    pd.DataFrame(rows).to_parquet(d / "dataset.parquet")
    if events:
        (d / "events.jsonl").write_text('{"reason": "Evicted"}\n')
    return d


@pytest.fixture
def values(tmp_path):
    p = tmp_path / "values.yaml"
    p.write_text("prometheus-node-exporter:\n  resources:\n    requests:\n      memory: 32Mi\n")
    return p


def test_quantity_bytes():
    assert bv.quantity_bytes("5828050Ki") == 5828050 * 1024
    assert bv.quantity_bytes("200Mi") == 200 * MIB
    with pytest.raises(ValueError):
        bv.quantity_bytes("2G")


def test_run_metrics_follow_report_definitions(tmp_path, values):
    write_run(tmp_path)
    run = bv.load_run(next((tmp_path / "runs").iterdir()), bv.node_exporter_request_bytes(values))
    m = run["metrics"]
    assert (m["tasks"], m["succeeded"], m["attempts"], m["oom_first"]) == (6, 6, 7, 1)
    assert m["wall_s"] == pytest.approx(600.5)
    heads = [300, 100, 200, 100, 100, 100]  # limit - anon peak, succeeded attempts only
    assert m["overprov_mib"] == pytest.approx(sum(heads) / 6)
    ratios = [300 / 1500, 100 / 1700, 200 / 1600, 100 / 1900, 100 / 1100, 100 / 2300]
    assert m["overprov_pct"] == pytest.approx(100 * sum(ratios) / 6)  # mean of per-attempt ratios
    assert (m["min_headroom_mib"], m["low_headroom"]) == (100, 4)
    assert m["mean_limit_mib"] == pytest.approx((1800 * 3 + 2000 + 1000 + 1200 + 2400) / 7)
    assert (m["rounds"], m["rounds_3plus"], m["rounds_3plus_ids"]) == (4, 1, [1])
    assert m["events_file"] is False and m["events_lines"] is None


def test_rounds_flag_three_pods_that_do_not_fit(tmp_path, values):
    write_run(tmp_path)
    run = bv.load_run(next((tmp_path / "runs").iterdir()), bv.node_exporter_request_bytes(values))
    assert run["alloc"]["free_mib"] == pytest.approx(5828050 / 1024 - 32)
    r = {x["round"]: x for x in run["rounds"]}
    assert r[1]["three_do_not_fit"] is False and r[1]["first3_mib"] == 5400
    assert r[2]["three_do_not_fit"] is True and r[2]["next_mib"] == 2000  # 2000+2000+2400 > 5659.5
    assert r[3]["first3_mib"] is None and r[3]["three_do_not_fit"] is False  # fewer than 3 planned
    assert run["attempts"][0]["reason"] == "why a"


def test_events_file_is_reported_not_assumed(tmp_path, values):
    write_run(tmp_path, events=True)
    run = bv.load_run(next((tmp_path / "runs").iterdir()), None)
    assert run["metrics"]["events_lines"] == 1
    assert run["alloc"]["free_mib"] is None  # no node-exporter request: no derived free Allocatable


def test_ml_metrics():
    rows = [{"actual": 100.0, "pred": 90.0}, {"actual": 200.0, "pred": 210.0}]
    m = bv.ml_metrics(rows)
    assert m["mae"] == 10 and m["max_under"] == 10 and m["n_under"] == 1
    assert m["mape"] == pytest.approx(100 * (0.1 + 0.05) / 2)
    assert bv.ml_metrics([{"actual": 1.0, "pred": 2.0}])["max_under"] == 0


def test_render_embeds_json_safely(tmp_path):
    tpl = tmp_path / "t.html"
    tpl.write_text("<script>/*__DATA__*/null</script>")
    out = bv.render({"s": "</script><b>"}, tpl)
    assert out.count("</script>") == 1
    assert json.loads(out[len("<script>"):-len("</script>")].replace("<\\/", "</")) == {"s": "</script><b>"}
