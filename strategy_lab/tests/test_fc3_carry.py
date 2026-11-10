import ast
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "carry"))

import fc3_carry as fc  # noqa: E402

BOT = Path(fc.__file__)
NOW = datetime(2026, 11, 20, 1, 30, tzinfo=timezone.utc)


def hourly(days, rate, end=NOW):
    """Hourly funding rows for `days` complete days before end's date."""
    start = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) - timedelta(days=days)
    rows, t = [], start
    while t < end.replace(minute=0):
        rows.append((int(t.timestamp() * 1000), rate))
        t += timedelta(hours=1)
    return rows


def book(mid=8.0, half=0.004, size=10_000, fee=0.000001):
    bids = [(mid - half - i * 0.001, size) for i in range(5)]
    asks = [(mid + half + i * 0.001, size) for i in range(5)]
    return fc.Book(bids, asks, fee)


def test_bot_has_no_execution_path():
    """Stage 1 must not be able to sign or broadcast anything."""
    tree = ast.parse(BOT.read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported |= {a.name for a in node.names}
    banned = ("keyring", "transaction", "broadcaster", "PrivateKey", "wallet",
              "composer", "testnet")
    assert not [m for m in imported if any(b.lower() in m.lower() for b in banned)]
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
        {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for name in names:
        low = name.lower()
        assert not any(w in low for w in ("broadcast", "sign_", "privatekey",
                                          "keyring", "market_order", "limit_order",
                                          "msg_", "simulate", "send_tx")), name
    assert fc.DRY_RUN is True


def test_vwap_walks_levels_and_reports_short_depth():
    levels = [(10.0, 1.0), (11.0, 1.0)]
    assert fc.vwap(levels, 1.0) == 10.0
    assert fc.vwap(levels, 2.0) == 10.5
    assert fc.vwap(levels, 3.0) is None


def test_signal_needs_all_seven_complete_days():
    rate = 0.0005 / 24                     # 0.05%/day = 18.25% APR
    rows = hourly(7, rate)
    assert fc.carry_signal(rows, NOW) == pytest.approx(0.0005 * 365)
    assert fc.carry_signal(hourly(6, rate), NOW) is None
    # Today's partial day is not used.
    partial = rows + [(int(NOW.timestamp() * 1000), 1.0)]
    assert fc.carry_signal(partial, NOW) == pytest.approx(0.0005 * 365)


def test_enters_with_hedged_legs_at_two_x():
    state = fc.State()
    rows = hourly(7, 0.0005 / 24)
    spot, perp = book(), book()
    rec = fc.step(state, rows, spot, perp, 0.02, NOW)
    assert rec["action"] == "enter"
    assert state.spot_qty == pytest.approx(state.perp_qty) and state.spot_qty > 0
    sides = {(o["leg"], o["side"]) for o in rec["orders"]}
    assert sides == {("spot", "buy"), ("perp", "sell")}
    assert fc.leverage(state, perp.mid) == pytest.approx(2.0)
    # Spread cost only; equity is about the starting capital.
    assert rec["equity"] == pytest.approx(fc.PAPER_CAPITAL, rel=0.002)
    assert state.cash - state.margin >= 0          # free cash buffer
    assert rec["liquidation_price"] > perp.mid * 1.4


def test_funding_is_paid_to_the_short_and_prices_cancel():
    state = fc.State()
    rows = hourly(7, 0.0005 / 24)
    fc.step(state, rows, book(), book(), 0.02, NOW)
    start = fc.equity(state, 8.0, 8.0)
    later = NOW + timedelta(days=1)
    rows2 = rows + hourly(1, 0.0005 / 24, end=later)[-24:]
    rec = fc.step(state, rows2, book(mid=9.0), book(mid=9.0), 0.02, later)
    assert rec["funding_credited"] > 0
    assert state.funding_earned == pytest.approx(rec["funding_credited"])
    # A +12.5% INJ move barely changes equity; funding adds to it.
    assert rec["equity"] == pytest.approx(start + rec["funding_credited"], rel=0.002)


def test_exits_when_funding_drops_below_hurdle():
    state = fc.State()
    fc.step(state, hourly(7, 0.0005 / 24), book(), book(), 0.02, NOW)
    later = NOW + timedelta(days=8)
    rec = fc.step(state, hourly(8, -0.0001 / 24, end=later), book(), book(), 0.02, later)
    assert rec["action"].startswith("exit")
    assert state.spot_qty == 0 and state.perp_qty == 0 and state.margin == 0


def test_rebalances_when_price_spike_raises_leverage():
    state = fc.State()
    rows = hourly(7, 0.0005 / 24)
    fc.step(state, rows, book(), book(), 0.02, NOW)
    qty = state.perp_qty
    later = NOW + timedelta(hours=1)
    rec = fc.step(state, rows, book(mid=10.4), book(mid=10.4), 0.02, later)  # +30%
    assert rec["action"].startswith("rebalance")
    assert state.perp_qty < qty
    assert fc.leverage(state, 10.4) == pytest.approx(2.0)


def test_entry_skipped_when_cost_too_high():
    state = fc.State()
    wide = book(half=0.03)                  # ~75 bp round spread per leg
    rec = fc.step(state, hourly(7, 0.0005 / 24), wide, wide, 0.02, NOW)
    assert "skipped" in rec["action"]
    assert state.spot_qty == 0 and rec["orders"] == []


def test_no_trades_on_stale_funding():
    state = fc.State()
    rows = hourly(7, 0.0005 / 24)
    rec = fc.step(state, rows, book(), book(), 0.02, NOW + timedelta(hours=10))
    assert rec["action"].startswith("no trade")
    assert state.spot_qty == 0


def test_kill_switch_closes_and_stays_off():
    state = fc.State()
    rows = hourly(7, 0.0005 / 24)
    fc.step(state, rows, book(), book(), 0.02, NOW)
    state.cash -= 100                       # simulate a 20% loss
    later = NOW + timedelta(hours=1)
    rec = fc.step(state, rows, book(), book(), 0.02, later)
    assert rec["action"].startswith("KILL") and state.killed
    assert state.perp_qty == 0
    rec = fc.step(state, rows, book(), book(), 0.02, later)
    assert rec["action"] == "killed" and rec["orders"] == []


def test_state_round_trip(tmp_path):
    state = fc.State(spot_qty=1.5, runs=3)
    path = tmp_path / "s.json"
    fc.save_state(state, path)
    assert fc.load_state(path) == state
