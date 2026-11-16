import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import strategy_panels as sp  # noqa: E402


def test_panels_are_read_only():
    tree = ast.parse((ROOT / "strategy_panels.py").read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    banned = ("send", "broadcast", "Testnet", "save_", "keyring", "msg_", "execute", "connect")
    assert not [n for n in names if any(n.startswith(b) for b in banned)]
    assert "sentinel_history.db" not in (ROOT / "strategy_panels.py").read_text().replace(
        "never touches sentinel_history.db", "")


def test_scanner_opens_no_new_paper_trades():
    tree = ast.parse((ROOT / "sentinel_scanner.py").read_text(encoding="utf-8"))
    flags = [n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
             and any(getattr(t, "id", None) == "OPEN_NEW_PAPER_TRADES" for t in n.targets)]
    assert flags == [False]


def test_fc3_status_from_files(tmp_path):
    state = {"cash": 173.61, "spot_qty": 40.07, "perp_qty": 40.07, "perp_entry": 8.175843,
             "margin": 165.08, "last_funding_ms": 0, "funding_earned": 0.426,
             "fees_paid": 0.00065, "trading_cost": 0.7476, "peak_equity": 502.0,
             "killed": False, "runs": 2}
    record = {"time": "2026-11-12T01:30:08+00:00", "action": "hold", "signal_apr": 0.58,
              "spot_bid": 7.518, "spot_ask": 7.522, "equity": 502.0, "return_pct": 0.4,
              "leverage": 1.564, "liquidation_price": 12.05}
    testnet = {"time": "t", "broadcast": True, "legs": [
        {"leg": "perp probe", "error": "x message index: 0: insufficient margin [/src/..."}]}
    (tmp_path / "s.json").write_text(json.dumps(state))
    (tmp_path / "j.jsonl").write_text(json.dumps(record) + "\n")
    (tmp_path / "t.jsonl").write_text(json.dumps(testnet) + "\n")
    d = sp.fc3_status(tmp_path / "s.json", tmp_path / "j.jsonl", tmp_path / "t.jsonl")
    assert d["status"] == "HOLDING" and d["days"] == 1
    assert abs(d["income"] - (0.426 - 0.7476 - 0.00065)) < 1e-9
    assert abs(d["position_usd"] - 40.07 * 7.52) < 1e-6
    assert d["testnet_ok"] is False and d["testnet_problem"] == "insufficient margin"
    assert sp.fc3_status(tmp_path / "s.json", tmp_path / "none.jsonl")["ok"] is False


def test_one_broken_panel_does_not_break_the_other(monkeypatch):
    monkeypatch.setattr(sp, "fc2_status", lambda: 1 / 0)
    out = sp.strategies_status()
    assert out["fc2"]["ok"] is False and "ZeroDivisionError" in out["fc2"]["message"]
    assert "fc3" in out


def test_fc4_status_from_journal_and_never_creates_state(tmp_path):
    fc3 = {"time": "2026-11-16T01:30:08+00:00", "equity": 502.54}
    fc4 = {"time": "2026-11-16T01:30:09+00:00", "action": "rebalance: leverage 1.23x",
           "equity": 502.41, "return_pct": 0.483, "leverage": 2.0}
    (tmp_path / "fc3.jsonl").write_text(json.dumps(fc3) + "\n")
    (tmp_path / "fc4.jsonl").write_text(json.dumps(fc4) + "\n")
    d = sp.fc4_status(tmp_path / "fc4.jsonl", tmp_path / "fc3.jsonl")
    assert d["ok"] and d["days"] == 1 and abs(d["vs_fc3"] + 0.13) < 1e-9
    assert sp.fc4_status(tmp_path / "none.jsonl", tmp_path / "fc3.jsonl")["ok"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fc3.jsonl", "fc4.jsonl"]
