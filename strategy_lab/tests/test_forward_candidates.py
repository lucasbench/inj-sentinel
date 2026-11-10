import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

import forward_candidates as fc  # noqa: E402


def make_prices(n_bars, start_bar=0, drift=0.0005, noise=0.002, seed=0):
    rng = np.random.default_rng(seed)
    index = start_bar + np.arange(n_bars) * fc.BAR_SECONDS
    steps = drift + noise * rng.standard_normal(n_bars)
    steps[n_bars // 2:] += 0.01  # a sharp up-move late in the series
    return pd.DataFrame({"BTC": 100 * np.exp(np.cumsum(steps))}, index=index)


def test_only_aligned_entries_after_start_are_counted():
    prices = make_prices(1200)
    start = int(prices.index[600])
    candidate = fc.Candidate("T", "mom", 12, 48, 0.0)
    trades = fc.evaluate_candidate(prices, candidate, start=start)

    assert len(trades) > 0
    assert (trades.entry_bar >= start).all()
    assert ((trades.entry_bar // fc.BAR_SECONDS) % 48 == 0).all()
    assert (trades.exit_bar - trades.entry_bar == 48 * fc.BAR_SECONDS).all()
    assert trades.exit_bar.max() <= prices.index.max()


def test_reversal_is_mirror_of_momentum_and_costs_applied():
    prices = make_prices(1200)
    mom = fc.evaluate_candidate(prices, fc.Candidate("M", "mom", 12, 48, 0.0), start=0)
    rev = fc.evaluate_candidate(prices, fc.Candidate("R", "rev", 12, 48, 0.0), start=0)

    assert len(mom) == len(rev) > 0
    assert np.allclose(mom.gross_pct.values, -rev.gross_pct.values)
    cost = fc.FEE_PCT + fc.SPREAD_PCT["BTC"]
    assert np.allclose(mom.gross_pct - mom.net_pct, cost)


def test_no_trades_without_enough_history_for_zscore():
    prices = make_prices(fc.Z_MIN_BARS - 1)
    trades = fc.evaluate_candidate(prices, fc.CANDIDATES[0], start=0)
    assert trades.empty


@pytest.mark.parametrize(
    "net, expected",
    [
        ([], "PENDING"),
        ([1.0] * 10, "PENDING"),
        ([1.0, 1.2] * 20, "PASS"),
        ([-1.0, -1.2] * 20, "FAIL"),
        ([3.0, -2.9] * 20, "FAIL"),  # positive mean but t < 2
    ],
)
def test_verdict(net, expected):
    trades = pd.DataFrame({"net_pct": net, "symbol": ["BTC"] * len(net)})
    assert fc.verdict(trades)["verdict"] == expected
