import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

import lead_lag_okx_injective as ll  # noqa: E402


def make_okx(start, minutes, price=100.0):
    open_ms = (pd.Timestamp(start).value // 1_000_000) + np.arange(minutes) * 60_000
    return pd.DataFrame({
        "available_at": pd.to_datetime(open_ms + 60_000, unit="ms"),
        "close": price + np.arange(minutes, dtype=float),
    })


def make_inj(times, mid, spread=0.02):
    frame = pd.DataFrame({"t": pd.to_datetime(times)})
    frame["mid"] = mid
    frame["best_bid"] = frame.mid - spread / 2
    frame["best_ask"] = frame.mid + spread / 2
    frame["spread"] = frame.best_ask / frame.best_bid - 1
    return frame.set_index("t")


def test_reference_uses_only_closed_candles():
    okx = make_okx("2026-10-01 00:00", 5)  # closes 100,101,... at 00:01,00:02...
    inj = make_inj(["2026-10-01 00:00:30", "2026-10-01 00:01:00",
                    "2026-10-01 00:02:59"], [100, 100, 100])
    ref = ll.attach_reference(inj, okx).okx_ref
    assert np.isnan(ref.iloc[0])          # no candle closed yet
    assert ref.iloc[1] == 100.0           # 00:00 candle closed at 00:01:00
    assert ref.iloc[2] == 101.0           # 00:02 candle not closed until 00:03


def test_deviation_uses_past_basis_only():
    times = pd.date_range("2026-10-01", periods=80, freq="30s")
    frame = make_inj(times, np.full(80, 100.0))
    frame["okx_ref"] = 100.0
    frame.iloc[-1, frame.columns.get_loc("mid")] = 101.0
    out = ll.add_deviation(frame)
    assert np.isclose(out.deviation.iloc[-1], np.log(1.01))
    assert out.deviation.iloc[:-1].dropna().abs().max() == 0


def test_outcomes_trade_against_deviation_with_costs():
    times = pd.date_range("2026-10-01", periods=40, freq="30s")
    mid = np.full(40, 100.0)
    mid[10:] = 101.0                      # Injective catches up after 5 min
    frame = make_inj(times, mid, spread=0.0)
    frame["deviation"] = 0.0
    frame.iloc[0, frame.columns.get_loc("deviation")] = -0.01  # cheap: buy
    out = ll.add_outcomes(frame, horizons=(5,))
    assert np.isclose(out.move_5.iloc[0], np.log(1.01))
    assert np.isclose(out.taker_5.iloc[0], 0.01 - 2 * ll.FEE_PER_SIDE)
    assert np.isnan(out.taker_5.iloc[1])  # zero deviation: no trade
    assert np.isnan(out.move_5.iloc[-1])  # no future observation
