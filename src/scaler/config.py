"""Engine and strategy settings: config/strategies.yaml plus `--param <section>.<key>=value`.

Keys are `<section>.<key>` (engine.max_attempts, na.memory, vpa.initial_memory). A key that is
not in the file is an error, as is a value of the wrong type or an invalid quantity.
"""

from __future__ import annotations

import copy
from pathlib import Path

import yaml

from scaler.units import parse_cpu_millis, parse_memory

CONFIG_FILE = Path("config") / "strategies.yaml"
MEMORY_KEYS = {"engine.warmup_margin", "na.memory", "vpa.oom_bump_min", "vpa.initial_memory",
               "predictive.margin", "predictive.oom_bump_min", "checks.prom_rss_tolerance.abs"}
CPU_KEYS = {"na.cpu"}


class ConfigError(ValueError):
    pass


def load_defaults(root: Path) -> dict:
    path = root / CONFIG_FILE
    try:
        data = yaml.safe_load(path.read_text())
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: not valid YAML: {exc}") from exc
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ConfigError(f"{path}: expected sections (engine, na, ...) of key: value")
    return data


def _check_value(key: str, value: object, default: object) -> object:
    if default is not None:
        ok = isinstance(value, type(default)) or (
            isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool))
        if isinstance(default, bool) != isinstance(value, bool):
            ok = False
        if not ok:
            raise ConfigError(f"{key}: expected {type(default).__name__}, got {value!r}")
    if value is None:
        return None
    if key in MEMORY_KEYS:
        try:
            parse_memory(str(value))
        except ValueError as exc:
            raise ConfigError(f"{key}: {value!r} is not a memory quantity") from exc
    if key in CPU_KEYS:
        try:
            parse_cpu_millis(value)
        except ValueError as exc:
            raise ConfigError(f"{key}: {value!r} is not a CPU quantity") from exc
    if default is None and key not in MEMORY_KEYS | CPU_KEYS and isinstance(value, dict | list):
        raise ConfigError(f"{key}: expected a scalar, got {value!r}")
    return value


def _leaves(tree: dict, prefix: str = "") -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in tree.items():
        if isinstance(v, dict):
            out.update(_leaves(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def resolve(defaults: dict, overrides: list[str] | None = None) -> dict:
    """The defaults with `section.key=value` overrides applied (values parsed as YAML scalars)."""
    resolved = copy.deepcopy(defaults)
    leaves = _leaves(defaults)
    for key, value in leaves.items():
        _check_value(key, value, None)
    for item in overrides or []:
        key, sep, raw = item.partition("=")
        key = key.strip()
        if not sep or "." not in key:
            raise ConfigError(f"--param {item!r}: expected <section>.<key>=<value>")
        if key not in leaves:
            known = ", ".join(sorted(leaves))
            raise ConfigError(f"unknown parameter {key!r} (known: {known})")
        try:
            value = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ConfigError(f"--param {item!r}: cannot parse the value: {exc}") from exc
        if key in MEMORY_KEYS | CPU_KEYS and isinstance(value, int | float) and not isinstance(value, bool):
            value = str(value)  # na.memory=3221225472 or na.cpu=1
        value = _check_value(key, value, leaves[key])
        node = resolved
        *parents, last = key.split(".")
        for part in parents:
            node = node[part]
        node[last] = value
    return resolved


def load(root: Path, overrides: list[str] | None = None) -> dict:
    return resolve(load_defaults(root), overrides)
