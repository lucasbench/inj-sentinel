import pytest

from stream_price_validator import validate_trade_reference


@pytest.fixture
def reference():
    return {
        "symbol": "KAS",
        "market_id": "kas-market",
        "integrity_status": "VALID",
        "best_bid": 0.03895,
        "best_ask": 0.03905,
        "observed_at": 1000,
    }


@pytest.mark.parametrize(
    "price,expected_allowed,expected_reason",
    [
        (0.039, True, "VALIDATED"),
        (0.048, False, "TRADE_PRICE_DEVIATION"),
    ],
)
def test_trade_price_decision(
    reference, price, expected_allowed, expected_reason
):
    result = validate_trade_reference(
        "KAS", "kas-market", price, reference,
        "HEALTHY", 1010, 2.0
    )
    assert result["allowed"] is expected_allowed
    assert result["reason"] == expected_reason


@pytest.mark.parametrize(
    "change,health,now,reason",
    [
        ({"reference": None}, "HEALTHY", 1010, "MISSING_REFERENCE"),
        ({}, "HEALTHY", 1100, "STALE_REFERENCE"),
        ({"symbol": "BTC"}, "HEALTHY", 1010, "SYMBOL_MISMATCH"),
        ({"market_id": "wrong"}, "HEALTHY", 1010, "MARKET_ID_MISMATCH"),
        ({"integrity_status": "SUSPICIOUS"}, "HEALTHY", 1010, "INVALID_REFERENCE"),
        ({}, "STALE", 1010, "UNHEALTHY_MARKET"),
    ],
)
def test_fail_closed(reference, change, health, now, reason):
    selected = (
        None if "reference" in change
        else {**reference, **change}
    )
    result = validate_trade_reference(
        "KAS", "kas-market", 0.039, selected,
        health, now, 2.0
    )
    assert result == {"allowed": False, "reason": reason}


def test_health_classifier_exception_fails_closed(tmp_path):
    import sqlite3
    from stream_price_validator import validate_streamed_trade_price

    db_path = tmp_path / "health_failure.db"

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE position_price_integrity (
                market_id TEXT, symbol TEXT, best_bid REAL,
                best_ask REAL, integrity_status TEXT, observed_at REAL
            )
        """)
        conn.execute("""
            CREATE TABLE position_market_health (
                market_id TEXT, symbol TEXT, last_success_at REAL,
                consecutive_failures INTEGER, health_status TEXT
            )
        """)
        conn.execute(
            "INSERT INTO position_price_integrity VALUES (?, ?, ?, ?, ?, ?)",
            ("market-1", "KAS", 0.0389, 0.0391, "VALID", 1000.0),
        )
        conn.execute(
            "INSERT INTO position_market_health VALUES (?, ?, ?, ?, ?)",
            ("market-1", "KAS", 1000.0, 0, "HEALTHY"),
        )

    def broken_classifier(**kwargs):
        raise RuntimeError("Simulated classifier failure")

    result = validate_streamed_trade_price(
        symbol="KAS",
        market_id="market-1",
        trade_price=0.039,
        db_path=db_path,
        now=1010.0,
        health_classifier=broken_classifier,
        max_deviation_pct=5.0,
    )

    assert result["allowed"] is False
    assert result["reason"] == "HEALTH_CLASSIFIER_FAILURE"
