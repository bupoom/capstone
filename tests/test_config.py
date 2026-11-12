import pytest

from scaler import config as cfg

DEFAULTS = {
    "engine": {"max_attempts": 3, "warmup_margin": "256Mi", "barrier_grace_seconds": 120},
    "na": {"parallelism": 2, "cpu": None, "memory": None},
    "vpa": {"percentile": 0.9, "initial_memory": None},
    "checks": {"prom_rss_tolerance": {"abs": "128Mi", "rel": 0.05}},
}


def test_repo_defaults_load_and_resolve():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    resolved = cfg.load(root)
    assert resolved["engine"]["max_attempts"] == 3
    assert resolved["na"]["memory"] is None and resolved["vpa"]["initial_memory"] is None


def test_overrides_use_section_dot_key():
    r = cfg.resolve(DEFAULTS, ["engine.max_attempts=1", "na.memory=3Gi", "vpa.initial_memory=1Gi",
                               "vpa.percentile=1", "checks.prom_rss_tolerance.rel=0.1"])
    assert r["engine"]["max_attempts"] == 1
    assert r["na"]["memory"] == "3Gi" and r["vpa"]["initial_memory"] == "1Gi"
    assert r["vpa"]["percentile"] == 1
    assert r["checks"]["prom_rss_tolerance"]["rel"] == 0.1
    assert DEFAULTS["engine"]["max_attempts"] == 3                    # input not mutated


@pytest.mark.parametrize("item", ["max_attempts=1", "engine.nope=1", "na=1", "engine=1",
                                  "engine.max_attempts"])
def test_unknown_or_malformed_keys_are_errors(item):
    with pytest.raises(cfg.ConfigError):
        cfg.resolve(DEFAULTS, [item])


@pytest.mark.parametrize("item", ["engine.max_attempts=lots", "na.memory=lots", "na.cpu=fast",
                                  "engine.warmup_margin=x", "engine.max_attempts=true"])
def test_wrong_types_and_bad_quantities_are_errors(item):
    with pytest.raises(cfg.ConfigError):
        cfg.resolve(DEFAULTS, [item])


def test_numeric_quantities_become_strings_and_null_resets():
    r = cfg.resolve(DEFAULTS, ["na.memory=3221225472", "na.cpu=1"])
    assert r["na"]["memory"] == "3221225472" and r["na"]["cpu"] == "1"
    assert cfg.resolve(DEFAULTS, ["na.memory=null"])["na"]["memory"] is None
