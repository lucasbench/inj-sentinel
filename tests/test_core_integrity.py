"""
Behavioural regression tests for the core-integrity fixes:

  1. window clock survives database errors and reports its own heartbeat
  2. candle-based exits use only validated (gated) prices
  3. the MARK execution gate uses the persisted health status
  4. positions are tracked by their own market_id
  5. forward-evaluation MARK fallback reads the correct moment

The Injective SDK is stubbed so these run on any platform
without network access. Every test uses a temporary database.
"""

import asyncio
import sqlite3
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _stub_injective_sdk():
    """Minimal stand-ins so sentinel_scanner can be imported."""

    if "injective_quants" not in sys.modules:
        quants = types.ModuleType("injective_quants")
        quants.ChainStreamClient = object
        quants.chain_stream_pb = types.SimpleNamespace(
            TradesFilter=lambda **kwargs: kwargs
        )
        chain_stream = types.ModuleType(
            "injective_quants.chain_stream"
        )
        chain_stream.ChainStreamClient = object
        sys.modules["injective_quants"] = quants
        sys.modules["injective_quants.chain_stream"] = chain_stream

    if "pyinjective" not in sys.modules:
        pyinjective = types.ModuleType("pyinjective")
        core = types.ModuleType("pyinjective.core")
        network = types.ModuleType("pyinjective.core.network")
        network.Network = object
        client = types.ModuleType("pyinjective.async_client_v2")
        client.AsyncClient = object
        sys.modules["pyinjective"] = pyinjective
        sys.modules["pyinjective.core"] = core
        sys.modules["pyinjective.core.network"] = network
        sys.modules["pyinjective.async_client_v2"] = client


@pytest.fixture
def sentinel(tmp_path, monkeypatch):
    """Import Sentinel modules pointed at a temporary database."""

    monkeypatch.chdir(tmp_path)
    _stub_injective_sdk()

    import alert_engine
    import anomaly_engine
    import decision_engine
    import paper_engine
    import paper_trading
    import sentinel_scanner

    db = tmp_path / "sentinel_history.db"

    for module in (
        alert_engine,
        anomaly_engine,
        decision_engine,
        paper_engine,
        paper_trading,
    ):
        monkeypatch.setattr(module, "DB_FILE", str(db))

    monkeypatch.setattr(sentinel_scanner, "DB_FILE", db)
    monkeypatch.setattr(
        paper_trading, "_market_id_migration_done", False,
        raising=False,
    )

    sentinel_scanner.initialize_database()
    sentinel_scanner.migrate_database()
    paper_engine.initialize_paper_tables()
    paper_trading.initialize_paper_trading_tables()
    sentinel_scanner.initialize_position_market_health()
    sentinel_scanner.initialize_position_price_integrity()

    monkeypatch.setattr(
        sentinel_scanner, "MARKETS", {"BTC": "btc-market"}
    )
    monkeypatch.setattr(
        sentinel_scanner, "MARKET_BY_ID", {"btc-market": "BTC"}
    )
    sentinel_scanner.database_windows.clear()

    return types.SimpleNamespace(
        db=db,
        scanner=sentinel_scanner,
        paper_trading=paper_trading,
        paper_engine=paper_engine,
    )


def _create_watchlist(conn, market_id, symbol, price, updated_at):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS live_watchlist (
            market_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            ticker TEXT,
            source TEXT NOT NULL,
            mark_price REAL,
            updated_at INTEGER NOT NULL
        )
    """)
    conn.execute(
        "INSERT OR REPLACE INTO live_watchlist VALUES (?, ?, ?, ?, ?, ?)",
        (market_id, symbol, f"{symbol}/USDC PERP", "CORE", price, updated_at),
    )


def _insert_open_trade(conn, symbol, market_id, opened_at, direction="LONG"):
    conn.execute("""
        INSERT INTO paper_trades (
            alert_id, symbol, market_id, direction, opened_at,
            entry_price, stop_price, target_price, quantity,
            position_notional, risk_amount, risk_pct,
            risk_reward_ratio, status
        )
        VALUES (?, ?, ?, ?, ?, 100, 99, 102, 1, 100, 1, 1, 2, 'OPEN')
    """, (
        int(opened_at), symbol, market_id, direction, opened_at,
    ))


# ----------------------------------------------------------
# 1. WINDOW CLOCK RESILIENCE
# ----------------------------------------------------------

def test_window_save_failure_for_one_market_does_not_stop_others(
    sentinel, monkeypatch
):
    scanner = sentinel.scanner
    monkeypatch.setattr(
        scanner, "MARKETS", {"BTC": "btc-market", "ETH": "eth-market"}
    )

    def broken_empty_save(symbol, window_start):
        if symbol == "BTC":
            raise sqlite3.OperationalError("database is locked")
        return original(symbol, window_start)

    original = scanner.save_empty_market_window
    monkeypatch.setattr(
        scanner, "save_empty_market_window", broken_empty_save
    )

    failures = scanner.persist_completed_windows(1_800_000_000)

    assert failures == 1

    with sqlite3.connect(sentinel.db) as conn:
        saved = conn.execute(
            "SELECT symbol FROM market_windows"
        ).fetchall()

    assert saved == [("ETH",)]


def test_supervisor_restarts_crashed_task(sentinel, monkeypatch):
    scanner = sentinel.scanner
    runs = []

    async def flaky():
        runs.append(1)
        if len(runs) < 3:
            raise RuntimeError("boom")
        raise asyncio.CancelledError

    async def run():
        with pytest.raises(asyncio.CancelledError):
            await scanner.supervise_task(
                "test_task", flaky, restart_delay=0
            )

    asyncio.run(run())

    assert len(runs) == 3

    with sqlite3.connect(sentinel.db) as conn:
        status = conn.execute(
            "SELECT status FROM system_health WHERE component = ?",
            ("test_task",),
        ).fetchone()

    assert status == ("RESTARTING",)


# ----------------------------------------------------------
# 2. CANDLE EXITS USE VALIDATED PRICES ONLY
# ----------------------------------------------------------

def _trade(timestamp, price, validated):
    return {
        "timestamp": timestamp,
        "base_trade_id": f"{timestamp}-{price}",
        "price": price,
        "quantity": 1.0,
        "is_buy": True,
        "is_long": True,
        "liquidation": False,
        "price_validated": validated,
    }


def test_bad_unvalidated_print_cannot_close_position_via_candle(sentinel):
    scanner = sentinel.scanner
    window = 1_800_000_000
    opened_at = window - 10

    with sqlite3.connect(sentinel.db) as conn:
        _insert_open_trade(conn, "BTC", "btc-market", opened_at)

    # Validated trades stay inside 99..102.
    # One rejected print at 50 would hit the 99 stop.
    scanner.save_market_window("BTC", window, [
        _trade(window + 1, 100.0, True),
        _trade(window + 2, 50.0, False),
        _trade(window + 3, 100.5, True),
    ])

    with sqlite3.connect(sentinel.db) as conn:
        row = conn.execute("""
            SELECT low_price, validated_low_price,
                   validated_high_price, validated_trade_count
            FROM market_windows
        """).fetchone()

    assert row == (50.0, 100.0, 100.5, 2)

    result = sentinel.paper_trading.update_open_paper_trades()

    assert result["trades_closed"] == 0


def test_validated_stop_still_closes_position_via_candle(sentinel):
    scanner = sentinel.scanner
    window = 1_800_000_000

    with sqlite3.connect(sentinel.db) as conn:
        _insert_open_trade(conn, "BTC", "btc-market", window - 10)

    scanner.save_market_window("BTC", window, [
        _trade(window + 1, 100.0, True),
        _trade(window + 2, 98.5, True),
    ])

    result = sentinel.paper_trading.update_open_paper_trades()

    assert result["trades_closed"] == 1
    assert result["closed_trades"][0]["exit_reason"] == "STOP_LOSS"


# ----------------------------------------------------------
# 3. HEALTH GATE USES PERSISTED STATUS
# ----------------------------------------------------------

def test_mark_success_returns_persisted_health(sentinel):
    scanner = sentinel.scanner
    now = int(time.time())

    result = scanner.record_position_mark_success(
        symbol="BTC",
        market_id="btc-market",
        mark_price=100.0,
        observed_at=now,
    )

    assert result is not None
    assert result["new_status"] == "HEALTHY"

    with sqlite3.connect(sentinel.db) as conn:
        stored = conn.execute(
            "SELECT health_status FROM position_market_health"
        ).fetchone()

    assert stored == ("HEALTHY",)


def test_gate_no_longer_uses_synthetic_health():
    source = (ROOT / "sentinel_scanner.py").read_text(encoding="utf-8")

    assert "consecutive_failures=0,\n                        now=price_time" not in source
    assert 'health_result["new_status"]' in source


# ----------------------------------------------------------
# 4. POSITIONS TRACKED BY THEIR OWN MARKET_ID
# ----------------------------------------------------------

def test_unpromoted_position_market_is_monitored(sentinel):
    scanner = sentinel.scanner

    with sqlite3.connect(sentinel.db) as conn:
        # No market_promotions row for BTC at all.
        _insert_open_trade(conn, "BTC", "btc-market", 1_800_000_000)

    assert scanner.load_open_position_market_ids() == {
        "BTC": "btc-market"
    }
    assert [
        market["market_id"]
        for market in scanner.load_open_position_markets()
    ] == ["btc-market"]


def test_open_trade_records_market_id(sentinel, monkeypatch):
    now = int(time.time())

    # The entry order-book gate is covered by
    # test_paper_trading_entry_and_exit.py.
    monkeypatch.setattr(
        sentinel.paper_trading,
        "PAPER_ENTRY_REQUIRE_BOOK_INTEGRITY",
        False,
    )

    with sqlite3.connect(sentinel.db) as conn:
        _create_watchlist(conn, "btc-market", "BTC", 100.0, now)

    result = sentinel.paper_trading.open_paper_trade(
        alert_id=42,
        symbol="BTC",
        direction="LONG",
        proposal={
            "entry_price": 100.0,
            "stop_price": 99.0,
            "target_price": 102.0,
            "quantity": 1.0,
            "position_notional": 100.0,
            "risk_amount": 1.0,
            "risk_pct": 1.0,
            "risk_reward_ratio": 2.0,
        },
    )

    assert result["opened"] is True

    with sqlite3.connect(sentinel.db) as conn:
        market_id = conn.execute(
            "SELECT market_id FROM paper_trades WHERE alert_id = 42"
        ).fetchone()[0]

    assert market_id == "btc-market"


def test_existing_open_trades_are_backfilled(sentinel, monkeypatch):
    paper_trading = sentinel.paper_trading
    now = int(time.time())

    with sqlite3.connect(sentinel.db) as conn:
        _create_watchlist(conn, "sol-market", "SOL", 150.0, now)
        _insert_open_trade(conn, "SOL", None, now - 60)
        _insert_open_trade(conn, "ETH", None, now - 30)
        conn.execute("""
            UPDATE paper_trades SET status = 'CLOSED'
            WHERE symbol = 'ETH'
        """)

    monkeypatch.setattr(
        paper_trading, "_market_id_migration_done", False
    )
    paper_trading.initialize_paper_trading_tables()

    with sqlite3.connect(sentinel.db) as conn:
        rows = dict(conn.execute(
            "SELECT symbol, market_id FROM paper_trades"
        ).fetchall())

    # Open trade filled; closed history untouched.
    assert rows == {"SOL": "sol-market", "ETH": None}


# ----------------------------------------------------------
# 5. FORWARD EVALUATION FALLBACK TIMING
# ----------------------------------------------------------

def test_mark_fallback_measures_after_reference_time(sentinel):
    paper_engine = sentinel.paper_engine
    event_window = 1_800_000_000
    reference_time = event_window + 300

    with sqlite3.connect(sentinel.db) as conn:
        # Price at the reference time (must NOT be used for 5m)
        conn.execute(
            "INSERT INTO market_price_observations "
            "(symbol, observed_at, price, price_source) "
            "VALUES ('BTC', ?, 100.0, 'MARK')",
            (reference_time + 5,),
        )
        # Price 5 minutes after the reference (correct 5m outcome)
        conn.execute(
            "INSERT INTO market_price_observations "
            "(symbol, observed_at, price, price_source) "
            "VALUES ('BTC', ?, 103.0, 'MARK')",
            (reference_time + 300 + 5,),
        )

        price = paper_engine.find_future_price(
            conn, "BTC", event_window, 5
        )

    assert price == 103.0


def test_expired_events_are_not_requeried(sentinel, monkeypatch):
    paper_engine = sentinel.paper_engine
    now = int(time.time())

    paper_engine.record_event(
        "OLD", now - 86_400, 100.0, 60, 2.0, 2.0, 2.0
    )
    paper_engine.record_event(
        "NEW", now - 600, 100.0, 60, 2.0, 2.0, 2.0
    )

    looked_up = []

    def spy(conn, symbol, event_window, minutes):
        looked_up.append(symbol)
        return None

    monkeypatch.setattr(paper_engine, "find_future_price", spy)
    paper_engine.update_event_outcomes()

    assert "OLD" not in looked_up
    assert "NEW" in looked_up
