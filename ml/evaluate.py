"""Evaluate the three models: A) leave-source-out, B) 5-fold. Writes ml/results/ and the figures.

    .venv-ml/bin/python ml/evaluate.py
"""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import common as c  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.model_selection import KFold  # noqa: E402

OUT = c.ROOT / "ml" / "results"
FIG = c.ROOT / "docs" / "reports" / "figures"
BLUE, ORANGE, INK, GRID = "#257de0", "#f47230", "#52514e", "#e4e3df"
TITLES = {"linear": "Linear (total length)", "xgboost": "XGBoost", "mlp": "PyTorch MLP"}


def plot(preds: pd.DataFrame, series: list[tuple[str, str, str, str]], title: str, name: str) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(12, 5), sharex=True, sharey=True)
    values = preds[["actual_mib", "predicted_mib"]].to_numpy()
    lim = (values.min() - 60, values.max() + 60)
    for ax, model in zip(axes, c.MODELS, strict=True):
        ax.plot(lim, lim, color=INK, lw=1, ls="--", label="predicted = actual")
        for split, label, color, marker in series:
            d = preds[(preds["model"] == model) & (preds["split"] == split)]
            ax.scatter(d["actual_mib"], d["predicted_mib"], s=40, c=color, marker=marker,
                       edgecolors="white", linewidths=0.6, label=label, zorder=3)
        ax.set(title=TITLES[model], xlim=lim, ylim=lim, aspect="equal", xlabel="actual anon peak (MiB)")
        ax.grid(color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("predicted (MiB)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncols=len(labels), frameon=False)
    fig.suptitle(f"{title}  (points below the dashed line are under-predictions)")
    fig.tight_layout(rect=(0, 0.11, 1, 0.97))
    fig.savefig(FIG / name, dpi=150)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = c.load()
    cols = c.features(df)
    x, y = df[cols].astype(float), df[c.TARGET].to_numpy(dtype=float) / c.MIB
    preds, rows = [], []

    def run(evaluation: str, split: str, train: np.ndarray, test: np.ndarray) -> None:
        assert not set(train) & set(test)
        for model, fit in c.MODELS.items():
            p = fit(x.iloc[train], y[train])[0](x.iloc[test])
            preds.extend({"evaluation": evaluation, "split": split, "model": model,
                          "task_id": df["task_id"][i], "total_length": int(x[c.LENGTH][i]),
                          "actual_mib": y[i], "predicted_mib": v} for i, v in zip(test, p, strict=True))

    # A. leave-source-out, subsamples only
    med, ce1 = c.subsample_index(df, "medium_bin1"), c.subsample_index(df, "ce1")
    overlap = c.contig_overlap(df, med, ce1)
    assert overlap["identical"] == overlap["a_inside_b"] == overlap["b_inside_a"] == 0, overlap
    run("A", "medium_bin1->ce1", med, ce1)
    run("A", "ce1->medium_bin1", ce1, med)

    # B. 5-fold on all rows (optimistic: contigs are shared between folds)
    leak = []
    for k, (train, test) in enumerate(KFold(5, shuffle=True, random_state=c.SEED).split(x)):
        run("B", f"fold{k}", train, test)
        seen = {c.canonical(s) for i in train for s in c.contigs(df, i)}
        held = [c.canonical(s) for i in test for s in c.contigs(df, i)]
        leak.append(sum(s in seen for s in held) / len(held))

    preds = pd.DataFrame(preds)

    def row(evaluation: str, split: str, model: str, d: pd.DataFrame) -> dict:
        return {"evaluation": evaluation, "split": split, "model": model,
                **c.metrics(d["actual_mib"].to_numpy(), d["predicted_mib"].to_numpy())}

    for (split, model), d in preds[preds["evaluation"] == "A"].groupby(["split", "model"], sort=False):
        rows.append(row("A", split, model, d))
    for ev in ("A", "B"):
        for model, d in preds[preds["evaluation"] == ev].groupby("model", sort=False):
            rows.append(row(ev, "pooled", model, d))

    # MLP seed sensitivity (reported only; the headline seed stays 42)
    seeds = []
    for split, train, test in (("medium_bin1->ce1", med, ce1), ("ce1->medium_bin1", ce1, med)):
        for s in range(10):
            p = c.fit_mlp(x.iloc[train], y[train], seed=s)[0](x.iloc[test])
            seeds.append({"split": split, "seed": s, **c.metrics(y[test], p)})
    seeds = pd.DataFrame(seeds)

    ranges = {k: {"length": [int(x[c.LENGTH][i].min()), int(x[c.LENGTH][i].max())],
                  "actual_mib": [float(y[i].min()), float(y[i].max())]}
              for k, i in (("medium_bin1", med), ("ce1", ce1))}
    info = {"run_id": c.RUN_ID, "features": cols, "seed": c.SEED, "xgboost": c.XGB_PARAMS,
            "mlp": c.MLP_PARAMS, "contig_overlap_medium_bin1_vs_ce1": overlap,
            "kfold_test_contigs_seen_in_train_frac": leak, "ranges": ranges}

    preds.to_csv(OUT / "predictions.csv", index=False, float_format="%.3f")
    table = pd.DataFrame(rows)
    table.to_csv(OUT / "metrics.csv", index=False, float_format="%.3f")
    seeds.to_csv(OUT / "mlp_seeds.csv", index=False, float_format="%.3f")
    (OUT / "info.json").write_text(json.dumps(info, indent=2) + "\n")

    plot(preds[preds["evaluation"] == "A"],
         [("medium_bin1->ce1", "train medium_bin1, test ce1", BLUE, "o"),
          ("ce1->medium_bin1", "train ce1, test medium_bin1", ORANGE, "^")],
         "A. Leave-source-out", "ml-a-leave-source-out.png")
    b = preds[preds["evaluation"] == "B"].assign(split="all")
    plot(b, [("all", "out-of-fold prediction", BLUE, "o")],
         "B. 5-fold, optimistic (leakage)", "ml-b-5fold.png")

    print(table.to_string(index=False, float_format="%.2f"))
    print(seeds.groupby("split")[["mae_mib", "max_under_mib"]].agg(["min", "median", "max"]).round(1))
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
