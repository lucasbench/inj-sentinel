import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

import fc2_trend as fc2  # noqa: E402


def make_close(days=200, seed=1):
    rng = np.random.default_rng(seed)
    index = pd.date_range("2025-01-01", periods=days, freq="D")
    rets = rng.normal(0.001, 0.02, size=(days, 2))
    return pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)),
                        index=index, columns=list(fc2.SYMBOLS))


def test_targets_ignore_future_prices():
    close = make_close()
    shocked = close.copy()
    shocked.iloc[150:] *= 5
    a = fc2.target_positions(close).iloc[:150]
    b = fc2.target_positions(shocked).iloc[:150]
    pd.testing.assert_frame_equal(a, b)


def test_band_holds_small_changes_and_follows_sign_flips():
    target = pd.DataFrame({"BTC": [np.nan, 0.5, 0.6, 0.8, -0.1],
                           "ETH": [0.3, 0.3, 0.3, 0.3, 0.3]})
    held = fc2.apply_band(target)
    assert np.isnan(held.BTC.iloc[0])
    assert held.BTC.tolist()[1:] == [0.5, 0.5, 0.8, -0.1]
    assert held.ETH.tolist() == [0.3] * 5


def test_ledger_books_next_day_return_with_costs():
    index = pd.date_range("2025-01-01", periods=3, freq="D")
    close = pd.DataFrame({"BTC": [100.0, 110.0, 121.0],
                          "ETH": [100.0, 100.0, 100.0]}, index=index)
    funding = pd.DataFrame(0.0, index=index, columns=close.columns)
    original = fc2.target_positions
    try:
        fc2.target_positions = lambda c: pd.DataFrame(
            {"BTC": [1.0, 1.0, 1.0], "ETH": [0.0, 0.0, 0.0]}, index=c.index)
        held, daily = fc2.ledger(close, funding)
    finally:
        fc2.target_positions = original
    # Day 2 earns BTC's +10% minus entry cost on day 1, averaged with ETH (0).
    expected = (0.10 - fc2.MAKER_COST_PER_SIDE["BTC"]) / 2
    assert np.isclose(daily.loc[index[1]], expected)
    assert index[0] not in daily.index


def test_verdict_rules():
    assert fc2.verdict(pd.Series(dtype=float)).startswith("PENDING")
    crash = pd.Series([-0.1] * 4)
    assert fc2.verdict(crash).startswith("STOP")
    calm = pd.Series([0.001] * fc2.REVIEW_AFTER_DAYS)
    assert fc2.verdict(calm).startswith("REVIEW")
