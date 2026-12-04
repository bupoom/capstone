import datetime as dt
import math

import pytest

from scaler import config as cfg
from scaler.measurement import AttemptOutcome
from scaler.strategy import (
    DecayingHistogram,
    Decision,
    RoundContext,
    TaskResult,
    TaskView,
    VpaAnalog,
    build_strategy,
)
from test_engine import MIB, ROOT, FakeCluster, make_engine, ok

T0 = dt.datetime(2026, 11, 13, 12, 0, tzinfo=dt.UTC)


def params(**over):
    p = dict(cfg.load(ROOT, [])["vpa"])
    p.update(over)
    return p


def outcome(status="succeeded", anon=None):
    return AttemptOutcome(
        status=status, oom=status == "oom", oom_signals=(), censored=status == "oom",
        wrapper_line=True, exit_code=0, termination_reason=None, anon_peak_bytes=anon,
        anon_peak_source="wrapper", memory_peak_bytes=None, oom_kill=0, cpu_usage_seconds=None,
        cpu_source=None, nr_periods=None, nr_throttled=None, throttled_seconds=None,
        swap_peak_bytes=None, target_anon_peak_bytes=anon if status == "succeeded" else None)


def result(task, anon, status="succeeded", attempt=1, applied=2560 * MIB, minutes=0):
    return TaskResult(
        run_id="r", task_id=task, attempt=attempt, round=1, status=status, decided_cpu_millis=1000,
        decided_memory_bytes=applied, applied_cpu_millis=1000, applied_memory_bytes=applied,
        pod_name="p", pod_uid="u", outcome=outcome(status, anon), enqueued_at=None,
        submitted_at=None, scheduled_at=None, started_at=None,
        finished_at=T0 + dt.timedelta(minutes=minutes))


def view(i, attempts=()):
    return TaskView(id=f"t{i}", task="t", input_path=None, input_sha256=None, input_group=None,
                    features={}, resolved_cpu_millis=1000, resolved_memory_bytes=2560 * MIB,
                    attempts=tuple(attempts))


def ctx(history=(), ready=4, attempts=None, **p):
    attempts = attempts or {}
    return RoundContext(
        round=2, ready=tuple(view(i, attempts.get(i, ())) for i in range(ready)),
        free_cpu_millis=7900, free_memory_bytes=5659 * MIB, allocatable_cpu_millis=8000,
        allocatable_memory_bytes=5691 * MIB, history=tuple(history), params=params(**p))


def vpa(**over):
    return VpaAnalog(params(**over))


# ------------------------------------------------------------------ histogram


def test_histogram_buckets_follow_the_vpa_formula():
    h = DecayingHistogram(3600)
    assert h.start(0) == 0 and h.start(1) == pytest.approx(1e7)
    assert h.start(2) == pytest.approx(1e7 * 2.05)
    for v in (1, 9.99e6, 1e7, 5e8, 2074 * MIB, 6e9):
        i = h.bucket_of(v)
        assert h.start(i) <= v < h.start(i + 1)


def test_percentile_is_the_bucket_end_and_within_five_percent():
    h = DecayingHistogram(10**9)
    v = 2074 * MIB
    h.add(v, 0)
    p = h.percentile(0.9)
    assert v < p <= v * 1.05 + 1e-6


def test_percentile_picks_the_weighted_rank():
    h = DecayingHistogram(10**9)
    for v in (1e8,) * 9 + (1e9,):
        h.add(v, 0)
    assert h.percentile(0.9) < 1.2e8            # 9 of 10 samples are at or below 1e8
    assert h.percentile(0.95) > 1e9


def test_old_samples_weigh_less():
    h = DecayingHistogram(3600)
    h.add(1e9, age_seconds=10 * 3600)           # 2**-10 of a fresh one
    for _ in range(2):
        h.add(1e8, 0)
    assert h.percentile(0.9) < 1.2e8


# ------------------------------------------------------------------ recommendation


def test_cold_start_uses_resolved_resources_until_min_samples():
    hist = [result(f"t{i}", 2000 * MIB) for i in range(4)]
    plan = vpa().plan_round(ctx(hist))
    assert {d.memory_bytes for d in plan.decisions} == {2560 * MIB}
    assert "cold start (4/5" in plan.decisions[0].reason


def test_initial_memory_overrides_the_resolved_resources():
    plan = vpa(initial_memory="1Gi").plan_round(ctx())
    assert {d.memory_bytes for d in plan.decisions} == {1024 * MIB}


def test_after_min_samples_memory_is_p90_times_margin_rounded_up_to_mib():
    peaks = [2074 * MIB] * 5
    plan = vpa().plan_round(ctx([result(f"t{i}", p) for i, p in enumerate(peaks)]))
    mem = plan.decisions[0].memory_bytes
    assert mem % MIB == 0 and mem < 2560 * MIB
    # bucket end is at most 5 % above the sample, then x 1.15
    assert 2074 * 1.15 <= mem / MIB <= 2074 * 1.05 * 1.15 + 1
    assert {d.memory_bytes for d in plan.decisions} == {mem}


def test_censored_and_failed_attempts_are_not_samples():
    hist = [result(f"t{i}", 2000 * MIB) for i in range(4)]
    hist += [result("t9", None, status="oom", applied=1024 * MIB), result("t8", 9999 * MIB, status="failed")]
    assert vpa().recommendation(tuple(hist)) is None
    hist.append(result("t7", 2000 * MIB))
    assert vpa().recommendation(tuple(hist))[1] == 5


def test_recommendation_ignores_what_it_has_not_seen_and_has_no_state():
    hist = [result(f"t{i}", 2000 * MIB, minutes=i) for i in range(5)]
    a, b = vpa(), vpa()
    assert a.plan_round(ctx(hist)) == b.plan_round(ctx(hist))
    a.observe([hist[0]])                                      # no-op
    assert a.plan_round(ctx(hist)) == b.plan_round(ctx(hist))


def test_half_life_is_taken_from_finished_at():
    old = [result(f"o{i}", 3000 * MIB, minutes=0) for i in range(5)]
    new = [result(f"n{i}", 1000 * MIB, minutes=96 * 60) for i in range(5)]   # four half-lives later
    mem, _ = vpa().recommendation(tuple(old + new))
    assert mem < 1.2 * 1000 * MIB * 1.06                      # old samples weigh 5/16 vs 5 new


# ------------------------------------------------------------------ OOM bump


@pytest.mark.parametrize("prev_mib, want_mib", [(1024, 1229), (200, 300), (500, 600), (2560, 3072)])
def test_oom_bump_is_max_of_factor_and_plus_100mi(prev_mib, want_mib):
    assert vpa().bump(prev_mib * MIB) == want_mib * MIB


def test_oom_bump_applies_to_that_task_only_and_beats_the_recommendation():
    hist = [result(f"t{i}", 2000 * MIB) for i in range(5)]
    failed = result("t0", None, status="oom", attempt=1, applied=1024 * MIB)
    plan = vpa().plan_round(ctx(hist + [failed], ready=2, attempts={0: [failed]}))
    by = {d.task_id: d for d in plan.decisions}
    assert by["t0"].memory_bytes == 1229 * MIB and "OOM bump" in by["t0"].reason
    assert by["t1"].memory_bytes != 1229 * MIB and "P90" in by["t1"].reason


def test_oom_bump_in_cold_start_uses_the_applied_limit():
    failed = result("t0", None, status="oom", applied=1024 * MIB)
    plan = vpa(initial_memory="1Gi").plan_round(ctx([failed], ready=1, attempts={0: [failed]}))
    assert plan.decisions[0].memory_bytes == 1229 * MIB


# ------------------------------------------------------------------ plan shape


def test_plan_has_one_decision_per_ready_task_in_order_and_requests_parallelism():
    plan = vpa().plan_round(ctx(ready=4))
    assert [d.task_id for d in plan.decisions] == ["t0", "t1", "t2", "t3"]
    assert all(isinstance(d, Decision) and d.cpu_millis == 1000 for d in plan.decisions)
    assert plan.parallelism == 4
    assert vpa(max_parallelism=3).plan_round(ctx(ready=4)).parallelism == 3
    assert vpa().plan_round(ctx(ready=1)).parallelism == 1
    assert vpa().plan_round(ctx(ready=20)).parallelism == 8


def test_registry_and_invalid_params():
    assert isinstance(build_strategy("vpa", cfg.load(ROOT, []), ROOT), VpaAnalog)
    with pytest.raises(ValueError):
        vpa(percentile=0)
    with pytest.raises(ValueError):
        vpa(max_parallelism=0)
    assert math.isclose(vpa().margin, 0.15)


# ------------------------------------------------------------------ acceptance (engine, fake cluster)


def test_acceptance_after_min_samples_memory_is_below_na_and_parallelism_is_what_fits(tmp_path):
    peak = 2074 * MIB
    cluster = FakeCluster(lambda t, a: ok(anon=peak))
    config = cfg.load(ROOT, ["vpa.max_parallelism=8"])
    eng, run = make_engine(tmp_path, cluster, bins=8, strategy=VpaAnalog(config["vpa"]))
    eng.config = config
    summary = eng.run_all()
    assert summary["task_status"] == {"succeeded": 8}
    import json
    decisions = [json.loads(line) for line in (run.dir / "decisions.jsonl").read_text().splitlines()]
    launched = [d for d in decisions if d["action"] == "launched"]
    by_round = {}
    for d in launched:
        by_round.setdefault(d["round"], []).append(d["memory_bytes"])
    # cold start: 2560 MiB each, 2 fit in 5659 MiB free
    assert by_round[1] == [2560 * MIB] * 2
    # after the 5th succeeded sample: smaller than NA, and floor(5659 / size) Pods
    later = [r for r in sorted(by_round) if r > 1 and by_round[r][0] != 2560 * MIB]
    assert later, by_round
    for r in later:
        mem = by_round[r][0]
        assert mem < 2560 * MIB
        n = len(by_round[r])
        fits = (5659 * MIB) // mem
        remaining = 8 - sum(len(by_round[x]) for x in by_round if x < r)
        assert n == min(fits, remaining)
