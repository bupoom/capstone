"""Pre-run input features of a CheckM2 bin (FASTA only; CheckM2 is not run).

Every feature here is computable from the input file before the task runs, so it may be used
as a model input. CheckM2's own outputs (e.g. Total_Coding_Sequences) are post-hoc and are not
features. A predicted protein count would be the strongest signal (Step 0) but needs a gene
caller; a pre-run Prodigal step is a Phase 2 option.

Pure Python; loaded by the engine through workflow.yaml (`features: features.py`).
"""

from __future__ import annotations

from pathlib import Path

FEATURE_NAMES = ("file_size_bytes", "n_contigs", "total_length", "gc_content", "n50", "longest_contig")


def contig_lengths_and_gc(path: Path) -> tuple[list[int], int, int]:
    """Contig lengths, G+C count and A+C+G+T count of a FASTA file."""
    lengths: list[int] = []
    gc = acgt = 0
    current = None
    with open(path, "rb") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(b">"):
                if current is not None:
                    lengths.append(current)
                current = 0
                continue
            if current is None:
                raise ValueError(f"{path}: sequence data before the first '>' header")
            seq = line.upper()
            current += len(seq)
            g, c = seq.count(b"G"), seq.count(b"C")
            gc += g + c
            acgt += g + c + seq.count(b"A") + seq.count(b"T")
    if current is not None:
        lengths.append(current)
    return lengths, gc, acgt


def n50(lengths: list[int]) -> int:
    """Length of the contig at which the sorted (descending) cumulative length reaches 50%."""
    total = sum(lengths)
    running = 0
    for length in sorted(lengths, reverse=True):
        running += length
        if 2 * running >= total:
            return length
    return 0


def features(path: Path | str) -> dict:
    """Feature dict for one bin. GC content is G+C over A+C+G+T (N and other codes ignored)."""
    path = Path(path)
    lengths, gc, acgt = contig_lengths_and_gc(path)
    return {
        "file_size_bytes": path.stat().st_size,
        "n_contigs": len(lengths),
        "total_length": sum(lengths),
        "gc_content": gc / acgt if acgt else None,
        "n50": n50(lengths),
        "longest_contig": max(lengths, default=0),
    }
