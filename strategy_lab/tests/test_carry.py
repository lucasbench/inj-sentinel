import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collectors"))

import carry_cross_venue as cc  # noqa: E402
import injective_funding as inf  # noqa: E402


def frame(values, symbol="INJ"):
    index = pd.date_range("2026-06-01", periods=len(values), freq="D")
    return pd.DataFrame({symbol: values}, index=index)


def test_positions_follow_trailing_sign_and_hurdle():
    big = 0.001        # 36.5% APR per day-rate
    tiny = 0.00001     # 0.4% APR, below hurdle
    diff = frame([big] * 7 + [-big] * 7 + [tiny] * 7)
    side = cc.positions(diff).INJ
    assert side.iloc[:6].isna().all()
    assert side.iloc[6] == 1.0
    assert side.iloc[13] == -1.0
    assert side.iloc[20] == 0.0


def test_spot_perp_is_long_only_and_charges_entry_cost():
    rate = 0.001
    inj = pd.concat([frame([rate] * 10), frame([rate] * 10, "ETH")], axis=1)
    side, pnl = cc.run_spot_perp(inj)
    assert set(side.INJ.dropna().unique()) <= {0.0, 1.0}
    entry_day = side.index[7]   # decided day 6 -> booked on day 7
    expected = rate - (cc.INJ_HALF_SPREAD["INJ"] + cc.SPOT_HALF_SPREAD["INJ"])
    assert np.isclose(pnl.loc[entry_day, "INJ"], expected)
    assert np.isclose(pnl.loc[side.index[8], "INJ"], rate)

    negative = inj * -1
    side, pnl = cc.run_spot_perp(negative)
    assert (side.dropna() == 0).all().all()
    assert (pnl.fillna(0) == 0).all().all()


def test_cross_venue_pnl_uses_next_day_difference():
    inj = frame([0.002] * 9)
    hl = frame([0.0005] * 9)
    side, pnl = cc.run(inj, hl)
    entry = pnl.index[6]
    assert np.isclose(pnl.loc[entry, "INJ"],
                      0.0015 - cc.cost_per_change(["INJ"])["INJ"])


def test_injective_market_mapping_prefers_usdc():
    class M:
        def __init__(self, ticker):
            self.ticker = ticker
    markets = {"a": M("BTC/USDT PERP"), "b": M("BTC/USDC PERP"),
               "c": M("ETH/USDT PERP"), "d": M("INJ/USDC")}
    found = inf.perp_markets(markets, ["BTC", "ETH", "INJ"])
    assert found == {"BTC": "b", "ETH": "c"}


def test_injective_parse_rates():
    rows = inf.parse_rates({"fundingRates": [
        {"timestamp": "1794279600547", "rate": "0.00000416666"}]})
    assert rows == [(1794279600547, 0.00000416666)]
