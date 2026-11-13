import ast
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import paper_trading


MARKET = "market-A"


@pytest.fixture
def paper_db(tmp_path, monkeypatch):
    db = tmp_path / "paper_test.db"
    monkeypatch.setattr(paper_trading, "DB_FILE", db)
    paper_trading.initialize_paper_trading_tables()

    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE live_watchlist (
                symbol TEXT,
                market_id TEXT,
                mark_price REAL,
                updated_at INTEGER
            );

            CREATE TABLE position_price_integrity (
                market_id TEXT PRIMARY KEY,
                symbol TEXT,
                integrity_status TEXT,
                spread_pct REAL,
                observed_at INTEGER
            );
        """)
    return db


def seed_market(db, *, status="VALID", spread=0.1, integrity_age=5):
    now = int(time.time())
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO live_watchlist VALUES (?, ?, ?, ?)",
            ("TEST", MARKET, 10.0, now),
        )
        if status is not None:
            conn.execute(
                "INSERT INTO position_price_integrity VALUES (?, ?, ?, ?, ?)",
                (MARKET, "TEST", status, spread, now - integrity_age),
            )


def open_trade(alert_id=1, direction="LONG"):
    return paper_trading.open_paper_trade(
        alert_id=alert_id,
        symbol="TEST",
        direction=direction,
        proposal={
            "entry_price": 10.0,
            "stop_price": 9.9,
            "target_price": 10.2,
            "quantity": 1.0,
            "position_notional": 10.0,
            "risk_amount": 0.1,
            "risk_pct": 1.0,
            "risk_reward_ratio": 2.0,
        },
    )


def test_entry_allowed_with_fresh_valid_tight_book(paper_db):
    seed_market(paper_db)
    assert open_trade()["opened"] is True


@pytest.mark.parametrize(
    "kwargs, reason",
    [
        ({"status": None}, "entry book integrity unavailable"),
        ({"status": "INVALID", "spread": None}, "entry book integrity not valid"),
        ({"status": "SUSPICIOUS"}, "entry book integrity not valid"),
        ({"integrity_age": 600}, "entry book integrity stale"),
        ({"spread": 0.9}, "entry spread too wide"),
    ],
)
def test_entry_blocked_without_usable_book(paper_db, kwargs, reason):
    seed_market(paper_db, **kwargs)
    result = open_trade()
    assert result["opened"] is False
    assert result["reason"] == reason


def test_entry_blocked_when_integrity_table_missing(tmp_path, monkeypatch):
    db = tmp_path / "no_integrity.db"
    monkeypatch.setattr(paper_trading, "DB_FILE", db)
    paper_trading.initialize_paper_trading_tables()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE live_watchlist (symbol, market_id, mark_price, updated_at)"
        )
        conn.execute(
            "INSERT INTO live_watchlist VALUES ('TEST', ?, 10.0, ?)",
            (MARKET, int(time.time())),
        )
    result = open_trade()
    assert result == {
        "opened": False,
        "reason": "entry book integrity unavailable",
    }


@pytest.mark.parametrize(
    "direction, trigger, expected_exit",
    [
        ("LONG", 9.95, None),     # inside the range: stays open
        ("LONG", 9.0, 9.0),       # gapped far below stop: fill at trigger
        ("SHORT", 11.0, 11.0),    # gapped far above stop: fill at trigger
    ],
)
def test_stop_fill_uses_worse_of_stop_and_trigger(
    paper_db, direction, trigger, expected_exit
):
    seed_market(paper_db)
    trade = open_trade(direction=direction)
    assert trade["opened"] is True

    result = paper_trading.update_paper_positions_from_price(
        symbol="TEST",
        current_price=trigger,
        price_source="MARK",
        price_updated_at=int(time.time()) + 1,
        market_id=MARKET,
    )

    if expected_exit is None:
        assert result["closed"] == 0
        return

    closed = result["closed_trades"][0]
    assert closed["exit_reason"] == "MARK_STOP_LOSS"
    assert closed["exit_price"] == pytest.approx(expected_exit)
    assert closed["pnl_pct"] == pytest.approx(-10.0)


def test_take_profit_fills_at_target_not_trigger(paper_db):
    seed_market(paper_db)
    open_trade(direction="LONG")

    result = paper_trading.update_paper_positions_from_price(
        symbol="TEST",
        current_price=12.0,
        price_source="TRADE",
        price_updated_at=int(time.time()) + 1,
        market_id=MARKET,
    )

    closed = result["closed_trades"][0]
    assert closed["exit_reason"] == "TRADE_TAKE_PROFIT"
    assert closed["exit_price"] == pytest.approx(10.2)


def test_scanner_paper_cycle_summary_has_all_keys():
    """Regression: process_paper_trading raised KeyError
    'open_trades_checked' at the end of every cycle."""
    source = Path("sentinel_scanner.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "process_paper_trading"
    )
    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)

    namespace = {
        "generate_trade_decisions": lambda: [
            {"decision": "NO_TRADE", "actionable": False},
        ],
        "open_paper_trade": None,
        "OPEN_NEW_PAPER_TRADES": True,
        "db_logger": SimpleNamespace(info=lambda *a, **k: None),
    }
    exec(compile(module, "sentinel_scanner.py", "exec"), namespace)

    summary = namespace["process_paper_trading"]()

    assert summary == {
        "decisions": 1,
        "opened": 0,
        "skipped": 1,
        "open_trades_checked": 0,
        "closed": 0,
    }


def _settings(risk_pct=0.5, stop_pct=1.0):
    return {
        "risk_per_trade_pct": risk_pct,
        "stop_loss_pct": stop_pct,
        "risk_reward_ratio": 2.0,
    }


def test_position_notional_capped_at_max_pct_of_equity():
    proposal = paper_trading.build_live_execution_proposal(
        direction="LONG",
        execution_price=10.0,
        settings=_settings(risk_pct=0.5, stop_pct=1.0),
        portfolio={"current_equity": 500.0},
    )
    cap = 500.0 * paper_trading.PAPER_MAX_POSITION_NOTIONAL_PCT / 100
    assert proposal["position_notional"] == pytest.approx(cap)
    assert proposal["risk_amount"] == pytest.approx(cap * 0.01)
    assert proposal["risk_pct"] == pytest.approx(cap * 0.01 / 500 * 100)
    assert proposal["stop_price"] == pytest.approx(9.9)
    assert proposal["target_price"] == pytest.approx(10.2)


def test_position_below_cap_is_unchanged():
    proposal = paper_trading.build_live_execution_proposal(
        direction="SHORT",
        execution_price=10.0,
        settings=_settings(risk_pct=0.1, stop_pct=1.0),
        portfolio={"current_equity": 500.0},
    )
    assert proposal["position_notional"] == pytest.approx(50.0)
    assert proposal["risk_amount"] == pytest.approx(0.5)
    assert proposal["risk_pct"] == pytest.approx(0.1)
