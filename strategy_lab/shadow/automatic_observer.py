import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHADOW = Path(__file__).resolve().parent
DB = ROOT / "sentinel_history.db"
CHECKPOINT = SHADOW / "checkpoint.json"
OBSERVATIONS = SHADOW / "observations"


def open_readonly_database():
    """Open Sentinel production SQLite without write permissions."""
    connection = sqlite3.connect(
        DB.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=5,
    )
    connection.execute("PRAGMA query_only = ON")
    return connection


def fetch_new_alerts(connection, last_processed_id, batch_size=100):
    """Fetch alerts after the checkpoint without modifying production."""
    if not isinstance(last_processed_id, int) or last_processed_id < 0:
        raise ValueError("Invalid checkpoint alert ID")

    if not isinstance(batch_size, int) or not 1 <= batch_size <= 1000:
        raise ValueError("Batch size must be between 1 and 1000")

    cursor = connection.execute(
        """
        SELECT
            id, symbol, window_start, created_at,
            direction, confidence, anomaly_score,
            reference_price, trade_ratio, notional_ratio,
            range_ratio, buy_pct, price_change_pct, status
        FROM alerts
        WHERE id > ?
        ORDER BY id ASC
        LIMIT ?
        """,
        (last_processed_id, batch_size),
    )

    columns = [description[0] for description in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def validate_existing_observation(path, expected_alert_id):
    """Validate existing evidence before considering checkpoint advancement."""
    import json

    path = Path(path)

    if not path.is_file():
        raise FileNotFoundError(f"Observation missing: {path}")

    with path.open("r", encoding="utf-8-sig") as file:
        observation = json.load(file)

    if observation.get("schema_version") != 1:
        raise ValueError("Unsupported observation schema")

    if observation.get("mode") != "SHADOW_ONLY":
        raise ValueError("Invalid observation mode")

    alert = observation.get("alert")
    if not isinstance(alert, dict):
        raise ValueError("Missing alert evidence")

    if type(alert.get("id")) is not int or alert["id"] != expected_alert_id:
        raise ValueError("Observation alert ID mismatch")

    candidate = observation.get("candidate")
    if not isinstance(candidate, dict) or candidate.get("research_only") is not True:
        raise ValueError("Invalid research-only candidate")

    return observation


def save_observation_exclusive(path, observation):
    """Atomically publish observation without replacing existing evidence."""
    import json
    import os
    import tempfile

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = (
        json.dumps(observation, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")

    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )

    try:
        with os.fdopen(fd, "wb") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())

        # Atomic, no-overwrite publication on supported filesystems.
        os.link(temp_name, path)

    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def load_checkpoint(path=CHECKPOINT):
    """Load and validate the Shadow Mode checkpoint without modifying it."""
    import json

    checkpoint = json.loads(
        Path(path).read_text(encoding="utf-8-sig")
    )

    if checkpoint.get("schema_version") != 1:
        raise ValueError("Unsupported checkpoint schema")

    if checkpoint.get("mode") != "SHADOW_ONLY":
        raise ValueError("Invalid checkpoint mode")

    if checkpoint.get("production_database_access") != "READ_ONLY":
        raise ValueError("Production database must remain read-only")

    if checkpoint.get("trading_enabled") is not False:
        raise ValueError("Trading must remain disabled")

    baseline = checkpoint.get("baseline_alert_id")
    last_id = checkpoint.get("last_processed_alert_id")

    if type(baseline) is not int or baseline < 0:
        raise ValueError("Invalid baseline alert ID")

    if type(last_id) is not int or last_id < baseline:
        raise ValueError("Invalid last processed alert ID")

    return checkpoint


def save_checkpoint_atomic(path, checkpoint):
    """Atomically replace a validated checkpoint on the same filesystem."""
    import json
    import os
    import tempfile

    path = Path(path)

    # Validate the proposed checkpoint before writing anything.
    if checkpoint.get("schema_version") != 1:
        raise ValueError("Unsupported checkpoint schema")
    if checkpoint.get("mode") != "SHADOW_ONLY":
        raise ValueError("Invalid checkpoint mode")
    if checkpoint.get("production_database_access") != "READ_ONLY":
        raise ValueError("Production database must remain read-only")
    if checkpoint.get("trading_enabled") is not False:
        raise ValueError("Trading must remain disabled")

    baseline = checkpoint.get("baseline_alert_id")
    last_id = checkpoint.get("last_processed_alert_id")
    if type(baseline) is not int or baseline < 0:
        raise ValueError("Invalid baseline alert ID")
    if type(last_id) is not int or last_id < baseline:
        raise ValueError("Invalid last processed alert ID")

    # The existing checkpoint must also be valid.
    previous = load_checkpoint(path)
    if checkpoint["baseline_alert_id"] != previous["baseline_alert_id"]:
        raise ValueError("Baseline cannot change")
    if last_id < previous["last_processed_alert_id"]:
        raise ValueError("Checkpoint cannot move backward")

    payload = (
        json.dumps(checkpoint, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")

    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )

    try:
        with os.fdopen(fd, "wb") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)




def verify_observation_range(
    connection,
    observations_dir,
    current_id,
    target_id,
):
    """Verify saved evidence for every actual database alert in a range."""
    if type(current_id) is not int or current_id < 0:
        raise ValueError("Invalid current alert ID")
    if type(target_id) is not int or target_id <= current_id:
        raise ValueError("Invalid target alert ID")

    cursor = connection.execute(
        """
        SELECT
            id, symbol, window_start, created_at,
            direction, confidence, anomaly_score,
            reference_price, trade_ratio, notional_ratio,
            range_ratio, buy_pct, price_change_pct, status
        FROM alerts
        WHERE id > ? AND id <= ?
        ORDER BY id ASC
        """,
        (current_id, target_id),
    )

    columns = [column[0] for column in cursor.description]
    alerts = [dict(zip(columns, row)) for row in cursor.fetchall()]

    if not alerts or alerts[-1]["id"] != target_id:
        raise ValueError("Target must be an existing database alert")

    for alert in alerts:
        alert_id = alert["id"]
        path = Path(observations_dir) / ("alert_%d.json" % alert_id)
        observation = validate_existing_observation(path, alert_id)

        if observation["alert"] != alert:
            raise ValueError(
                "Observation differs from production alert %d" % alert_id
            )

    return [alert["id"] for alert in alerts]


class ShadowObserverLock:
    """Exclusive Windows lock for a single Shadow Mode observer process."""

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else SHADOW / "observer.lock"
        self.file = None
        self.acquired = False

    def __enter__(self):
        import msvcrt

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = open(self.path, "a+b")

        try:
            self.file.seek(0)
            if not self.file.read(1):
                self.file.seek(0)
                self.file.write(b"0")
                self.file.flush()

            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            self.acquired = True
        except BaseException:
            self.acquired = False
            self.file.close()
            self.file = None
            raise

        return self

    def __exit__(self, exc_type, exc_value, traceback):
        import msvcrt

        try:
            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.acquired = False
            self.file.close()
            self.file = None




def advance_checkpoint_under_lock(
    target_alert_id,
    checkpoint_path,
    observations_dir,
    connection,
    lock,
):
    """Advance verified evidence while the caller holds the observer lock."""
    from datetime import datetime, timezone

    if (not isinstance(lock, ShadowObserverLock) or lock.file is None or not lock.acquired):
        raise RuntimeError("An active Shadow Mode lock is required")

    checkpoint = load_checkpoint(checkpoint_path)
    current_id = checkpoint["last_processed_alert_id"]

    if type(target_alert_id) is not int or target_alert_id <= current_id:
        raise ValueError("Target must be greater than current checkpoint")

    verified_ids = verify_observation_range(
        connection,
        observations_dir,
        current_id,
        target_alert_id,
    )

    updated = dict(checkpoint)
    updated["last_processed_alert_id"] = target_alert_id
    updated["checkpoint_saved_at_utc"] = (
        datetime.now(timezone.utc).isoformat()
    )

    save_checkpoint_atomic(checkpoint_path, updated)
    return verified_ids


def fetch_v1_trade_for_alert(connection, alert_id):
    """Retrieve the V1 paper trade linked to an alert, without modifying it."""
    if type(alert_id) is not int or alert_id < 0:
        raise ValueError("Invalid alert ID")

    rows = connection.execute(
        """
        SELECT id, alert_id, opened_at, direction, status
        FROM paper_trades
        WHERE alert_id = ?
        ORDER BY id ASC
        LIMIT 2
        """,
        (alert_id,),
    ).fetchall()

    if len(rows) > 1:
        raise ValueError(
            "Multiple V1 paper trades found for alert %d" % alert_id
        )

    if not rows:
        return None

    trade_id, linked_alert_id, opened_at, direction, status = rows[0]

    if linked_alert_id != alert_id:
        raise ValueError("Paper trade alert relationship mismatch")

    return {
        "id": trade_id,
        "opened_at": opened_at,
        "direction": direction,
        "status": status,
    }


def build_shadow_observation(alert, v1_trade=None):
    """Build research-only evidence without placing or modifying trades."""
    from datetime import datetime, timezone

    if not isinstance(alert, dict):
        raise ValueError("Alert must be a dictionary")

    alert_id = alert.get("id")
    if type(alert_id) is not int or alert_id < 0:
        raise ValueError("Invalid alert ID")

    if v1_trade is not None and not isinstance(v1_trade, dict):
        raise ValueError("Invalid V1 trade snapshot")

    return {
        "schema_version": 1,
        "mode": "SHADOW_ONLY",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "alert": dict(alert),
        "candidate": {
            "rule_id": "not_evaluated",
            "decision": "NOT_EVALUATED",
            "research_only": True,
        },
        "v1_trade_at_observation": (
            dict(v1_trade) if v1_trade is not None else None
        ),
        "limitations": [
            "Candidate has not been evaluated",
            "Alert observation may occur after V1 decision",
            "V1 trade status reflects database state at observation time",
            "Missing trade does not establish rejection reason",
            "No independent hypothetical position was opened",
        ],
    }


def collect_shadow_batch(
    batch_size=10,
    checkpoint_path=CHECKPOINT,
    observations_dir=OBSERVATIONS,
    lock_path=None,
):
    """Collect one research-only batch with verified checkpoint advancement."""
    if type(batch_size) is not int or not 1 <= batch_size <= 100:
        raise ValueError("Batch size must be between 1 and 100")

    observations_dir = Path(observations_dir)
    checkpoint_path = Path(checkpoint_path)

    with ShadowObserverLock(lock_path) as lock:
        checkpoint = load_checkpoint(checkpoint_path)
        starting_id = checkpoint["last_processed_alert_id"]

        with closing(open_readonly_database()) as connection:
            alerts = fetch_new_alerts(
                connection,
                starting_id,
                batch_size=batch_size,
            )

            for alert in alerts:
                alert_id = alert["id"]
                path = observations_dir / ("alert_%d.json" % alert_id)

                if path.exists():
                    existing = validate_existing_observation(path, alert_id)
                    if existing["alert"] != alert:
                        raise ValueError(
                            "Existing observation differs from source alert %d"
                            % alert_id
                        )
                    continue

                trade = fetch_v1_trade_for_alert(connection, alert_id)
                observation = build_shadow_observation(alert, trade)

                try:
                    save_observation_exclusive(path, observation)
                except FileExistsError:
                    existing = validate_existing_observation(path, alert_id)
                    if existing["alert"] != alert:
                        raise ValueError(
                            "Concurrent observation mismatch for alert %d"
                            % alert_id
                        )

            if alerts:
                final_id = alerts[-1]["id"]

                advance_checkpoint_under_lock(
                    final_id,
                    checkpoint_path,
                    observations_dir,
                    connection,
                    lock,
                )
            else:
                final_id = starting_id

    return {
        "starting_alert_id": starting_id,
        "ending_alert_id": final_id,
        "alerts_in_batch": len(alerts),
        "mode": "SHADOW_ONLY",
    }
