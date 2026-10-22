
import json
import math
import sqlite3
import time
from collections import deque
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
PRODUCTION_DB = ROOT / "sentinel_history.db"
MODEL_DIR = ROOT / "strategy_lab/ml/models"
MODEL_PATH = MODEL_DIR / "shadow_v1.joblib"
METADATA_PATH = MODEL_DIR / "shadow_v1_metadata.json"
RESEARCH_DB = Path(__file__).resolve().parent / "ml_shadow_research.db"

MAX_WINDOW_AGE_SECONDS = 600
WINDOW_SECONDS = 300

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


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def average(values):
    valid = [v for v in values if v is not None]
    return sum(valid) / len(valid) if valid else None


def volatility(values):
    valid = [v for v in values if v is not None]
    if len(valid) < 2:
        return None
    mean = sum(valid) / len(valid)
    return math.sqrt(
        sum((value - mean) ** 2 for value in valid) / len(valid)
    )


def initialize_ledger(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            model_version TEXT NOT NULL,
            symbol TEXT NOT NULL,
            market_id TEXT NOT NULL,
            window_end INTEGER NOT NULL,
            predicted_at INTEGER NOT NULL,
            window_age_seconds INTEGER NOT NULL,
            probability_up REAL NOT NULL,
            predicted_direction TEXT NOT NULL,
            features_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PREDICTED',
            entry_observed_at INTEGER,
            entry_price REAL,
            exit_observed_at INTEGER,
            exit_price REAL,
            gross_return_pct REAL,
            evaluated_at INTEGER,
            UNIQUE(model_version, market_id, window_end)
        )
    """)
    connection.commit()


def read_recent_windows(now):
    connection = sqlite3.connect(
        f"file:{PRODUCTION_DB.as_posix()}?mode=ro",
        uri=True,
        timeout=10,
    )
    connection.execute("PRAGMA query_only=ON")

    # Retrieve enough prior windows to construct the
    # previous and rolling-three features.
    earliest = now - MAX_WINDOW_AGE_SECONDS - 900

    rows = connection.execute("""
        SELECT
            market_id, symbol, window_end,
            price_change_pct, price_range_pct,
            trade_count, quantity, notional,
            buy_pct, liquidations
        FROM market_windows
        WHERE window_end >= ?
          AND window_end <= ?
        ORDER BY symbol, window_end
    """, (earliest, now)).fetchall()

    connection.close()
    return rows


def build_candidates(rows, now):
    history = {}
    candidates = []

    for row in rows:
        (
            market_id, symbol, window_end,
            change, price_range, trade_count,
            quantity, notional, buy_pct,
            liquidations,
        ) = row

        past = history.setdefault(symbol, deque(maxlen=3))

        if past and window_end - past[-1][0] != WINDOW_SECONDS:
            past.clear()

        previous = past[-1][1] if past else None

        changes = [item[1]["change"] for item in past]
        counts = [item[1]["count"] for item in past]
        notionals = [item[1]["notional"] for item in past]

        features = {
            "price_change_pct": number(change),
            "price_range_pct": number(price_range),
            "trade_count": number(trade_count),
            "quantity": number(quantity),
            "notional": number(notional),
            "buy_pct": number(buy_pct),
            "liquidations": number(liquidations),
            "previous_price_change_pct":
                previous["change"] if previous else None,
            "previous_trade_count":
                previous["count"] if previous else None,
            "previous_notional":
                previous["notional"] if previous else None,
            "rolling_3_price_change_pct": average(changes),
            "rolling_3_trade_count": average(counts),
            "rolling_3_notional": average(notionals),
            "rolling_3_volatility": volatility(changes),
        }

        age = now - window_end

        if 0 <= age <= MAX_WINDOW_AGE_SECONDS:
            candidates.append({
                "market_id": market_id,
                "symbol": symbol,
                "window_end": window_end,
                "features": features,
            })

        past.append((
            window_end,
            {
                "change": number(change),
                "count": number(trade_count),
                "notional": number(notional),
            },
        ))

    latest = {}

    for candidate in candidates:
        symbol = candidate["symbol"]
        if (
            symbol not in latest
            or candidate["window_end"] > latest[symbol]["window_end"]
        ):
            latest[symbol] = candidate

    return list(latest.values())


def main():
    metadata = json.loads(
        METADATA_PATH.read_text(encoding="utf-8")
    )
    model = joblib.load(MODEL_PATH)

    if metadata["features"] != FEATURES:
        raise RuntimeError("Model feature schema mismatch")

    if model.n_features_in_ != len(FEATURES):
        raise RuntimeError("Model input feature count mismatch")

    version = metadata["model_version"]
    started_at = int(time.time())

    rows = read_recent_windows(started_at)
    candidates = build_candidates(rows, started_at)

    ledger = sqlite3.connect(RESEARCH_DB, timeout=15)
    initialize_ledger(ledger)

    inserted = 0
    duplicates = 0
    stale = 0

    for candidate in candidates:
        features = candidate["features"]

        values = np.array([[
            value if value is not None else np.nan
            for value in (
                features[name] for name in FEATURES
            )
        ]], dtype=float)

        probability = float(model.predict_proba(values)[0, 1])

        # Timestamp the prediction after inference, not
        # at the historical market-window boundary.
        predicted_at = int(time.time())
        window_age = predicted_at - candidate["window_end"]

        if not 0 <= window_age <= MAX_WINDOW_AGE_SECONDS:
            stale += 1
            continue

        direction = "UP" if probability >= 0.5 else "DOWN"

        cursor = ledger.execute("""
            INSERT OR IGNORE INTO predictions (
                model_version, symbol, market_id,
                window_end, predicted_at,
                window_age_seconds, probability_up,
                predicted_direction, features_json,
                status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PREDICTED')
        """, (
            version,
            candidate["symbol"],
            candidate["market_id"],
            candidate["window_end"],
            predicted_at,
            window_age,
            probability,
            direction,
            json.dumps(features, sort_keys=True),
        ))

        if cursor.rowcount == 1:
            inserted += 1
        else:
            duplicates += 1

    ledger.commit()
    ledger.close()

    print("Model:", version)
    print("Market rows inspected:", len(rows))
    print("Fresh candidates:", len(candidates))
    print("New predictions:", inserted)
    print("Duplicates skipped:", duplicates)
    print("Expired during processing:", stale)
    print("Research ledger:", RESEARCH_DB)
    print("Production DB: read-only")
    print("Orders placed: 0")


if __name__ == "__main__":
    main()
