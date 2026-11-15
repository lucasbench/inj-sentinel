"""Regression tests for the 2026-11-13 audit fixes."""
import ast
import io
import json
import sqlite3
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "strategy_lab" / "ml"))
sys.path.insert(0, str(ROOT / "strategy_lab" / "carry"))

import strategy_panels as sp  # noqa: E402


def scanner_tree():
    return ast.parse((ROOT / "sentinel_scanner.py").read_text(encoding="utf-8-sig"))


def test_scanner_functions_are_defined_once():
    """A second definition silently replaced the first clean_old_trades."""
    names = [n.name for n in scanner_tree().body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert sorted(n for n in set(names) if names.count(n) > 1) == []


def test_seen_trade_ids_are_bounded():
    tree = scanner_tree()
    nodes = [n for n in tree.body
             if (isinstance(n, ast.ClassDef) and n.name == "RecentTradeIds")
             or (isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", "") == "MAX_SEEN_TRADE_IDS")]
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "sentinel_scanner.py", "exec"),
         namespace)
    namespace["MAX_SEEN_TRADE_IDS"] = 3
    seen = namespace["RecentTradeIds"]()
    for trade_id in ("a", "b", "c", "d"):
        seen.add(trade_id)
    assert len(seen) == 3
    assert "a" not in seen and "d" in seen      # the oldest id is forgotten
    seen.add("b")                               # a repeat does not grow it
    assert len(seen) == 3
    seen.discard("zzz")                         # unknown ids are ignored


STATE = {"cash": 173.61, "spot_qty": 40.07, "perp_qty": 40.07, "perp_entry": 8.175843,
         "margin": 165.08, "last_funding_ms": 0, "funding_earned": 0.426,
         "fees_paid": 0.00065, "trading_cost": 0.7476, "peak_equity": 502.0,
         "killed": False, "runs": 2}
RECORD = {"time": "2026-11-12T01:30:08+00:00", "action": "no trade: funding data 7.0h old",
          "signal_apr": None, "spot_bid": 7.518, "spot_ask": 7.522, "equity": 502.0,
          "return_pct": 0.4, "leverage": 1.564, "liquidation_price": None}


def write_files(tmp_path):
    (tmp_path / "s.json").write_text(json.dumps(STATE))
    (tmp_path / "j.jsonl").write_text(json.dumps(RECORD) + "\n")
    return tmp_path / "s.json", tmp_path / "j.jsonl"


def test_panel_survives_a_missing_signal(tmp_path):
    state, journal = write_files(tmp_path)
    d = sp.fc3_status(state, journal, tmp_path / "none.jsonl")
    assert d["ok"] is True and d["status"] == "HOLDING"
    assert d["signal_apr"] is None and d["per_day"] == 0.0


def test_report_survives_a_missing_signal(tmp_path):
    import fc3_report as fr
    state, journal = write_files(tmp_path)
    out = io.StringIO()
    with redirect_stdout(out):
        fr.paper_section(state, journal, live=False)
    assert "signal unavailable" in out.getvalue()
    assert "liquidation if INJ reaches n/a" in out.getvalue()


def test_panel_escapes_text_it_puts_in_html():
    html = sp.PANEL_HTML
    assert "esc(d.action)" in html and "esc(d.testnet_problem)" in html
    assert "esc(d.verdict)" in html


def test_dashboard_escapes_market_symbols():
    source = (ROOT / "dashboard.py").read_text(encoding="utf-8-sig")
    assert "const esc = " in source
    for name in ("position", "trade", "entry", "market"):
        assert "${" + name + ".symbol}" not in source


def test_h1_evaluator_creates_its_ledger(tmp_path, monkeypatch):
    import h1_forward_evaluator as h1

    production = tmp_path / "prod.db"
    conn = sqlite3.connect(production)
    conn.execute("CREATE TABLE market_windows (symbol, window_end, price_change_pct, trade_count)")
    conn.execute("CREATE TABLE market_price_observations (symbol, observed_at, price, price_source)")
    conn.execute("INSERT INTO market_windows VALUES ('INJ', ?, 1.5, 9)", (h1.START + 300,))
    conn.commit()
    conn.close()
    monkeypatch.setattr(h1, "PRODUCTION", production)
    monkeypatch.setattr(h1, "LEDGER", tmp_path / "ledger.db")

    with redirect_stdout(io.StringIO()):
        h1.main()
        h1.main()       # a second run must not duplicate the signal

    rows = sqlite3.connect(tmp_path / "ledger.db").execute(
        "SELECT symbol, window_end FROM h1_signals").fetchall()
    assert rows == [("INJ", h1.START + 300)]


def test_h1_evaluates_signals_found_late(tmp_path, monkeypatch):
    """A signal noticed long after its window closed is still evaluated,
    and one an older version marked LATE_DETECTION is re-queued."""
    import h1_forward_evaluator as h1

    end = h1.START + 300
    old_end = h1.START + 600
    production = tmp_path / "prod.db"
    conn = sqlite3.connect(production)
    conn.execute("CREATE TABLE market_windows (symbol, window_end, price_change_pct, trade_count)")
    conn.execute("CREATE TABLE market_price_observations (symbol, observed_at, price, price_source)")
    conn.executemany("INSERT INTO market_windows VALUES ('INJ', ?, 1.5, 9)", [(end,), (old_end,)])
    marks = [(end + 10, 100.0), (end + 910, 99.0),
             (old_end + 10, 100.0), (old_end + 910, 102.0),
             (old_end + 5000, 101.0)]
    conn.executemany(
        "INSERT INTO market_price_observations VALUES ('INJ', ?, ?, 'MARK')", marks)
    conn.commit()
    conn.close()
    monkeypatch.setattr(h1, "PRODUCTION", production)
    monkeypatch.setattr(h1, "LEDGER", tmp_path / "ledger.db")

    with redirect_stdout(io.StringIO()):
        h1.main()
    ledger = sqlite3.connect(tmp_path / "ledger.db")
    ledger.execute("""UPDATE h1_signals SET status = 'LATE_DETECTION',
                      gross_return_pct = NULL, net_return_pct = NULL
                      WHERE window_end = ?""", (old_end,))
    ledger.commit()
    with redirect_stdout(io.StringIO()):
        h1.main()

    rows = dict(ledger.execute(
        "SELECT window_end, status FROM h1_signals").fetchall())
    assert rows == {end: "EVALUATED", old_end: "EVALUATED"}
    gross = dict(ledger.execute(
        "SELECT window_end, gross_return_pct FROM h1_signals").fetchall())
    assert abs(gross[end] - 1.0) < 1e-9          # short, price fell 1%
    assert abs(gross[old_end] + 2.0) < 1e-9      # short, price rose 2%


def test_about_page_is_static_and_served():
    import about_page
    from flask import Flask

    app = Flask(__name__)
    about_page.register(app)
    response = app.test_client().get("/about")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Never promise or imply profit" in body
    source = (ROOT / "about_page.py").read_text()
    for banned in ("sqlite3", "keyring", "requests", "<script"):
        assert banned not in source
