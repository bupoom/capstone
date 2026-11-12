"""Post-hoc outputs of a CheckM2 task, parsed from its container log (never model inputs).

`process_one_bin.sh` prints quality_report.tsv with every line prefixed `CHECKM2_REPORT<TAB>`:
a header line and one data row. `parse(log)` returns {column: value} (column names lower-cased,
numbers converted, the `name` column dropped), or {} if the log has no report.
"""

from __future__ import annotations

PREFIX = "CHECKM2_REPORT\t"


def _convert(value: str) -> int | float | str | None:
    if value in ("", "None"):
        return None
    for kind in (int, float):
        try:
            return kind(value)
        except ValueError:
            pass
    return value


def parse(log: str) -> dict:
    rows = [line.split(PREFIX, 1)[1].rstrip("\r").split("\t")
            for line in log.splitlines() if PREFIX in line]
    if len(rows) < 2:
        return {}
    header, values = rows[0], rows[1]
    if len(values) != len(header):
        return {}
    return {h.lower(): _convert(v) for h, v in zip(header, values, strict=True) if h.lower() != "name"}
