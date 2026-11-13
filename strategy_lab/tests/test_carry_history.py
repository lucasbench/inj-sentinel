import asyncio
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collectors"))

import carry_history as ch  # noqa: E402
import injective_legacy_funding as lf  # noqa: E402
from market_history import connect  # noqa: E402


def test_fc3_rule_needs_seven_days_then_pays_costs_once():
    days = pd.date_range("2024-01-01", periods=20, freq="D")
    daily = pd.Series(0.001, index=days)            # 36.5%/yr, always above hurdle
    f = ch.fc3_rule(daily)
    assert f.held.iloc[:7].sum() == 0 and f.held.iloc[7:].all()
    assert f.entries.sum() == 1
    assert f.pnl.iloc[7] == pytest.approx(0.001 - ch.ENTRY_COST)
    assert f.pnl.sum() == pytest.approx(13 * 0.001 - ch.ENTRY_COST)


def test_fc3_rule_exits_when_signal_drops_and_pays_exit():
    days = pd.date_range("2024-01-01", periods=30, freq="D")
    daily = pd.Series([0.001] * 15 + [-0.001] * 15, index=days)
    f = ch.fc3_rule(daily)
    exits = (f.held.diff() < 0).sum()
    assert exits == 1
    exit_day = f.index[f.held.diff() < 0][0]
    assert f.pnl[exit_day] == pytest.approx(-ch.EXIT_COST)   # flat that day, pays exit


def test_fc3_rule_goes_flat_over_data_gaps():
    days = pd.date_range("2024-01-01", periods=10, freq="D")
    daily = pd.Series(0.001, index=days).drop(days[[5]])
    f = ch.fc3_rule(daily)
    assert f.held.loc[days[6]:days[9]].sum() == 0    # gap inside the 7-day window


def test_legacy_backfill_pages_backwards_and_is_idempotent(tmp_path):
    rows = [(t * 3_600_000, 0.0001) for t in range(1, 1201)]   # 1,200 hourly prints
    calls = []

    async def fetch(market_id, end_time):
        calls.append(end_time)
        older = [r for r in rows if end_time is None or r[0] <= end_time]
        page = sorted(older, reverse=True)[:lf.PAGE]
        return {"fundingRates": [{"timestamp": str(t), "rate": str(r)} for t, r in page]}

    conn = connect(tmp_path / "m.db")
    added = asyncio.run(lf.backfill_symbol(conn, fetch, "INJ", "0xabc"))
    assert added == 1200 and len(calls) == 3
    count = conn.execute("SELECT COUNT(*) FROM funding WHERE venue='INJECTIVE_USDT'").fetchone()[0]
    assert count == 1200
    assert asyncio.run(lf.backfill_symbol(conn, fetch, "INJ", "0xabc")) == 0   # nothing older
    conn.close()


def test_load_daily_prefers_usdc_where_both_exist(tmp_path):
    db = tmp_path / "m.db"
    conn = connect(db)
    def hours(day, venue, rate):
        start = int(pd.Timestamp(day).timestamp() * 1000)
        conn.executemany("INSERT INTO funding VALUES (?, 'INJ', ?, ?, NULL)",
                         [(venue, start + h * 3_600_000, rate) for h in range(24)])
    hours("2026-05-20", "INJECTIVE_USDT", 0.0001)
    hours("2026-05-21", "INJECTIVE_USDT", 0.0001)
    hours("2026-05-21", "INJECTIVE", 0.0002)
    hours("2026-05-22", "INJECTIVE", 0.0002)
    conn.commit(); conn.close()
    inj = ch.load_daily(db)["INJ"]
    assert list(inj.round(4)) == [0.0024, 0.0048, 0.0048]
