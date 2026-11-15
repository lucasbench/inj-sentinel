"""Funding comparison panel: read-only maths on the research database."""
import ast
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import funding_panel as fp  # noqa: E402

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
HOUR_MS = 3_600_000


def ms(day, hour=0):
    return int(datetime(2026, 11, day, hour, tzinfo=timezone.utc).timestamp() * 1000)


def make_db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE funding (venue TEXT, symbol TEXT, funding_time INTEGER,
                    rate REAL, premium REAL, PRIMARY KEY (venue, symbol, funding_time))""")
    conn.executemany("INSERT INTO funding VALUES (?, ?, ?, ?, NULL)", rows)
    conn.commit()
    conn.close()


def hourly(venue, symbol, first_day, last_day, rate, last_hour=23):
    """One print an hour from first_day 00:00 to last_day last_hour."""
    start, end = ms(first_day), ms(last_day, last_hour)
    return [(venue, symbol, t, rate) for t in range(start, end + 1, HOUR_MS)]


def test_annualized_rates_and_gap(tmp_path):
    rows = (hourly("INJECTIVE", "INJ", 1, 13, 0.0001, last_hour=11)
            + hourly("HYPERLIQUID", "INJ", 1, 13, 0.00002, last_hour=11))
    make_db(tmp_path / "m.db", rows)
    d = fp.funding_comparison(tmp_path / "m.db", NOW)
    coin = d["coins"][0]
    assert d["ok"] and coin["symbol"] == "INJ"
    # 24 prints a day at 0.0001 an hour, annualized.
    assert abs(coin["injective"]["apr_7d"] - 0.0001 * 24 * 365) < 1e-9
    assert abs(coin["hyperliquid"]["apr_7d"] - 0.00002 * 24 * 365) < 1e-9
    assert abs(coin["gap_7d"] - 0.00008 * 24 * 365) < 1e-9
    assert coin["injective"]["stale"] is False
    # Only 12 complete days exist, fewer than the 20 the 30-day figure needs.
    assert coin["injective"]["apr_30d"] is None and coin["injective"]["days_30d"] == 12


def test_today_and_incomplete_days_are_excluded(tmp_path):
    rows = hourly("INJECTIVE", "INJ", 6, 12, 0.0001)
    # Today (the 13th) has huge prints that must not count.
    rows += [("INJECTIVE", "INJ", ms(13, h), 0.05) for h in range(12)]
    # Hyperliquid misses most of the 9th, so it has no 7-day figure.
    rows += [r for r in hourly("HYPERLIQUID", "INJ", 6, 12, 0.0001)
             if not (ms(9, 3) <= r[2] < ms(10))]
    make_db(tmp_path / "m.db", rows)
    coin = fp.funding_comparison(tmp_path / "m.db", NOW)["coins"][0]
    assert abs(coin["injective"]["apr_7d"] - 0.0001 * 24 * 365) < 1e-9
    assert coin["hyperliquid"]["apr_7d"] is None
    assert coin["gap_7d"] is None


def test_old_data_is_flagged_stale_and_missing_venue_is_shown(tmp_path):
    rows = (hourly("INJECTIVE", "SUI", 1, 13, 0.0001, last_hour=11)
            + hourly("HYPERLIQUID", "SUI", 1, 9, 0.0001))      # stopped on the 9th
    rows += hourly("INJECTIVE", "BNB", 1, 13, 0.0001, last_hour=11)   # no Hyperliquid at all
    make_db(tmp_path / "m.db", rows)
    coins = {c["symbol"]: c for c in fp.funding_comparison(tmp_path / "m.db", NOW)["coins"]}
    assert coins["SUI"]["hyperliquid"]["stale"] is True
    assert coins["SUI"]["hyperliquid"]["apr_7d"] is None
    assert coins["BNB"]["hyperliquid"]["last_print"] is None
    assert coins["BNB"]["hyperliquid"]["stale"] is True and coins["BNB"]["gap_7d"] is None


def test_missing_database_and_empty_table(tmp_path):
    assert fp.funding_comparison(tmp_path / "none.db", NOW)["ok"] is False
    make_db(tmp_path / "m.db", [])
    assert fp.funding_comparison(tmp_path / "m.db", NOW)["ok"] is False


def test_panel_is_read_only_and_writes_no_html_strings():
    source = (ROOT / "funding_panel.py").read_text()
    tree = ast.parse(source)
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"commit", "executemany", "executescript", "write_text"}
    assert "mode=ro" in source and "sentinel_history.db\")" not in source
    assert "innerHTML" not in source          # values go in with textContent
    for banned in ("keyring", "broadcast", "requests", "INSERT", "UPDATE", "DELETE"):
        assert banned not in source


def test_collector_can_skip_candles():
    source = (ROOT / "strategy_lab" / "collectors" / "market_history.py").read_text()
    assert "--no-candles" in source
    assert "0 if args.no_candles else collect_okx_candles" in source
