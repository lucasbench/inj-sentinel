
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

DATA = Path("strategy_lab/ml/market_dataset_v4.csv")
MODEL_DIR = Path("strategy_lab/ml/models")
MODEL_PATH = MODEL_DIR / "shadow_v1.joblib"
METADATA_PATH = MODEL_DIR / "shadow_v1_metadata.json"

MODEL_VERSION = "shadow_v1"
CUTOFF = 1791708300  # 2026-10-11 08:45 UTC

FEATURES = [
    "price_change_pct",
    "price_range_pct",
    "trade_count",
    "quantity",
    "notional",
    "buy_pct",
    "liquidations",
    "previous_price_change_pct",
    "previous_trade_count",
    "previous_notional",
    "rolling_3_price_change_pct",
    "rolling_3_trade_count",
    "rolling_3_notional",
    "rolling_3_volatility",
]


def utc_timestamp(timestamp):
    return datetime.fromtimestamp(
        timestamp, timezone.utc
    ).isoformat()


def load_training_data():
    features = []
    targets = []
    training_windows = []

    with DATA.open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            try:
                window_end = int(row["window_end"])
                future_observed_at = int(
                    row["future_observed_at"]
                )
                future_return = float(
                    row["forward_return_15m_pct"]
                )

                # The label must have been observable
                # strictly before the training cutoff.
                if (
                    window_end >= CUTOFF
                    or future_observed_at >= CUTOFF
                    or future_observed_at <= window_end
                    or not math.isfinite(future_return)
                ):
                    continue

                values = []

                for feature in FEATURES:
                    raw = row.get(feature, "")
                    value = float(raw) if raw else float("nan")
                    values.append(
                        value if math.isfinite(value)
                        else float("nan")
                    )

                features.append(values)
                targets.append(int(future_return > 0))
                training_windows.append(window_end)

            except (ValueError, TypeError, KeyError):
                continue

    if not features:
        raise RuntimeError("No eligible training records")

    return (
        np.asarray(features, dtype=float),
        np.asarray(targets, dtype=int),
        training_windows,
    )


def main():
    # Do not silently replace an existing frozen model.
    if MODEL_PATH.exists() or METADATA_PATH.exists():
        raise FileExistsError(
            "Shadow V1 artifact already exists. "
            "Use a new model version for retraining."
        )

    X_train, y_train, windows = load_training_data()

    if len(np.unique(y_train)) != 2:
        raise RuntimeError(
            "Training data must contain both target classes"
        )

    model = Pipeline([
        (
            "imputer",
            SimpleImputer(
                strategy="constant",
                fill_value=0,
                add_indicator=True,
                keep_empty_features=True,
            ),
        ),
        (
            "forest",
            RandomForestClassifier(
                n_estimators=100,
                max_depth=8,
                min_samples_leaf=20,
                class_weight="balanced",
                random_state=42,
                n_jobs=-1,
            ),
        ),
    ])

    print("Training:", MODEL_VERSION)
    print("Rows:", len(X_train))
    print("Features:", len(FEATURES))
    print("Cutoff:", utc_timestamp(CUTOFF))

    model.fit(X_train, y_train)

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    dataset_hash = hashlib.sha256(
        DATA.read_bytes()
    ).hexdigest()

    metadata = {
        "model_version": MODEL_VERSION,
        "model_file": MODEL_PATH.name,
        "dataset": str(DATA),
        "dataset_sha256": dataset_hash,
        "training_cutoff_utc": utc_timestamp(CUTOFF),
        "training_rows": len(X_train),
        "training_first_window_utc": utc_timestamp(
            min(windows)
        ),
        "training_last_window_utc": utc_timestamp(
            max(windows)
        ),
        "positive_class_rate": float(y_train.mean()),
        "features": FEATURES,
        "target": "forward_return_15m_pct > 0",
        "scikit_learn_version": sklearn.__version__,
        "model_parameters": {
            "n_estimators": 100,
            "max_depth": 8,
            "min_samples_leaf": 20,
            "class_weight": "balanced",
            "random_state": 42,
        },
        "limitations": [
            "Research-only model; not approved for trading",
            "Historical window persistence times unavailable",
            "MARK prices are not executable trade prices",
            "Missing features imputed to zero with indicators",
            "No evidence of positive trading expectancy yet",
        ],
    }

    # Save the model and its training metadata.
    joblib.dump(model, MODEL_PATH)

    METADATA_PATH.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )

    print("Saved model:", MODEL_PATH)
    print("Saved metadata:", METADATA_PATH)
    print("Training completed successfully")
    print("No orders placed. Production DB unchanged.")


if __name__ == "__main__":
    main()
