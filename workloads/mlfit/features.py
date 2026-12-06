"""Pre-run input features of an mlfit dataset (one CSV file; the model is not run).

Computed by streaming the file: nothing derived from training. `n_cols` counts the columns of
the header (features + the label column); `n_rows` counts the lines after the header.
Stdlib only: loaded by the engine in the host .venv (`features: features.py`).
"""

from __future__ import annotations

from pathlib import Path

FEATURE_NAMES = ("file_size_bytes", "n_rows", "n_cols")


def features(path: Path | str) -> dict:
    path = Path(path)
    n_rows = 0
    with open(path, "rb") as f:
        header = f.readline()
        if not header.strip():
            raise ValueError(f"{path}: empty file or empty header line")
        n_cols = header.rstrip(b"\r\n").count(b",") + 1
        for line in f:
            if line.strip():
                n_rows += 1
    return {"file_size_bytes": path.stat().st_size, "n_rows": n_rows, "n_cols": n_cols}
