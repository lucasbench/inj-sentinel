import csv
import hashlib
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

    actual_sha256 = hashlib.sha256(EVIDENCE.read_bytes()).hexdigest()
    expected_sha256 = manifest["sha256"]

    checksum_matches = actual_sha256 == expected_sha256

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

    ahead_of_checkpoint = sorted(
        trade_id for trade_id in evidence
        if trade_id > last_id
    )

    missing = sorted(database.keys() - evidence.keys())
    unexpected = sorted(
        trade_id for trade_id in evidence
        if trade_id <= baseline
        or (trade_id <= last_id and trade_id not in database)
    )
    mismatched = []
    invalid_observations = []

    from datetime import datetime, timezone

    for trade_id, row in evidence.items():
        try:
            opened = datetime.fromisoformat(row["opened_at_utc"])
            observed = datetime.fromisoformat(row["observed_at_utc"])
            delay = float(row["observation_delay_seconds"])

            if (
                opened.utcoffset() is None
                or observed.utcoffset() is None
                or not (-0.001 <=
                        (observed - opened).total_seconds() - delay
                        <= 0.001)
                or delay < 0
            ):
                invalid_observations.append(trade_id)
        except (KeyError, ValueError, TypeError, OverflowError):
            invalid_observations.append(trade_id)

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
    print("Checksum matches:", checksum_matches)
    print("Missing IDs:", missing)
    print("Ahead of checkpoint:", ahead_of_checkpoint)
    print("Unexpected IDs:", unexpected)
    print("Mismatched IDs:", mismatched)
    print("Invalid observations:", invalid_observations)

    if not checksum_matches or missing or ahead_of_checkpoint or unexpected or mismatched or invalid_observations:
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
