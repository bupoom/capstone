#!/usr/bin/env python3
"""Generate synthetic CSV datasets for the mlfit workload, deterministically.

    make_dataset.py --out DIR [--seed 42] [--count 24] [--min-rows A] [--max-rows B]
                    [--min-cols C] [--max-cols D]

Needs numpy (use the repo's .venv: `.venv/bin/python workloads/mlfit/tools/make_dataset.py ...`).
Each file `ds_NNN.csv` has its own numpy Generator seeded from sha256("<seed>:<key>"), so the
same seed (and numpy version) gives byte-identical files. Row counts are spread evenly over
[min-rows, max-rows]; column counts are drawn per file from [min-cols, max-cols], so rows and
columns are not perfectly correlated. Data: Gaussian features, binary label from a noisy linear
rule. Not realistic; valid only for studying resource use. Writes `manifest.csv`
(file, rows, cols, seed, sha256) next to the files. `cols` = number of feature columns.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

import numpy as np

# Defaults chosen by calibration (see DATA.md).
DEFAULT_MIN_ROWS = 60_000
DEFAULT_MAX_ROWS = 1_100_000
DEFAULT_MIN_COLS = 10
DEFAULT_MAX_COLS = 60


def make_rng(seed: int, key: str) -> np.random.Generator:
    digest = hashlib.sha256(f"{seed}:{key}".encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "big"))


def targets(count: int, lo: int, hi: int) -> list[int]:
    if count == 1:
        return [lo]
    return [round(lo + (hi - lo) * i / (count - 1)) for i in range(count)]


def write_dataset(path: Path, rows: int, cols: int, rng: np.random.Generator) -> None:
    w = rng.normal(size=cols)
    with open(path, "w", newline="") as f:
        f.write(",".join([f"f{j}" for j in range(cols)] + ["label"]) + "\n")
        chunk = 50_000
        for start in range(0, rows, chunk):
            n = min(chunk, rows - start)
            x = rng.normal(size=(n, cols))
            y = (x @ w + rng.normal(scale=2.0 * np.sqrt(cols) / 3, size=n) > 0).astype(int)
            out = np.column_stack([np.round(x, 5), y])
            np.savetxt(f, out, delimiter=",", fmt=["%.5f"] * cols + ["%d"])


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def generate(out: Path, seed: int, count: int, min_rows: int, max_rows: int,
             min_cols: int, max_cols: int) -> list[dict]:
    if count < 1 or not 1 <= min_rows <= max_rows or not 1 <= min_cols <= max_cols:
        raise ValueError("need count >= 1, 1 <= min-rows <= max-rows, 1 <= min-cols <= max-cols")
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i, rows in enumerate(targets(count, min_rows, max_rows)):
        key = f"ds-{i:03d}"
        rng = make_rng(seed, key)
        cols = int(rng.integers(min_cols, max_cols + 1))
        path = out / f"ds_{i:03d}.csv"
        write_dataset(path, rows, cols, rng)
        manifest.append({"file": path.name, "rows": rows, "cols": cols, "seed": seed,
                         "sha256": sha256(path)})
    with open(out / "manifest.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["file", "rows", "cols", "seed", "sha256"],
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--min-rows", type=int, default=DEFAULT_MIN_ROWS)
    p.add_argument("--max-rows", type=int, default=DEFAULT_MAX_ROWS)
    p.add_argument("--min-cols", type=int, default=DEFAULT_MIN_COLS)
    p.add_argument("--max-cols", type=int, default=DEFAULT_MAX_COLS)
    a = p.parse_args(argv)
    manifest = generate(a.out, a.seed, a.count, a.min_rows, a.max_rows, a.min_cols, a.max_cols)
    print(f"wrote {len(manifest)} files + manifest.csv to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
