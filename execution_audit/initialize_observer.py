import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

root = Path(__file__).resolve().parents[1]
db_path = root / "sentinel_history.db"
checkpoint_path = Path(__file__).resolve().parent / "observer_checkpoint.json"

if checkpoint_path.exists():
    raise SystemExit(
        "Checkpoint already exists. Refusing to overwrite: "
        + str(checkpoint_path)
    )

with sqlite3.connect(
    f"{db_path.as_uri()}?mode=ro",
    uri=True
) as conn:
    latest_id = conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM paper_trades"
    ).fetchone()[0]

checkpoint = {
    "version": 1,
    "last_processed_trade_id": latest_id,
    "initialized_at_utc": datetime.now(timezone.utc).isoformat(),
    "mode": "READ_ONLY_OBSERVER"
}

with checkpoint_path.open("x", encoding="utf-8") as file:
    json.dump(checkpoint, file, indent=2)

print("SENTINEL EXECUTION OBSERVER CHECKPOINT")
print("=" * 55)
print(f"Starting after trade ID: {latest_id}")
print(f"Checkpoint: {checkpoint_path}")
print("Production database: READ ONLY")
print("Trading engine: UNCHANGED")
