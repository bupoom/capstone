"""Train one HistGradientBoostingClassifier on one CSV dataset (runs inside the image).

    train.py <input.csv>

The last column is the binary label, the others are numeric features. Prints one line
`MLFIT_REPORT<TAB>rows=..<TAB>cols=..<TAB>accuracy=..<TAB>n_iter=..` (parsed by posthoc.py).
Exits non-zero on any error.
"""

import sys

import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import train_test_split

MAX_ITER = 100
SPLIT_SEED = 42


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: train.py <input.csv>", file=sys.stderr)
        return 2
    df = pd.read_csv(argv[1])
    if df.shape[1] < 2:
        print(f"{argv[1]}: need at least one feature column and a label column", file=sys.stderr)
        return 1
    x, y = df.iloc[:, :-1], df.iloc[:, -1]
    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.2, random_state=SPLIT_SEED)
    model = HistGradientBoostingClassifier(max_iter=MAX_ITER, early_stopping=False, random_state=0)
    model.fit(x_train, y_train)
    accuracy = model.score(x_test, y_test)
    print(f"MLFIT_REPORT\trows={df.shape[0]}\tcols={df.shape[1] - 1}\t"
          f"accuracy={accuracy:.6f}\tn_iter={model.n_iter_}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
