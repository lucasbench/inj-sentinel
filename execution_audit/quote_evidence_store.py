import hashlib
import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


OUTPUT = Path(__file__).resolve().parent / "quote_observations"


def save_observation(observation):
    if not isinstance(observation, dict):
        raise TypeError("Observation must be a dictionary")

    if observation.get("mode") != "READ_ONLY_POST_ENTRY_OBSERVATION":
        raise ValueError("Invalid observation mode")

    trade_id = observation.get("trade_id")

    if type(trade_id) is not int or trade_id <= 0:
        raise ValueError("Invalid trade ID")

    OUTPUT.mkdir(parents=True, exist_ok=True)

    observation_id = uuid.uuid4().hex
    saved_at = datetime.now(timezone.utc).isoformat()

    payload = {
        "schema_version": 1,
        "observation_id": observation_id,
        "saved_at_utc": saved_at,
        "observation": observation,
    }

    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"),
        allow_nan=False
    ).encode("utf-8")

    digest = hashlib.sha256(canonical).hexdigest()

    record = {
        **payload,
        "sha256": digest,
    }

    destination = OUTPUT / f"trade_{trade_id}_{observation_id}.json"

    fd, temporary = tempfile.mkstemp(
        prefix=".quote_", suffix=".tmp", dir=OUTPUT
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(record, file, indent=2, allow_nan=False)
            file.flush()
            os.fsync(file.fileno())

        os.link(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

    return destination
