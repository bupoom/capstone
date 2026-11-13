"""CheckM2 features.py and the synthetic input generator (fixture FASTA files, no CheckM2)."""

import csv
import hashlib
import importlib.util
import sys
from pathlib import Path

import pytest

WL = Path(__file__).resolve().parent.parent / "workloads" / "checkm2"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # Register before exec: dataclasses (Python <= 3.13) look the module up in sys.modules.
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


features = load(WL / "features.py", "checkm2_features")
gen = load(WL / "tools" / "make_synthetic.py", "make_synthetic")


def fasta(path: Path, contigs: dict[str, str]) -> Path:
    path.write_text("".join(f">{k} desc\n{v[:5]}\n{v[5:]}\n" for k, v in contigs.items()))
    return path


@pytest.fixture
def bins(tmp_path: Path) -> Path:
    d = tmp_path / "bins"
    d.mkdir()
    fasta(d / "a.fa", {f"a{i}": "ACGTN" * (i + 3) for i in range(20)})
    fasta(d / "b.fa", {f"b{i}": "GGCCA" * (i + 1) for i in range(10)})
    fasta(d / "c.fa", {f"c{i}": "ATATG" * 4 for i in range(5)})
    return d


def test_features(tmp_path):
    f = fasta(tmp_path / "x.fa", {"c1": "GGGGCCCCAA", "c2": "ATATANNNNN", "c3": "GC"})
    got = features.features(f)
    assert got["n_contigs"] == 3 and got["total_length"] == 22 and got["longest_contig"] == 10
    assert got["n50"] == 10                    # sorted 10,10,2: 10 >= 11 fails, 20 >= 11
    assert got["gc_content"] == pytest.approx(10 / 17)   # N not counted
    assert got["file_size_bytes"] == f.stat().st_size
    assert set(got) == set(features.FEATURE_NAMES)


def test_features_rejects_headerless(tmp_path):
    (tmp_path / "bad.fa").write_text("ACGT\n")
    with pytest.raises(ValueError):
        features.features(tmp_path / "bad.fa")


def sha256s(d: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir())}


def test_set_is_deterministic_and_seed_dependent(tmp_path, bins):
    args = ["set", "--bins", str(bins), "--count", "8", "--min-bp", "50", "--max-bp", "900"]
    gen.main([*args, "--out", str(tmp_path / "r1")])
    gen.main([*args, "--out", str(tmp_path / "r2")])
    gen.main([*args, "--out", str(tmp_path / "r3"), "--seed", "7"])
    assert sha256s(tmp_path / "r1") == sha256s(tmp_path / "r2")      # incl. manifest.csv
    assert sha256s(tmp_path / "r1") != sha256s(tmp_path / "r3")


def test_set_manifest_and_methods(tmp_path, bins):
    out = tmp_path / "out"
    # Fixture bins hold 1250 + 275 + 20 bp of unique sequence (c repeats one contig), so 3000 bp repeats.
    gen.main(["set", "--bins", str(bins), "--count", "6", "--min-bp", "50", "--max-bp", "3000",
              "--out", str(out)])
    rows = list(csv.DictReader((out / "manifest.csv").open()))
    assert len(rows) == 6 and list(rows[0]) == gen.FIELDS
    largest = max(sum(len(c.seq) for c in gen.read_fasta(b)) for b in bins.glob("*.fa"))
    for r in rows:
        data = (out / r["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == r["sha256"]
        assert int(r["total_bp"]) >= int(r["target_bp"])
        assert r["method"] == ("subsample" if int(r["target_bp"]) <= largest else "merge")
        if r["method"] == "merge":
            assert 2 <= len(r["source_bins"].split(";")) <= 4
    pool = sum(len(c.seq) for c in gen.pool_unique([gen.read_fasta(b) for b in sorted(bins.glob("*.fa"))]))
    for r in rows:   # contigs repeat only when the target exceeds all bins together
        assert (int(r["copies"]) > 1) == (int(r["target_bp"]) > pool)
    assert int(rows[-1]["copies"]) >= 2


def test_subsample_fraction_and_order(tmp_path, bins):
    out = tmp_path / "out"
    gen.main(["subsample", "--bin", str(bins / "a.fa"), "--fraction", "0.5", "--out", str(out)])
    contigs = gen.read_fasta(next(out.glob("sub_*.fa")))
    assert len(contigs) == 10
    idx = [int(c.name.split("__a")[1]) for c in contigs]
    assert idx == sorted(idx)                  # original order kept
    with pytest.raises(ValueError):
        gen.subsample(gen.read_fasta(bins / "a.fa"), gen.rng_for(1, "k"), fraction=0)


def test_merge_repeats_with_copy_suffix_and_manifest_accumulates(tmp_path, bins):
    out = tmp_path / "out"
    gen.main(["merge", "--bin", str(bins / "b.fa"), "--bin", str(bins / "c.fa"),
              "--target-bp", "500", "--out", str(out)])
    gen.main(["subsample", "--bin", str(bins / "a.fa"), "--fraction", "0.2", "--out", str(out)])
    merged = gen.read_fasta(out / "merge_500bp_s42.fa")
    assert sum(len(c.seq) for c in merged) >= 500
    assert any(c.name.endswith("__copy2") for c in merged)
    assert len(list(csv.DictReader((out / "manifest.csv").open()))) == 2


# ------------------------------------------------------------ posthoc.py

posthoc = load(WL / "posthoc.py", "checkm2_posthoc")

REPORT = (
    "[INFO] Processing bin: x\n"
    "CHECKM2_REPORT\tName\tCompleteness\tContamination\tTranslation_Table_Used\tAverage_Gene_Length"
    "\tTotal_Coding_Sequences\tAdditional_Notes\n"
    "CHECKM2_REPORT\tx\t13.43\t0.07\t11\t244.45\t595\tNone\n"
    "[INFO] Done in 197s.\n"
)


def test_posthoc_parses_the_report_lines():
    assert posthoc.parse(REPORT) == {
        "completeness": 13.43, "contamination": 0.07, "translation_table_used": 11,
        "average_gene_length": 244.45, "total_coding_sequences": 595, "additional_notes": None}


def test_posthoc_finds_report_after_an_unterminated_wrapper_line_and_ignores_garbage():
    assert posthoc.parse("CAPSTONE_PEAK {}" + REPORT)["total_coding_sequences"] == 595
    assert posthoc.parse("") == {}
    assert posthoc.parse("CHECKM2_REPORT\tName\tA\n") == {}                      # header only
    assert posthoc.parse("CHECKM2_REPORT\tName\tA\nCHECKM2_REPORT\tx\n") == {}     # ragged row


def test_default_range_is_r32():
    assert (gen.DEFAULT_COUNT, gen.DEFAULT_MIN_BP, gen.DEFAULT_MAX_BP) == (60, 500_000, 3_400_000)


def test_default_max_bp_is_within_the_unique_pool_and_merge_dedupes(tmp_path, bins):
    pool = gen.pool_unique([gen.read_fasta(b) for b in sorted(bins.glob("*.fa"))])
    assert len({c.seq for c in pool}) == len(pool)
    out = tmp_path / "out"
    gen.main(["merge", "--bin", str(bins / "b.fa"), "--bin", str(bins / "c.fa"),
              "--target-bp", "290", "--out", str(out)])
    seqs = [c.seq for c in gen.read_fasta(out / "merge_290bp_s42.fa")]
    assert len(seqs) == len(set(seqs))         # c.fa's five identical contigs count once
