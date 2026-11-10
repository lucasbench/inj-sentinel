import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

import maker_fill_simulation as mf  # noqa: E402


def book(times, bids, asks):
    return pd.DataFrame({"observed_at": np.array(times, dtype=np.int64),
                         "best_bid": np.array(bids, float),
                         "best_ask": np.array(asks, float)})


def test_fill_requires_trade_through_unless_optimistic():
    t = np.array([0, 30, 60], dtype=np.int64)
    bid, ask = np.array([99.0, 99, 99]), np.array([101.0, 101, 101])
    trade_t = np.array([10, 40], dtype=np.int64)
    trade_p = np.array([99.0, 98.5])          # at our price, then through
    strict = mf.first_fill_times(t, bid, ask, trade_t, trade_p, +1, 300)
    loose = mf.first_fill_times(t, bid, ask, trade_t, trade_p, +1, 300,
                                optimistic=True)
    assert strict[0] == 40 and loose[0] == 10
    assert np.isinf(strict[2])                # no later trades


def test_fill_from_book_crossing_our_price():
    t = np.array([0, 30], dtype=np.int64)
    fills = mf.first_fill_times(t, np.array([99.0, 97]), np.array([101.0, 98.9]),
                                np.array([], dtype=np.int64), np.array([]),
                                +1, 300)
    assert fills[0] == 30


def test_unfilled_order_falls_back_to_crossing_later_ask():
    times = [0, 60, 120, 180]
    b = book(times, [99, 100, 101, 102], [101, 102, 103, 104])
    table = mf.shortfall_table(b, np.array([], dtype=np.int64), np.array([]),
                               waits=(1,))
    # Buy at t=0: unfilled, crosses the ask of 102 at t=60 (mid was 100).
    # Sell at t=0 rests at 101; the bid only reaches 101 at t=120, after
    # the 1-minute wait, so it crosses the bid of 100 at t=60.
    assert table.fill_rate.iloc[0] == 0.0
    assert table.if_unfilled_bp.iloc[0] > 0


def test_markout_positive_when_price_moves_our_way_after_fill():
    t = np.array([0, 300, 600], dtype=np.int64)
    mid = np.array([100.0, 100.0, 102.0])
    limit = np.array([99.0, 99.0, 99.0])
    fill_time = np.array([300.0, np.inf, np.inf])
    out = mf.fill_markout(t, mid, limit, fill_time, +1,
                          np.array([True, False, False]))
    assert np.isclose(out[0], 102 / 99 - 1 - mf.FEE_PER_SIDE)
    assert np.isnan(out[1:]).all()
