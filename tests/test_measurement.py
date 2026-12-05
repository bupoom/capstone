"""Wrapper injection, wrapper output parsing and the OOM/censoring rule (fixture data only)."""

import pytest

from scaler.measurement import (
    WRAPPER_INIT_CONTAINER,
    WRAPPER_PATH,
    WrapperOutput,
    classify_attempt,
    inject_wrapper,
    parse_wrapper_output,
)

FINAL_OK = ('CAPSTONE_MEASURE {"version":1,"exit_code":0,"wall_ns":5000000000,"anon_peak_bytes":209715200,'
            '"samples":10,"interval_s":"0.5","memory_peak_bytes":230000000,"swap_peak_bytes":0,'
            '"memory_max":419430400,"oom":0,"oom_kill":0,"usage_usec":10500000,"user_usec":10000000,'
            '"system_usec":500000,"nr_periods":100,"nr_throttled":0,"throttled_usec":0}')


def base_pod() -> dict:
    res = {"cpu": "1", "memory": "400Mi"}
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "p"},
            "spec": {"containers": [{"name": "work", "image": "img:1", "imagePullPolicy": "Never",
                                     "args": ["--x"], "resources": {"requests": res, "limits": res}}]}}


# ------------------------------------------------------------ injection

def test_inject_wrapper_sets_command_and_init_container():
    original = base_pod()
    pod = inject_wrapper(original, "work", ["python", "/app/run.py", "--x"])
    c = pod["spec"]["containers"][0]
    assert c["command"] == [WRAPPER_PATH, "--", "python", "/app/run.py", "--x"]
    assert "args" not in c
    init = pod["spec"]["initContainers"][0]
    assert init["name"] == WRAPPER_INIT_CONTAINER
    assert init["image"] == "img:1" and init["imagePullPolicy"] == "Never"
    assert "CAPSTONE_MEASURE" in init["env"][0]["value"]          # the script itself
    assert any(m["readOnly"] for m in c["volumeMounts"])
    assert original["spec"]["containers"][0]["args"] == ["--x"]   # input not mutated


def test_inject_wrapper_keeps_guaranteed_qos():
    pod = inject_wrapper(base_pod(), "work", ["run"])
    for c in pod["spec"]["containers"] + pod["spec"]["initContainers"]:
        assert c["resources"]["requests"] == c["resources"]["limits"]
        assert set(c["resources"]["limits"]) == {"cpu", "memory"}


def test_inject_wrapper_rejects_bad_input():
    with pytest.raises(ValueError):
        inject_wrapper(base_pod(), "other", ["run"])
    with pytest.raises(ValueError):
        inject_wrapper(base_pod(), "work", [])


# ------------------------------------------------------------ parsing

def test_parse_finds_line_after_unterminated_output_and_takes_last():
    log = "hello\npartial outputCAPSTONE_MEASURE {\"exit_code\":1}\n" + FINAL_OK + "\n"
    out = parse_wrapper_output(log)
    assert out.final["exit_code"] == 0


def test_parse_progress_and_malformed():
    log = ('CAPSTONE_PEAK {"anon_bytes":100}\nCAPSTONE_PEAK {"anon_bytes":300}\n'
           'CAPSTONE_PEAK {"anon_bytes":200}\nCAPSTONE_MEASURE {not json\n')
    out = parse_wrapper_output(log)
    assert out.final is None
    assert out.progress_anon_max == 300
    assert out.malformed_lines == 1


def test_parse_empty_log():
    assert parse_wrapper_output("") == WrapperOutput(final=None, progress_anon_max=None)


# ------------------------------------------------------------ OOM / censoring rule

def test_success_is_uncensored_with_wrapper_values():
    o = classify_attempt(termination_reason="Completed", exit_code=0, wrapper=parse_wrapper_output(FINAL_OK))
    assert (o.status, o.oom, o.censored, o.wrapper_line) == ("succeeded", False, False, True)
    assert o.anon_peak_bytes == 209715200 and o.anon_peak_source == "wrapper"
    assert o.cpu_usage_seconds == pytest.approx(10.5) and o.cpu_source == "wrapper"
    assert o.memory_peak_bytes == 230000000


def test_oom_kill_with_wrapper_line_is_oom_and_censored():
    # Step 0 / Docker case: the OOM killer took the child, the wrapper survived and printed.
    line = FINAL_OK.replace('"exit_code":0', '"exit_code":1').replace('"oom_kill":0', '"oom_kill":1')
    o = classify_attempt(termination_reason="Error", exit_code=1, wrapper=parse_wrapper_output(line))
    assert (o.status, o.oom, o.censored, o.wrapper_line) == ("oom", True, True, True)
    assert o.oom_signals == ("oom_kill",)
    assert o.anon_peak_source == "wrapper"


def test_k8s_reason_without_line_uses_progress_and_prometheus_fallback():
    # Kubernetes group-kills the container: no final line, only progress lines survive.
    out = parse_wrapper_output('CAPSTONE_PEAK {"anon_bytes":250000000}\n')
    o = classify_attempt(termination_reason="OOMKilled", exit_code=137, wrapper=out,
                         prometheus_cpu_seconds=3.2)
    assert (o.status, o.oom, o.censored, o.wrapper_line) == ("oom", True, True, False)
    assert o.oom_signals == ("k8s_reason",)
    assert o.anon_peak_bytes == 250000000 and o.anon_peak_source == "wrapper_progress"
    assert o.cpu_usage_seconds == 3.2 and o.cpu_source == "prometheus"
    assert o.exit_code == 137


def test_both_signals_are_reported():
    line = FINAL_OK.replace('"oom_kill":0', '"oom_kill":2')
    o = classify_attempt(termination_reason="OOMKilled", exit_code=137, wrapper=parse_wrapper_output(line))
    assert o.oom_signals == ("oom_kill", "k8s_reason")


def test_oom_without_any_measurement_has_unknown_peak():
    o = classify_attempt(termination_reason="OOMKilled", exit_code=137, wrapper=parse_wrapper_output(""))
    assert o.censored and o.anon_peak_bytes is None and o.anon_peak_source is None
    assert o.cpu_usage_seconds is None and o.cpu_source is None


def test_missing_line_alone_is_not_oom():
    o = classify_attempt(termination_reason="Error", exit_code=2, wrapper=parse_wrapper_output("crash\n"))
    assert (o.status, o.oom, o.censored, o.wrapper_line) == ("failed", False, False, False)


def test_nonzero_exit_without_oom_is_failed_not_censored():
    line = FINAL_OK.replace('"exit_code":0', '"exit_code":5')
    o = classify_attempt(termination_reason="Error", exit_code=5, wrapper=parse_wrapper_output(line))
    assert (o.status, o.censored) == ("failed", False)


# ------------------------------------------------------------ classify(): the status table

def raw(**kw):
    base = {"termination_reason": "Completed", "exit_code": 0, "pod_reason": None,
            "applied_memory_bytes": 400 * 2**20,
            "wrapper_final": __import__("json").loads(FINAL_OK.removeprefix("CAPSTONE_MEASURE ")),
            "wrapper_peak_anon_max": None}
    base.update(kw)
    return base


def test_classify_succeeded_has_target_and_no_censor_bound():
    from scaler.measurement import classify
    o = classify(raw())
    assert o.status == "succeeded" and not o.censored
    assert o.target_anon_peak_bytes == 209715200 and o.target_censor_bound_bytes is None


def test_classify_oom_is_censored_at_the_applied_limit_without_target():
    from scaler.measurement import classify
    o = classify(raw(termination_reason="OOMKilled", exit_code=137, wrapper_final=None,
                     wrapper_peak_anon_max=300 * 2**20, applied_memory_bytes=1024 * 2**20))
    assert o.status == "oom" and o.censored
    assert o.target_anon_peak_bytes is None and o.target_censor_bound_bytes == 1024 * 2**20
    assert o.anon_peak_bytes == 300 * 2**20 and o.anon_peak_source == "wrapper_progress"


def test_classify_oom_kill_counter_wins_over_exit_zero():
    from scaler.measurement import classify
    final = dict(raw()["wrapper_final"], oom_kill=1)
    assert classify(raw(wrapper_final=final)).status == "oom"


def test_classify_pod_level_reasons():
    from scaler.measurement import classify
    ev = classify(raw(termination_reason=None, exit_code=None, wrapper_final=None, pod_reason="Evicted"))
    to = classify(raw(termination_reason="Error", exit_code=137, wrapper_final=None,
                      pod_reason="DeadlineExceeded"))
    assert (ev.status, ev.censored, ev.target_censor_bound_bytes) == ("evicted", False, None)
    assert (to.status, to.target_anon_peak_bytes) == ("timeout", None)


def test_classify_oom_precedes_evicted_and_timeout_and_other_failures_are_failed():
    from scaler.measurement import classify
    assert classify(raw(termination_reason="OOMKilled", pod_reason="DeadlineExceeded")).status == "oom"
    # OOM before Evicted, by either OOM signal; the evicted row stays uncensored
    ev = classify(raw(termination_reason="OOMKilled", exit_code=137, wrapper_final=None,
                      pod_reason="Evicted"))
    assert (ev.status, ev.censored, ev.target_censor_bound_bytes) == ("oom", True, 400 * 2**20)
    final = dict(raw()["wrapper_final"], oom_kill=1)
    assert classify(raw(wrapper_final=final, pod_reason="Evicted")).status == "oom"
    assert classify(raw(termination_reason=None, exit_code=None, wrapper_final=None,
                        pod_reason="Evicted")).status == "evicted"
    assert classify(raw(termination_reason="Error", exit_code=1, wrapper_final=None)).status == "failed"
    assert classify(raw(pod_reason="BarrierTimeout", termination_reason=None, exit_code=None,
                        wrapper_final=None)).status == "timeout"


def test_classify_succeeded_without_wrapper_line_has_no_target():
    from scaler.measurement import classify
    o = classify(raw(wrapper_final=None, wrapper_peak_anon_max=5))
    assert o.status == "succeeded" and o.target_anon_peak_bytes is None
