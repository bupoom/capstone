#!/usr/bin/env python3
"""Generate synthetic CheckM2 input bins from the real bins, deterministically.

These bins are NOT biologically realistic: completeness/contamination of a subsampled or
merged bin mean nothing. They exist only to study resource use over a wider range of input
sizes than the 4 real bins give (0.43-1.84 Mbp, two clusters). See DATA.md.

    make_synthetic.py set       --bins DIR --out DIR [--seed S] [--count N] [--min-bp A] [--max-bp B]
    make_synthetic.py subsample --bin FILE --fraction F --out DIR [--seed S]
    make_synthetic.py merge     --bin FILE --bin FILE [...] --target-bp N --out DIR [--seed S]

- subsample: keep a random fraction of a bin's contigs (original order kept).
- merge: pool the contigs of 2-4 bins, shuffle, take until the target length is reached.
  The pool is deduplicated by sequence. If it is shorter than the target, further shuffled
  passes are added and their headers get a `__copyK` suffix (so the sequence content repeats).
- set: `count` bins with target total lengths spread evenly over [min-bp, max-bp]; targets up
  to the largest real bin are subsamples of one bin, larger ones are merges of 2-4 bins. A
  merge picks a random combination of 2-4 bins whose pooled length covers the target, so
  contigs repeat only when the target exceeds the unique-sequence pool of all real bins (then
  all are used). Identical sequences present in several real bins are pooled once [r3.2].

Deterministic: every output bin uses its own random.Random seeded with "<seed>:<key>", so the
same seed gives byte-identical files (checked by sha256 in the tests). Each command writes or
updates `manifest.csv` in the output directory. Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import random
import sys
from dataclasses import dataclass
from pathlib import Path

LINE_WIDTH = 80
# Default `set` range [r3.2]: the gate run showed anon peak flat (~2.2 GiB) above ~5 Mbp, so the
# default spans the rising part of the curve. DEFAULT_MAX_BP is the largest round value at or below
# the unique-sequence pool of the 4 real bins (3,400,184 bp), so no generated bin repeats a contig;
# the pilot's 4.5 Mbp bin repeated contigs (see docs/methodology/synthetic-range-pilot.md).
# The r3.1 range (0.2-6.0 Mbp) is recoverable with
# `--min-bp 200000 --max-bp 6000000` (see DATA.md) or from git (commit f189e21).
DEFAULT_COUNT = 60
DEFAULT_MIN_BP = 500_000
DEFAULT_MAX_BP = 3_400_000
MANIFEST = "manifest.csv"
FIELDS = ["file", "method", "source_bins", "fraction", "target_bp", "total_bp", "n_contigs",
          "copies", "seed", "key", "sha256"]


@dataclass(frozen=True)
class Contig:
    source: str
    name: str
    seq: str


def read_fasta(path: Path) -> list[Contig]:
    contigs: list[Contig] = []
    name, parts = None, []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(">"):
            if name is not None:
                contigs.append(Contig(path.stem, name, "".join(parts)))
            name, parts = line[1:].split()[0], []
        else:
            if name is None:
                raise ValueError(f"{path}: sequence before the first header")
            parts.append(line)
    if name is not None:
        contigs.append(Contig(path.stem, name, "".join(parts)))
    if not contigs:
        raise ValueError(f"{path}: no contigs")
    return contigs


def fasta_text(records: list[tuple[str, str]]) -> str:
    out = []
    for header, seq in records:
        out.append(f">{header}\n")
        out.extend(seq[i:i + LINE_WIDTH] + "\n" for i in range(0, len(seq), LINE_WIDTH))
    return "".join(out)


def subsample(contigs: list[Contig], rng: random.Random, *, fraction: float | None = None,
              target_bp: int | None = None) -> list[tuple[str, str]]:
    """Keep a random subset of contigs, in their original order: either `fraction` of the
    contigs, or contigs in random order until `target_bp` is reached."""
    order = list(range(len(contigs)))
    rng.shuffle(order)
    if fraction is not None:
        if not 0 < fraction <= 1:
            raise ValueError("fraction must be in (0, 1]")
        keep = order[:max(1, round(fraction * len(contigs)))]
    else:
        keep, total = [], 0
        for i in order:
            if total >= target_bp:
                break
            keep.append(i)
            total += len(contigs[i].seq)
    return [(f"{contigs[i].source}__{contigs[i].name}", contigs[i].seq) for i in sorted(keep)]


def pool_unique(pools: list[list[Contig]]) -> list[Contig]:
    """Pool the contigs of several bins, dropping contigs whose sequence was already seen.
    The real bins overlap (both semibin2 bins are fully contained in metabat2_rice_medium_bin1,
    892,046 bp), so without this a merge would contain identical contigs under different headers."""
    seen: set[str] = set()
    pool = []
    for p in pools:
        for c in p:
            h = hashlib.sha256(c.seq.encode()).hexdigest()
            if h not in seen:
                seen.add(h)
                pool.append(c)
    return pool


def merge(pools: list[list[Contig]], rng: random.Random, target_bp: int) -> tuple[list[tuple[str, str]], int]:
    """Shuffled passes over the pooled unique contigs until target_bp; returns (records, copies)."""
    pool = pool_unique(pools)
    records: list[tuple[str, str]] = []
    total, copy = 0, 0
    while total < target_bp:
        copy += 1
        order = list(range(len(pool)))
        rng.shuffle(order)
        for i in order:
            if total >= target_bp:
                break
            c = pool[i]
            suffix = "" if copy == 1 else f"__copy{copy}"
            records.append((f"{c.source}__{c.name}{suffix}", c.seq))
            total += len(c.seq)
    return records, copy


def write_bin(out_dir: Path, filename: str, records: list[tuple[str, str]], row: dict) -> dict:
    data = fasta_text(records).encode()
    (out_dir / filename).write_bytes(data)
    row = dict(row)
    row.update(file=filename, total_bp=sum(len(s) for _, s in records), n_contigs=len(records),
               sha256=hashlib.sha256(data).hexdigest())
    return row


def update_manifest(out_dir: Path, rows: list[dict], replace_all: bool) -> None:
    path = out_dir / MANIFEST
    existing: dict[str, dict] = {}
    if path.exists() and not replace_all:
        with path.open(newline="") as f:
            existing = {r["file"]: r for r in csv.DictReader(f)}
    for r in rows:
        existing[r["file"]] = {k: r.get(k, "") for k in FIELDS}
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        for name in sorted(existing):
            w.writerow(existing[name])


def rng_for(seed: int, key: str) -> random.Random:
    return random.Random(f"{seed}:{key}")


def make_set(bins: list[Path], out_dir: Path, seed: int, count: int, min_bp: int, max_bp: int) -> list[dict]:
    if count < 1 or not 0 < min_bp <= max_bp:
        raise ValueError("need count >= 1 and 0 < min-bp <= max-bp")
    real = {b.stem: read_fasta(b) for b in sorted(bins)}
    lengths = {k: sum(len(c.seq) for c in v) for k, v in real.items()}
    largest = max(lengths.values())
    names = sorted(real)
    rows = []
    for i in range(count):
        target = min_bp if count == 1 else round(min_bp + i * (max_bp - min_bp) / (count - 1))
        key = f"set-{i:03d}"
        rng = rng_for(seed, key)
        if target <= largest:
            source = rng.choice([n for n in names if lengths[n] >= target])
            records = subsample(real[source], rng, target_bp=target)
            row = {"method": "subsample", "source_bins": source,
                   "fraction": f"{sum(len(s) for _, s in records) / lengths[source]:.4f}", "copies": 1}
        else:
            combos = [c for k in range(2, min(4, len(names)) + 1)
                      for c in itertools.combinations(names, k)]
            covering = [c for c in combos
                        if sum(len(x.seq) for x in pool_unique([real[s] for s in c])) >= target]
            sources = list(rng.choice(covering)) if covering else max(combos, key=len)
            records, copies = merge([real[s] for s in sources], rng, target)
            row = {"method": "merge", "source_bins": ";".join(sources), "fraction": "", "copies": copies}
        row.update(target_bp=target, seed=seed, key=key)
        rows.append(write_bin(out_dir, f"syn_{i:03d}.fa", records, row))
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set", help="default set spread evenly over total length")
    s.add_argument("--bins", type=Path, required=True, help="directory with the real *.fa bins")
    s.add_argument("--count", type=int, default=DEFAULT_COUNT)
    s.add_argument("--min-bp", type=int, default=DEFAULT_MIN_BP)
    s.add_argument("--max-bp", type=int, default=DEFAULT_MAX_BP)
    ss = sub.add_parser("subsample", help="keep a random fraction of one bin's contigs")
    ss.add_argument("--bin", type=Path, required=True)
    ss.add_argument("--fraction", type=float, required=True)
    m = sub.add_parser("merge", help="pool 2-4 bins and take contigs up to a target length")
    m.add_argument("--bin", type=Path, action="append", required=True)
    m.add_argument("--target-bp", type=int, required=True)
    for q in (s, ss, m):
        q.add_argument("--out", type=Path, required=True)
        q.add_argument("--seed", type=int, default=42)
    a = p.parse_args(argv)

    a.out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "set":
        bins = sorted(a.bins.glob("*.fa"))
        if not bins:
            p.error(f"no *.fa files in {a.bins}")
        rows = make_set(bins, a.out, a.seed, a.count, a.min_bp, a.max_bp)
        update_manifest(a.out, rows, replace_all=True)
    elif a.cmd == "subsample":
        key = f"subsample-{a.bin.stem}-{a.fraction:g}"
        records = subsample(read_fasta(a.bin), rng_for(a.seed, key), fraction=a.fraction)
        total = sum(len(c.seq) for c in read_fasta(a.bin))
        row = {"method": "subsample", "source_bins": a.bin.stem, "copies": 1, "target_bp": "",
               "fraction": f"{sum(len(s) for _, s in records) / total:.4f}", "seed": a.seed, "key": key}
        rows = [write_bin(a.out, f"sub_{a.bin.stem}_f{a.fraction:g}_s{a.seed}.fa", records, row)]
        update_manifest(a.out, rows, replace_all=False)
    else:
        if not 2 <= len(a.bin) <= 4:
            p.error("merge takes 2 to 4 --bin arguments")
        sources = sorted({b.stem: b for b in a.bin}.items())
        key = f"merge-{'+'.join(n for n, _ in sources)}-{a.target_bp}"
        records, copies = merge([read_fasta(b) for _, b in sources], rng_for(a.seed, key), a.target_bp)
        row = {"method": "merge", "source_bins": ";".join(n for n, _ in sources), "fraction": "",
               "copies": copies, "target_bp": a.target_bp, "seed": a.seed, "key": key}
        rows = [write_bin(a.out, f"merge_{a.target_bp}bp_s{a.seed}.fa", records, row)]
        update_manifest(a.out, rows, replace_all=False)
    for r in rows:
        print(f"{r['file']}: {r['method']} {r['source_bins']} total_bp={r['total_bp']} "
              f"contigs={r['n_contigs']} copies={r['copies']} sha256={r['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
