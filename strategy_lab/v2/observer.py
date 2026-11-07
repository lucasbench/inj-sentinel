"""Sentinel V2 — isolated, research-only forward observer."""

import json
import sqlite3

from strategy_v2 import evaluate_signal
from datetime import datetime, timezone
from pathlib import Path

V2_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = V2_DIR.parent.parent

PRODUCTION_DB = PROJECT_ROOT / "sentinel_history.db"
CHECKPOINT_FILE = V2_DIR / "checkpoint.json"

RESEARCH_ONLY = True
LIVE_TRADING_ENABLED = False


def load_checkpoint():
    with CHECKPOINT_FILE.open("r", encoding="utf-8") as handle:
        checkpoint = json.load(handle)

    if checkpoint.get("strategy") != "Sentinel V2":
        raise RuntimeError("Unexpected checkpoint strategy")

    if checkpoint.get("mode") != "RESEARCH_ONLY":
        raise RuntimeError("V2 must remain research-only")

    if checkpoint.get("live_trading_enabled") is not False:
        raise RuntimeError("Live trading must remain disabled")

    if checkpoint.get("schema_version") != 1:
        raise RuntimeError("Unsupported checkpoint schema")

    baseline = checkpoint.get("baseline_alert_id")
    last_processed = checkpoint.get("last_processed_alert_id")

    if (
        isinstance(baseline, bool)
        or not isinstance(baseline, int)
        or isinstance(last_processed, bool)
        or not isinstance(last_processed, int)
        or baseline < 0
        or last_processed < baseline
    ):
        raise RuntimeError("Invalid checkpoint alert IDs")

    forward_start = datetime.fromisoformat(
        checkpoint["forward_start_utc"]
    )

    if (
        forward_start.tzinfo is None
        or forward_start.utcoffset() is None
    ):
        raise RuntimeError("Forward start must include timezone")

    return checkpoint, forward_start.timestamp()


def connect_production_read_only():
    if not PRODUCTION_DB.is_file():
        raise RuntimeError("Production database not found")

    connection = sqlite3.connect(
        PRODUCTION_DB.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )

    connection.execute("PRAGMA query_only=ON")

    return connection


def inspect_pending_alerts():
    checkpoint, forward_start = load_checkpoint()

    with connect_production_read_only() as connection:
        total = connection.execute(
            """
            SELECT COUNT(*)
            FROM alerts
            WHERE id > ?
              AND created_at >= ?
            """,
            (
                checkpoint["last_processed_alert_id"],
                forward_start
            )
        ).fetchone()[0]

        latest = connection.execute(
            """
            SELECT MAX(id)
            FROM alerts
            WHERE id > ?
              AND created_at >= ?
            """,
            (
                checkpoint["last_processed_alert_id"],
                forward_start
            )
        ).fetchone()[0]

    print("SENTINEL V2 — OBSERVER FOUNDATION")
    print("=" * 55)
    print("Mode: RESEARCH_ONLY")
    print("Live trading: DISABLED")
    print("Production DB: READ ONLY")
    print("Checkpoint:", checkpoint["last_processed_alert_id"])
    print("Pending alerts:", total)
    print("Latest pending alert:", latest)
    print("Checkpoint modified: NO")
    print("Orders placed: 0")




def preview_v2_signals():
    checkpoint, forward_start = load_checkpoint()

    with connect_production_read_only() as connection:
        rows = connection.execute(
            """
            SELECT id, symbol, direction,
                   anomaly_score, reference_price
            FROM alerts
            WHERE id > ?
              AND created_at >= ?
            ORDER BY id
            """,
            (
                checkpoint["last_processed_alert_id"],
                forward_start
            )
        ).fetchall()

    eligible = []
    rejected = 0

    for alert_id, symbol, direction, score, price in rows:
        signal = evaluate_signal({
            "id": alert_id,
            "symbol": symbol,
            "direction": direction,
            "anomaly_score": score,
            "reference_price": price
        })

        if signal["eligible"]:
            eligible.append(signal)
        else:
            rejected += 1

    print("\nV2 STRATEGY PREVIEW")
    print("=" * 55)
    print("Alerts evaluated:", len(rows))
    print("Eligible signals:", len(eligible))
    print("Rejected signals:", rejected)

    print("\nFirst 5 eligible signals:")
    for signal in eligible[:5]:
        print(
            signal["alert_id"],
            signal["symbol"],
            signal["direction"],
            "Score:", signal["anomaly_score"]
        )

    print("\nPositions created: 0")
    print("Checkpoint modified: NO")
    print("Production DB: READ ONLY")

if __name__ == "__main__":
    inspect_pending_alerts()
    preview_v2_signals()
