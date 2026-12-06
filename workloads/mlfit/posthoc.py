"""Post-hoc outputs of an mlfit task, parsed from its container log (never model inputs).

train.py prints one line `MLFIT_REPORT<TAB>key=value<TAB>key=value...`.
`parse(log)` returns {key: value} (numbers converted), or {} if the log has no report.
"""

from __future__ import annotations

PREFIX = "MLFIT_REPORT\t"


def _convert(value: str) -> int | float | str:
    for kind in (int, float):
        try:
            return kind(value)
        except ValueError:
            pass
    return value


def parse(log: str) -> dict:
    lines = [line.split(PREFIX, 1)[1].rstrip("\r") for line in log.splitlines() if PREFIX in line]
    if not lines:
        return {}
    out = {}
    for pair in lines[-1].split("\t"):
        key, sep, value = pair.partition("=")
        if not sep or not key:
            return {}
        out[key] = _convert(value)
    return out
