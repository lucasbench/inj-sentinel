import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = Path(__file__).resolve().parent

DB = ROOT / "sentinel_history.db"
CHECKPOINT = AUDIT / "observer_checkpoint.json"
MANIFEST = AUDIT / "evidence_manifest.json"
EVIDENCE = AUDIT / "observed_entries.csv"

def main():
    checkpoint = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    baseline = int(manifest["baseline_trade_id"])
    last_id = int(checkpoint["last_processed_trade_id"])

    if last_id < baseline:
        raise RuntimeError("Checkpoint is below baseline")

    with EVIDENCE.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        evidence_rows = list(reader)

    evidence = {}
    for row in evidence_rows:
        trade_id = int(row["trade_id"])
        if trade_id in evidence:
            raise RuntimeError(f"Duplicate evidence ID: {trade_id}")
        evidence[trade_id] = row

    with closing(sqlite3.connect(
        f"{DB.as_uri()}?mode=ro", uri=True
    )) as conn:
        db_rows = conn.execute("""
            SELECT id, alert_id, symbol, direction, opened_at
            FROM paper_trades
            WHERE id > ? AND id <= ?
            ORDER BY id
        """, (baseline, last_id)).fetchall()

    database = {row[0]: row for row in db_rows}

    missing = sorted(database.keys() - evidence.keys())
    unexpected = sorted(evidence.keys() - database.keys())
    mismatched = []

    for trade_id in sorted(database.keys() & evidence.keys()):
        _, alert_id, symbol, direction, opened_at = database[trade_id]
        row = evidence[trade_id]

        from datetime import datetime, timezone
        expected_time = datetime.fromtimestamp(
            opened_at, timezone.utc
        )

        if (
            str(alert_id) != row["alert_id"]
            or symbol != row["symbol"]
            or direction != row["direction"]
            or expected_time != datetime.fromisoformat(row["opened_at_utc"])
        ):
            mismatched.append(trade_id)

    print("SENTINEL OBSERVER RECOVERY DIAGNOSTIC")
    print("=" * 50)
    print("Baseline:", baseline)
    print("Checkpoint:", last_id)
    print("Database trades in range:", len(database))
    print("Evidence records:", len(evidence))
    print("Missing IDs:", missing)
    print("Unexpected IDs:", unexpected)
    print("Mismatched IDs:", mismatched)

    if missing or unexpected or mismatched:
        print("FAIL: manual investigation required")
        print("Production database: READ ONLY")
        print("Evidence files: UNCHANGED")
        raise SystemExit(1)
    else:
        print("PASS: trade identities and coverage verified")

    print("Production database: READ ONLY")
    print("Evidence files: UNCHANGED")

if __name__ == "__main__":
    main()
