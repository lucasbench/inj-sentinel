import ast
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "carry"))

import fc3_testnet as ft  # noqa: E402

W = ft.EXPECTED_WALLET
OK = dict(chain_id="injective-888", wallet=W, market_id=ft.SPOT_MARKET,
          quantity=Decimal("0.25"), price=Decimal("5"))


def check(tmp_path, **changes):
    args = {**OK, **changes}
    return ft.check_order(stop_file=tmp_path / "STOP", **args)


def test_guard_accepts_small_testnet_order(tmp_path):
    assert check(tmp_path) == Decimal("1.25")


@pytest.mark.parametrize("change", [
    {"chain_id": "injective-1"},                     # mainnet
    {"wallet": "inj1someoneelse"},
    {"market_id": "0xdeadbeef"},
    {"quantity": Decimal("1")},                      # 5 USD > 1.50 cap
    {"quantity": Decimal("0")},
    {"price": Decimal("NaN")},
    {"fee_inj": Decimal("0.05")},
    {"margin": Decimal("2")},                        # margin above notional
])
def test_guard_blocks(tmp_path, change):
    with pytest.raises(ft.Blocked):
        check(tmp_path, **change)


def test_guard_honours_emergency_stop(tmp_path):
    (tmp_path / "STOP").touch()
    with pytest.raises(ft.Blocked, match="emergency stop"):
        check(tmp_path)


def test_executor_never_builds_a_mainnet_client():
    tree = ast.parse(Path(ft.__file__).read_text())
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "mainnet" not in attrs and "testnet" in attrs


def test_spot_plan_buys_to_target_and_sells_on_exit():
    side, qty, price = ft.spot_order_plan(True, Decimal(0), 4.70, 4.867)
    assert side == "BUY" and qty == ft.SPOT_QTY
    assert price == Decimal("4.965")                 # 4.867 * 1.02, rounded up
    assert ft.check_order("injective-888", W, ft.SPOT_MARKET, qty, price,
                          stop_file=Path("no-such-file"))
    assert ft.spot_order_plan(True, ft.SPOT_QTY, 4.7, 4.8) is None
    side, qty, price = ft.spot_order_plan(False, ft.SPOT_QTY, 4.70, 4.867)
    assert side == "SELL" and qty == ft.SPOT_QTY and price == Decimal("4.606")


def test_probe_rests_inside_spread_under_cap():
    assert ft.probe_price(11.054, 17.056) == Decimal("14.250")     # capped: 0.95*1.50/0.1
    assert ft.probe_price(4.99, 12.0) == Decimal("11.999")         # one tick under the ask
    assert ft.probe_price(14.5, 30.0) is None                      # cap would cross the bid
    price = ft.probe_price(4.99, 17.056)
    assert price > Decimal("4.99")
    margin = ft.probe_margin(price, Decimal("17.228"), Decimal("0.181818"))
    notional = ft.check_order("injective-888", W, ft.PERP_MARKET, ft.PERP_PROBE_QTY,
                              price, margin, stop_file=Path("no-such-file"))
    assert notional <= Decimal("1.50")


def test_probe_margin_passes_chain_mark_check():
    # 2026-11-12: price 11.023 with margin 0.55115 failed at mark 17.228.
    qty, imr, mark = ft.PERP_PROBE_QTY, Decimal("0.181818"), Decimal("17.228")
    for price in (Decimal("11.023"), Decimal("14.250")):
        margin = ft.probe_margin(price, mark, imr)
        assert margin >= qty * price / 2
        assert (margin + qty * price) / (qty * (1 + imr)) >= mark   # chain sell check
    # far below mark, margin is bounded only by the guard (margin <= notional)
    assert ft.probe_margin(Decimal("10"), mark, imr) == Decimal("1.087838")


def test_simulated_quote_spend_ignores_gas():
    sim = {"result": {"events": [
        {"type": "coin_spent", "attributes": [
            {"key": "spender", "value": W}, {"key": "amount", "value": "64000000000000inj"}]},
        {"type": "coin_spent", "attributes": [
            {"key": "spender", "value": W},
            {"key": "amount", "value": "1238119peggy0x87aB3B4C8661e07D6372361211B96ed4Dc36B1B5"}]},
        {"type": "coin_spent", "attributes": [
            {"key": "spender", "value": "inj1other"}, {"key": "amount", "value": "999999usdt"}]},
    ]}}
    assert ft.simulated_quote_spent(sim) == Decimal("1.238119")


def test_mainnet_decision_reads_latest_record(tmp_path):
    journal = tmp_path / "j.jsonl"
    with pytest.raises(ft.Blocked):
        ft.mainnet_decision(journal)
    journal.write_text(json.dumps({"time": "t1", "perp_short_qty": 40.0}) + "\n"
                       + json.dumps({"time": "t2", "perp_short_qty": 0.0}) + "\n")
    held, record = ft.mainnet_decision(journal)
    assert held is False and record["time"] == "t2"
