import ast
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "carry"))

import fc3_carry as fc  # noqa: E402
import fc3_report as fr  # noqa: E402
import fc3_testnet as ft  # noqa: E402


def test_report_is_read_only():
    tree = ast.parse(Path(fr.__file__).read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    modules = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
               for a in n.names} | {n.module for n in ast.walk(tree)
                                    if isinstance(n, ast.ImportFrom) and n.module}
    assert not modules & {"keyring", "transaction", "PrivateKey", "composer_v2", "Composer"}
    banned = ("send", "broadcast", "Testnet", "save_state", "save_ledger", "msg_", "keyring")
    assert not [n for n in names if any(n.startswith(b) for b in banned)]


def held_state():
    return fc.State(cash=173.61, spot_qty=40.07, perp_qty=40.07, perp_entry=8.175843,
                    margin=165.08, funding_earned=0.426, fees_paid=0.00065,
                    trading_cost=0.7476, peak_equity=502.0)


def test_paper_breakdown_adds_up():
    b = fr.paper_breakdown(held_state(), 502.0019)
    assert b["income"] == pytest.approx(0.426 - 0.7476 - 0.00065)
    assert b["capital"] + b["income"] + b["price_gap"] == pytest.approx(b["equity"])
    assert b["price_gap"] == pytest.approx(2.3233, abs=1e-3)


def test_close_now_subtracts_exit_cost():
    state = held_state()
    spot = fc.Book([(7.518, 1000)], [(7.522, 1000)], 0.000001)
    perp = fc.Book([(7.491, 1000)], [(7.510, 1000)], 0.000001)
    now, cost, kept = fr.close_now(state, spot, perp)
    assert now == pytest.approx(fc.equity(state, spot.mid, perp.mid))
    # sell spot at 7.518, buy perp back at 7.510: basis already paid, tiny cost
    assert cost == pytest.approx((7.510 - 7.518 + 2e-6 * 7.52) * 40.07, abs=1e-3)
    assert kept == pytest.approx(now - cost)
    thin = fc.Book([(7.518, 1)], [(7.522, 1)], 0.0)
    assert fr.close_now(state, thin, perp)[2] is None


def test_testnet_summary_counts_and_gas():
    journal = [
        {"time": "2026-11-11T16:36", "broadcast": True, "legs": [
            {"leg": "spot", "tx_hash": "AB"},
            {"leg": "perp probe", "error": "insufficient funds"}]},
        {"time": "2026-11-11T16:37", "broadcast": True, "legs": [
            {"leg": "spot", "action": "no change"},
            {"leg": "perp probe", "resting_on_book": True, "still_open_after_cancel": False}]},
        {"time": "2026-11-12T03:00", "broadcast": False, "legs": [
            {"leg": "perp probe", "error": "simulation only, ignored"}]},
    ]
    ledger = ft.Ledger(spot_qty="0.25", runs=2, last_probe_day="2026-11-11")
    s = fr.testnet_summary(journal, ledger,
                           {"INJ": Decimal("1.2494935216"), "USDT": Decimal("8.782884")})
    assert (s["runs"], s["spot_trades"], s["probes_ok"]) == (2, 1, 1)
    assert len(s["problems"]) == 1 and "insufficient funds" in s["problems"][0]
    assert s["gas_inj"] == Decimal("0.0005064784")
    assert fr.testnet_summary([], ledger, {"INJ": None, "USDT": None})["gas_inj"] is None


def test_short_error_keeps_chain_reason():
    raw = ('AioRpcError: <AioRpcError of RPC that terminated with:\n\tstatus = StatusCode.UNKNOWN\n'
           '\tdetails = "failed to execute message; message index: 0: Sell MarkPriceThreshold Check: '
           'insufficient margin at mark/trigger price 17.228: insufficient margin [/src/injective')
    assert fr.short_error(raw) == ("Sell MarkPriceThreshold Check: insufficient margin at "
                                   "mark/trigger price 17.228: insufficient margin")
