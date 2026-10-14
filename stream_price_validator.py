import sqlite3
from pathlib import Path
import math


def validate_trade_reference(
    symbol,
    market_id,
    trade_price,
    reference,
    health_status,
    now,
    max_deviation_pct,
    max_reference_age_seconds=45,
):
    """Fail-closed validation for streamed TRADE execution prices."""

    def reject(reason):
        return {"allowed": False, "reason": reason}

    if not reference:
        return reject("MISSING_REFERENCE")

    if reference.get("symbol") != symbol:
        return reject("SYMBOL_MISMATCH")

    if reference.get("market_id") != market_id:
        return reject("MARKET_ID_MISMATCH")

    if health_status != "HEALTHY":
        return reject("UNHEALTHY_MARKET")

    if reference.get("integrity_status") != "VALID":
        return reject("INVALID_REFERENCE")

    try:
        observed_at = float(reference["observed_at"])
        trade_price = float(trade_price)
        best_bid = float(reference["best_bid"])
        best_ask = float(reference["best_ask"])
        max_deviation_pct = float(max_deviation_pct)
        now = float(now)
    except (TypeError, ValueError, KeyError, OverflowError):
        return reject("INVALID_PRICE_DATA")

    values = (
        observed_at, trade_price, best_bid,
        best_ask, max_deviation_pct, now
    )

    if not all(math.isfinite(value) for value in values):
        return reject("NONFINITE_PRICE_DATA")

    if trade_price <= 0 or best_bid <= 0 or best_ask <= 0:
        return reject("NONPOSITIVE_PRICE")

    if best_bid > best_ask:
        return reject("CROSSED_BOOK")

    if max_deviation_pct < 0:
        return reject("INVALID_TOLERANCE")

    age = now - observed_at

    if age < 0 or age > max_reference_age_seconds:
        return reject("STALE_REFERENCE")

    mid_price = (best_bid + best_ask) / 2

    deviation_pct = abs(trade_price - mid_price) / mid_price * 100

    if deviation_pct > max_deviation_pct:
        return reject("TRADE_PRICE_DEVIATION")

    return {
        "allowed": True,
        "reason": "VALIDATED",
        "deviation_pct": deviation_pct,
    }

def load_trade_reference(db_path, market_id):
    """Read the latest stored market health and integrity reference."""
    import sqlite3

    from contextlib import closing

    with closing(sqlite3.connect(
        Path(db_path).resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=5,
    )) as conn:
        conn.row_factory = sqlite3.Row

        integrity = conn.execute(
            """
            SELECT market_id, symbol, best_bid, best_ask,
                   integrity_status, observed_at
            FROM position_price_integrity
            WHERE market_id = ?
            """,
            (market_id,),
        ).fetchone()

        health = conn.execute(
            """
            SELECT market_id, symbol, last_success_at,
                   consecutive_failures, health_status
            FROM position_market_health
            WHERE market_id = ?
            """,
            (market_id,),
        ).fetchone()

    return (
        dict(integrity) if integrity else None,
        dict(health) if health else None,
    )

def validate_streamed_trade_price(
    symbol,
    market_id,
    trade_price,
    db_path,
    now,
    health_classifier,
    max_deviation_pct,
):
    """Validate a TRADE price using existing MARK health and integrity records."""

    try:
        reference, health = load_trade_reference(db_path, market_id)
    except (OSError, sqlite3.Error, ValueError) as exc:
        return {
            "allowed": False,
            "reason": "REFERENCE_READ_FAILURE",
            "error": str(exc),
        }

    if not reference or not health:
        return {"allowed": False, "reason": "MISSING_MARKET_DATA"}

    if health.get("symbol") != symbol:
        return {"allowed": False, "reason": "HEALTH_SYMBOL_MISMATCH"}

    if health.get("market_id") != market_id:
        return {"allowed": False, "reason": "HEALTH_MARKET_MISMATCH"}

    try:
        integrity_time = float(reference["observed_at"])
        health_time = float(health["last_success_at"])
        current_time = float(now)

        if not all(math.isfinite(v) for v in (
            integrity_time, health_time, current_time
        )):
            return {"allowed": False, "reason": "INVALID_REFERENCE_TIME"}

        if (
            integrity_time > current_time
            or health_time > current_time
            or abs(integrity_time - health_time) > 45
        ):
            return {"allowed": False, "reason": "REFERENCE_TIME_MISMATCH"}

    except (TypeError, ValueError, KeyError, OverflowError):
        return {"allowed": False, "reason": "INVALID_REFERENCE_TIME"}

    try:
        health_status = health_classifier(
            last_success_at=health["last_success_at"],
            consecutive_failures=health["consecutive_failures"],
            now=now,
        )
    except Exception:
        return {"allowed": False, "reason": "HEALTH_CLASSIFIER_FAILURE"}

    return validate_trade_reference(
        symbol=symbol,
        market_id=market_id,
        trade_price=trade_price,
        reference=reference,
        health_status=health_status,
        now=now,
        max_deviation_pct=max_deviation_pct,
    )
