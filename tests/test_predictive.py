"""Predictive strategy: model loading, sizing, fallbacks, OOM bump, decision log."""

import json

import pytest

from scaler import config as cfg
from scaler.strategy import Predictive, RoundContext, TaskView, build_strategy
from test_engine import MIB, ROOT, FakeCluster, lines, make_engine, ok, oom
from test_vpa import result

MODEL = {"model": "linear", "feature": "pre_total_length", "unit": "MiB", "intercept_mib": 1000.0,
         "slope_mib_per_bp": 0.001, "margin_mib": 64.2, "valid_total_length": [100_000, 2_000_000]}


def make(tmp_path, model=MODEL, **over):
    """margin=None (the model's margin_mib) unless overridden; the config default is tested below."""
    (tmp_path / "m.json").write_text(json.dumps(model))
    params = {**cfg.load(ROOT, [])["predictive"], "model": "m.json", "margin": None, **over}
    return Predictive(params, tmp_path)


def view(length, attempts=(), name="t0"):
    return TaskView(id=name, task="t", input_path=None, input_sha256=None, input_group=None,
                    features={} if length is None else {"total_length": length},
                    resolved_cpu_millis=1000, resolved_memory_bytes=2560 * MIB, attempts=tuple(attempts))


def plan(strategy, *views):
    return strategy.plan_round(RoundContext(
        round=1, ready=views, free_cpu_millis=7900, free_memory_bytes=5659 * MIB,
        allocatable_cpu_millis=8000, allocatable_memory_bytes=5691 * MIB, history=(), params={}))


def test_memory_is_prediction_plus_margin_rounded_up_to_mib(tmp_path):
    d = plan(make(tmp_path), view(500_000)).decisions[0]       # 1500 + 64.2 MiB
    assert d.memory_bytes == 1565 * MIB and d.cpu_millis == 1000
    assert d.predicted_bytes == 1500 * MIB
    assert "predicted 1500.0 MiB" in d.reason and "margin 64.2 MiB" in d.reason


def test_memory_never_exceeds_the_resolved_memory(tmp_path):
    d = plan(make(tmp_path), view(1_900_000)).decisions[0]     # 2964.2 MiB wanted
    assert d.memory_bytes == 2560 * MIB and "capped at the resolved 2560 MiB" in d.reason


def test_margin_can_be_overridden(tmp_path):
    assert plan(make(tmp_path, margin="200Mi"), view(500_000)).decisions[0].memory_bytes == 1700 * MIB


@pytest.mark.parametrize("length", [99_999, 2_000_001])
def test_outside_the_valid_range_gets_the_na_value_and_says_why(tmp_path, length):
    d = plan(make(tmp_path), view(length)).decisions[0]
    assert d.memory_bytes == 2560 * MIB and d.predicted_bytes is not None
    assert "NA value" in d.reason and "outside the valid range [100000, 2000000]" in d.reason


def test_the_range_bounds_are_valid(tmp_path):
    p = plan(make(tmp_path), view(100_000), view(2_000_000, name="t1"))
    assert all("NA value" not in d.reason for d in p.decisions)


@pytest.mark.parametrize("length", [None, "long", float("nan")])
def test_missing_or_bad_feature_gets_the_na_value(tmp_path, length):
    d = plan(make(tmp_path), view(length)).decisions[0]
    assert d.memory_bytes == 2560 * MIB and d.predicted_bytes is None
    assert "missing or not a number" in d.reason


@pytest.mark.parametrize("prev, want", [(1024, 1229), (200, 300), (2560, 3072)])
def test_oom_bump_is_the_vpa_bump_and_may_exceed_the_resolved_memory(tmp_path, prev, want):
    failed = result("t0", None, status="oom", applied=prev * MIB)
    d = plan(make(tmp_path), view(500_000, [failed])).decisions[0]
    assert d.memory_bytes == want * MIB and d.predicted_bytes == 1500 * MIB
    assert "OOM bump of attempt 1" in d.reason and "predicted 1500.0 MiB" in d.reason


def test_requests_a_slot_for_every_ready_task(tmp_path):
    views = [view(500_000, name=f"t{i}") for i in range(20)]
    assert plan(make(tmp_path), *views).parallelism == 20


@pytest.mark.parametrize("bad", [
    {"model": "mlp"}, {"unit": "bytes"}, {"feature": "diag_total_length"}, {"intercept_mib": None},
    {"valid_total_length": [2, 1]}, {"valid_total_length": None},
])
def test_an_invalid_model_is_an_error(tmp_path, bad):
    with pytest.raises(ValueError, match="invalid model"):
        make(tmp_path, {**MODEL, **bad})


def test_a_missing_model_file_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="cannot load model"):
        Predictive({**cfg.load(ROOT, [])["predictive"], "model": "nope.json"}, tmp_path)


def test_the_repository_model_loads_from_the_configured_path_with_the_200mi_default():
    s = build_strategy("predictive", cfg.load(ROOT, []), ROOT)
    # config default 200Mi (chosen after 64.2 MiB OOM-killed 2/2); the model file keeps 64.2
    assert s.model.feature == "total_length" and s.model.margin_mib == 64.2
    assert s.margin == 200 * MIB
    d = plan(s, view(1_000_000)).decisions[0]                  # 1399.93 + 338.52 + 200
    assert d.memory_bytes == 1939 * MIB and "margin 200.0 MiB" in d.reason


def test_64_2mi_reproduces_the_model_files_margin():
    # what runs before 2026-12-06 used (config null = margin_mib); same bytes as the model margin
    s = build_strategy("predictive", cfg.load(ROOT, ["predictive.margin=64.2Mi"]), ROOT)
    assert s.margin == int(s.model.margin_mib * MIB) == int(64.2 * MIB)
    assert plan(s, view(1_000_000)).decisions[0].memory_bytes == 1803 * MIB   # + 64.2


def test_engine_admits_what_fits_and_logs_every_prediction(tmp_path):
    cluster = FakeCluster(lambda t, a: oom() if t.endswith("b0") and a == 1 else ok())
    (tmp_path / "s").mkdir()
    strategy = make(tmp_path / "s", {**MODEL, "valid_total_length": [0, 2_000_000]})
    eng, run = make_engine(tmp_path, cluster, strategy=strategy)
    for s in eng.states.values():
        s.view = type(s.view)(**{**s.view.__dict__, "features": {"total_length": 100_000}})
    assert eng.run_all()["task_status"] == {"succeeded": 4}
    decisions = lines(run, "decisions.jsonl")
    assert all(d["predicted_memory_bytes"] == 1100 * MIB and "predicted" in d["reason"]
               for d in decisions)
    first = [d["action"] for d in decisions if d["round"] == 1]
    assert first == ["launched"] * 4                           # 4 x 1165 MiB fit in 5659 MiB
    retry = [d for d in decisions if d["task"] == "assess-b0" and d["attempt"] == 2]
    assert retry[-1]["memory_bytes"] == 1398 * MIB             # 1165 x 1.2
