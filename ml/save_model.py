"""Fit the recommended model (linear on total length) on all 60 rows and save it as JSON.

    .venv-ml/bin/python ml/save_model.py
"""
from __future__ import annotations

import json

import common as c
import numpy as np
import pandas as pd

PATH = c.ROOT / "ml" / "models" / "linear_total_length.json"


def predict_mib(model: dict, total_length: np.ndarray, *, with_margin: bool = True) -> np.ndarray:
    p = model["intercept_mib"] + model["slope_mib_per_bp"] * np.asarray(total_length, dtype=float)
    return p + model["margin_mib"] if with_margin else p


def main() -> None:
    df = c.load()
    y = df[c.TARGET].to_numpy(dtype=float) / c.MIB
    predict, fitted = c.fit_linear(df, y)
    table = pd.read_csv(c.ROOT / "ml" / "results" / "metrics.csv")
    linear = table[table["model"] == "linear"]
    in_sample = c.metrics(y, predict(df))
    # Largest under-prediction seen in either evaluation or in this fit, rounded up to 0.1 MiB.
    worst = max(linear["max_under_mib"].max(), in_sample["max_under_mib"])
    model = {"model": "linear", "feature": c.LENGTH, "target": c.TARGET, "unit": "MiB",
             "intercept_mib": float(fitted.intercept_), "slope_mib_per_bp": float(fitted.coef_[0]),
             "margin_mib": float(np.ceil(worst * 10) / 10),
             "valid_total_length": [int(df[c.LENGTH].min()), int(df[c.LENGTH].max())],
             "trained_on": {"run_id": c.RUN_ID, "rows": len(df)}, "in_sample": in_sample}
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(model, indent=2) + "\n")
    saved = json.loads(PATH.read_text())
    assert np.allclose(predict_mib(saved, df[c.LENGTH], with_margin=False), predict(df))
    assert (predict_mib(saved, df[c.LENGTH]) >= y).all()
    print(PATH.read_text())
    top = predict_mib(saved, [saved["valid_total_length"][1]])[0]
    print(f"largest input: predicted+margin {top:.1f} MiB, actual max {y.max():.1f} MiB")
    resid = y - predict(df)
    print(df.assign(r=resid).groupby("diag_manifest_method")["r"].agg(["count", "mean", "min", "max"]))


if __name__ == "__main__":
    main()
