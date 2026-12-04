"""Shared data loading, models and metrics for the memory-prediction evaluation."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LinearRegression
from xgboost import XGBRegressor

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = "20261117t212859z-034a"
DATASET = ROOT / "runs" / RUN_ID / "dataset.parquet"
BINS = ROOT / "workloads" / "checkm2" / "generated_bins" / "default"
TARGET = "target_anon_peak_bytes"
LENGTH = "pre_total_length"
MIB = 2**20
SEED = 42
SOURCES = {"medium_bin1": ("metabat2_rice_medium_bin1", 17), "ce1": ("metabat2_rice_ce1_bin1", 11)}

# Fixed before any evaluation; never tuned against a test split.
XGB_PARAMS = dict(n_estimators=200, max_depth=3, learning_rate=0.05, reg_lambda=1.0,
                  objective="reg:squarederror", random_state=SEED, n_jobs=1)
MLP_PARAMS = dict(hidden=16, epochs=1000, lr=0.01, weight_decay=1e-3)


def load() -> pd.DataFrame:
    df = pd.read_parquet(DATASET).reset_index(drop=True)
    assert len(df) == 60 and (df["status"] == "succeeded").all(), "expected 60 succeeded rows"
    assert df[features(df) + [TARGET]].notna().all().all(), "null feature or target"
    return df


def features(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if c.startswith("pre_")]


def subsample_index(df: pd.DataFrame, key: str) -> np.ndarray:
    name, expected = SOURCES[key]
    mask = (df["diag_manifest_method"] == "subsample") & (df["diag_manifest_source_bins"] == name)
    idx = np.flatnonzero(mask.to_numpy())
    assert len(idx) == expected, f"{key}: {len(idx)} rows, expected {expected}"
    return idx


def contigs(df: pd.DataFrame, i: int) -> list[str]:
    """Contig sequences of row i, from the input file whose sha256 matches the dataset."""
    data = (BINS / Path(df["input_path"][i]).name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == df["input_sha256"][i], f"row {i}: input file changed"
    records = data.decode().split(">")[1:]
    return ["".join(r.split("\n")[1:]).strip().upper() for r in records]


def canonical(seq: str) -> str:
    """Strand-independent form of a contig."""
    return min(seq, seq.translate(str.maketrans("ACGT", "TGCA"))[::-1])


def contig_overlap(df: pd.DataFrame, a: np.ndarray, b: np.ndarray) -> dict:
    """Contigs shared between the two sides: identical (either strand) and contained in another."""
    sa = {canonical(s) for i in a for s in contigs(df, i)}
    sb = {canonical(s) for i in b for s in contigs(df, i)}

    def contained(small: set[str], big: set[str]) -> int:
        text = "|".join(big)
        return sum(s in text or s.translate(str.maketrans("ACGT", "TGCA"))[::-1] in text for s in small)

    return {"contigs_a": len(sa), "contigs_b": len(sb), "identical": len(sa & sb),
            "a_inside_b": contained(sa, sb), "b_inside_a": contained(sb, sa)}


def fit_linear(x: pd.DataFrame, y: np.ndarray):
    m = LinearRegression().fit(x[[LENGTH]], y)
    return lambda t: m.predict(t[[LENGTH]]), m


def fit_xgboost(x: pd.DataFrame, y: np.ndarray):
    m = XGBRegressor(**XGB_PARAMS).fit(x, y)
    return lambda t: m.predict(t).astype(float), m


def fit_mlp(x: pd.DataFrame, y: np.ndarray, seed: int = SEED):
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    # Scaling statistics come from the training rows only.
    mu, sd = x.mean().to_numpy(), x.std(ddof=0).replace(0, 1).to_numpy()
    ymu, ysd = y.mean(), y.std() or 1.0

    def tensor(t: pd.DataFrame) -> torch.Tensor:
        return torch.tensor((t.to_numpy(dtype=float) - mu) / sd, dtype=torch.float32)

    h = MLP_PARAMS["hidden"]
    net = torch.nn.Sequential(torch.nn.Linear(x.shape[1], h), torch.nn.ReLU(),
                              torch.nn.Linear(h, h), torch.nn.ReLU(), torch.nn.Linear(h, 1))
    opt = torch.optim.AdamW(net.parameters(), lr=MLP_PARAMS["lr"], weight_decay=MLP_PARAMS["weight_decay"])
    xt, yt = tensor(x), torch.tensor((y - ymu) / ysd, dtype=torch.float32).reshape(-1, 1)
    for _ in range(MLP_PARAMS["epochs"]):
        opt.zero_grad()
        torch.nn.functional.mse_loss(net(xt), yt).backward()
        opt.step()

    def predict(t: pd.DataFrame) -> np.ndarray:
        with torch.no_grad():
            return net(tensor(t)).numpy().ravel().astype(float) * ysd + ymu

    return predict, net


MODELS = {"linear": fit_linear, "xgboost": fit_xgboost, "mlp": fit_mlp}


def metrics(y: np.ndarray, p: np.ndarray) -> dict:
    """y and p in MiB. Margins are the smallest ones for which no row of this set is under-predicted."""
    under = y - p
    return {"n": len(y), "mae_mib": float(np.abs(under).mean()),
            "mape_pct": float((np.abs(under) / y).mean() * 100),
            "max_under_mib": float(max(under.max(), 0.0)), "n_under": int((under > 0).sum()),
            "margin_mib": float(max(under.max(), 0.0)),
            "margin_pct": float(max((y / p - 1).max(), 0.0) * 100)}
