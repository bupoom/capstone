"""mlfit features.py, posthoc.py and the dataset generator (tiny fixtures, no cluster)."""

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

WL = Path(__file__).resolve().parent.parent / "workloads" / "mlfit"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


features = load(WL / "features.py", "mlfit_features")
posthoc = load(WL / "posthoc.py", "mlfit_posthoc")


def test_features(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b,c,label\n1,2,3,0\n4,5,6,1\n7,8,9,0\n")
    got = features.features(f)
    assert got == {"file_size_bytes": f.stat().st_size, "n_rows": 3, "n_cols": 4}
    assert set(got) == set(features.FEATURE_NAMES)


def test_features_crlf_trailing_blank_and_no_final_newline(tmp_path):
    f = tmp_path / "x.csv"
    f.write_bytes(b"a,label\r\n1,0\r\n2,1\r\n\r\n3,1")
    assert features.features(f)["n_rows"] == 3
    assert features.features(f)["n_cols"] == 2


def test_features_empty_file(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("")
    with pytest.raises(ValueError):
        features.features(f)


def test_posthoc_parse():
    log = "[info] x\nMLFIT_REPORT\trows=100\tcols=12\taccuracy=0.785000\tn_iter=100\nbye\n"
    assert posthoc.parse(log) == {"rows": 100, "cols": 12, "accuracy": 0.785, "n_iter": 100}


def test_posthoc_no_or_malformed_report():
    assert posthoc.parse("nothing here") == {}
    assert posthoc.parse("MLFIT_REPORT\tgarbage") == {}


def test_generator_deterministic_and_shaped(tmp_path):
    np = pytest.importorskip("numpy")  # noqa: F841
    gen = load(WL / "tools" / "make_dataset.py", "mlfit_make_dataset")
    kw = dict(seed=7, count=3, min_rows=200, max_rows=600, min_cols=3, max_cols=8)
    m1 = gen.generate(tmp_path / "a", **kw)
    m2 = gen.generate(tmp_path / "b", **kw)
    assert [r["sha256"] for r in m1] == [r["sha256"] for r in m2]
    assert [r["rows"] for r in m1] == [200, 400, 600]
    assert gen.generate(tmp_path / "c", **{**kw, "seed": 8})[0]["sha256"] != m1[0]["sha256"]
    for row in m1:
        got = features.features(tmp_path / "a" / row["file"])
        assert got["n_rows"] == row["rows"] and got["n_cols"] == row["cols"] + 1
        assert 3 <= row["cols"] <= 8
    with open(tmp_path / "a" / "manifest.csv") as f:
        assert next(csv.reader(f)) == ["file", "rows", "cols", "seed", "sha256"]
