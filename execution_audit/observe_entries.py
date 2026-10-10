import csv
import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = Path(__file__).resolve().parent
DB = ROOT / "sentinel_history.db"
CHECKPOINT = AUDIT / "observer_checkpoint.json"
OUTPUT = AUDIT / "observed_entries.csv"
MANIFEST = AUDIT / "evidence_manifest.json"

FIELDS = [
    "trade_id", "alert_id", "symbol", "direction",
    "opened_at_utc", "observed_at_utc",
    "observation_delay_seconds", "status_at_observation"
]

def atomic_write(path, write_content):
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
            write_content(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def validate_evidence():
    if not MANIFEST.exists():
        raise RuntimeError(
            "Evidence manifest missing. Observer stopped."
        )

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    if not OUTPUT.exists():
        raise RuntimeError(
            "Evidence CSV missing. Observer stopped."
        )

    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()

    if digest != manifest["sha256"]:
        raise RuntimeError(
            "Evidence checksum mismatch. Observer stopped."
        )

    with OUTPUT.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise RuntimeError("Evidence CSV schema mismatch")
        rows = list(reader)

    ids = [int(row["trade_id"]) for row in rows]

    if len(ids) != len(set(ids)):
        raise RuntimeError("Duplicate evidence IDs")

    if len(rows) != manifest["record_count"]:
        raise RuntimeError("Evidence record count mismatch")

    return rows


def write_manifest():
    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()

    with OUTPUT.open(newline="", encoding="utf-8") as f:
        count = sum(1 for _ in csv.DictReader(f))

    manifest = {
        "version": 1,
        "baseline_trade_id": 366,
        "record_count": count,
        "sha256": digest
    }

    atomic_write(
        MANIFEST,
        lambda f: json.dump(manifest, f, indent=2)
    )


def run():
    checkpoint = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
    if checkpoint.get("mode") != "READ_ONLY_OBSERVER":
        raise RuntimeError("Invalid observer checkpoint mode")

    last_id = int(checkpoint["last_processed_trade_id"])
    observed_at = datetime.now(timezone.utc)

    validate_evidence()

    existing = {}
    if OUTPUT.exists():
        with OUTPUT.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDS:
                raise RuntimeError("Unexpected evidence CSV schema")
            for row in reader:
                trade_id = int(row["trade_id"])
                if trade_id in existing:
                    raise RuntimeError("Duplicate trade ID in evidence CSV")
                existing[trade_id] = row

    with closing(sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True)) as conn:
        rows = conn.execute("""
            SELECT id, alert_id, symbol, direction, opened_at, status
            FROM paper_trades
            WHERE id > ?
            ORDER BY id
        """, (last_id,)).fetchall()

    added = 0
    for trade_id, alert_id, symbol, direction, opened_at, status in rows:
        if trade_id in existing:
            continue

        entry_time = datetime.fromtimestamp(opened_at, timezone.utc)
        existing[trade_id] = {
            "trade_id": trade_id,
            "alert_id": alert_id,
            "symbol": symbol,
            "direction": direction,
            "opened_at_utc": entry_time.isoformat(),
            "observed_at_utc": observed_at.isoformat(),
            "observation_delay_seconds": round(
                (observed_at - entry_time).total_seconds(), 3
            ),
            "status_at_observation": status,
        }
        added += 1

    if added:
        def write_csv(f):
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            for trade_id in sorted(existing):
                writer.writerow(existing[trade_id])

        atomic_write(OUTPUT, write_csv)
        write_manifest()

    if rows:
        checkpoint["last_processed_trade_id"] = rows[-1][0]

    checkpoint["last_checked_at_utc"] = observed_at.isoformat()

    atomic_write(
        CHECKPOINT,
        lambda f: json.dump(checkpoint, f, indent=2)
    )

    print(f"New observations: {added}")
    print(f"Checkpoint: {checkpoint['last_processed_trade_id']}")
    print(f"Total evidence records: {len(existing)}")
    print("Production database: READ ONLY")

from contextlib import contextmanager, closing
import msvcrt

@contextmanager
def observer_lock():
    lock_path = AUDIT / "observer.lock"

    with lock_path.open("a+b") as lock_file:
        lock_file.seek(0)

        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError(
                "Another execution observer may already be running"
            ) from exc

        try:
            yield
        finally:
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)

if __name__ == "__main__":
    with observer_lock():
        run()
