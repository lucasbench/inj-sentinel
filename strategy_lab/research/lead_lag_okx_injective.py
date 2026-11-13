"""
Does Injective lag OKX, by more than it costs to trade? (research only)

Inputs (both opened read-only):
  - sentinel_history.db, table position_price_integrity_history:
    Injective best bid / ask, sampled about every 15-35 seconds.
  - strategy_lab/data/market_history.db: OKX 1-minute candles.

Method (fixed before results were seen):
  - OKX reference at Injective observation time t = close of the last OKX
    1-minute candle that had fully closed by t (no look-ahead; the
    reference is 0-60 s old).
  - basis_t     = ln(Injective mid / OKX reference)
  - deviation_t = basis_t - median basis over the previous 60 minutes
    (removes the persistent venue offset; uses past data only).
  - Outcome at horizon h in {1, 5, 15} minutes, using the first Injective
    observation at or after t + h:
      move   = ln(mid_{t+h} / mid_t)        (does Injective close the gap?)
      taker  = trade against the deviation at t (buy at ask if Injective is
               cheap, sell at bid if rich), exit at the opposite side at
               t + h, minus 0.05% fee per side.
  - Report by bucket of |deviation| / current spread, and separately for
    the first and second half of the period.
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SENTINEL_DB = ROOT / "sentinel_history.db"
HISTORY_DB = ROOT / "strategy_lab" / "data" / "market_history.db"
SYMBOLS = ("BTC", "ETH", "INJ", "SOL")
FEE_PER_SIDE = 0.0005
HORIZONS_MIN = (1, 5, 15)
BASIS_WINDOW = "60min"
MIN_BASIS_OBS = 30
MAX_OUTCOME_DELAY_S = 120   # outcome observation must be within 2 min of t+h
BUCKETS = (0.0, 0.5, 1.0, 2.0, np.inf)


def load_injective(symbol, db_path=SENTINEL_DB):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    try:
        frame = pd.read_sql(
            """SELECT observed_at, best_bid, best_ask
               FROM position_price_integrity_history
               WHERE symbol = ? AND integrity_status = 'VALID'
                 AND best_bid > 0 AND best_ask > best_bid
               ORDER BY observed_at""",
            conn, params=(symbol,))
    finally:
        conn.close()
    frame = frame.drop_duplicates("observed_at", keep="last")
    frame["t"] = pd.to_datetime(frame.observed_at, unit="s")
    frame["mid"] = (frame.best_bid + frame.best_ask) / 2
    frame["spread"] = frame.best_ask / frame.best_bid - 1
    return frame.set_index("t")


def load_okx_minutes(symbol, db_path=HISTORY_DB):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        frame = pd.read_sql(
            """SELECT open_time, close FROM candles
               WHERE venue='OKX' AND symbol=? AND interval='1m'
               ORDER BY open_time""",
            conn, params=(symbol,))
    finally:
        conn.close()
    # Usable from the moment the candle closes.
    frame["available_at"] = pd.to_datetime(frame.open_time + 60_000, unit="ms")
    return frame[["available_at", "close"]]


def attach_reference(inj, okx):
    """Add okx_ref: close of the last candle closed at or before t."""
    left = inj.reset_index().sort_values("t")
    okx = okx.sort_values("available_at")
    # pandas refuses to merge timestamps stored at different resolutions
    # (seconds on one side, milliseconds on the other).
    left["t"] = left["t"].astype("datetime64[ns]")
    okx = okx.assign(available_at=okx["available_at"].astype("datetime64[ns]"))
    merged = pd.merge_asof(left, okx,
                           left_on="t", right_on="available_at",
                           direction="backward",
                           tolerance=pd.Timedelta(seconds=120))
    merged = merged.rename(columns={"close": "okx_ref"}).set_index("t")
    return merged.drop(columns=["available_at"])


def add_deviation(frame):
    frame = frame.copy()
    frame["basis"] = np.log(frame.mid / frame.okx_ref)
    past = frame.basis.shift(1)
    frame["basis_med"] = past.rolling(BASIS_WINDOW, min_periods=MIN_BASIS_OBS).median()
    frame["deviation"] = frame.basis - frame.basis_med
    return frame


def add_outcomes(frame, horizons=HORIZONS_MIN):
    frame = frame.copy()
    times = frame.index.values
    for h in horizons:
        target = times + np.timedelta64(h * 60, "s")
        idx = np.searchsorted(times, target, side="left")
        valid = idx < len(times)
        idx_c = np.where(valid, idx, len(times) - 1)
        delay = (times[idx_c] - target) / np.timedelta64(1, "s")
        valid &= delay <= MAX_OUTCOME_DELAY_S
        fut_mid = np.where(valid, frame.mid.values[idx_c], np.nan)
        fut_bid = np.where(valid, frame.best_bid.values[idx_c], np.nan)
        fut_ask = np.where(valid, frame.best_ask.values[idx_c], np.nan)
        frame[f"move_{h}"] = np.log(fut_mid / frame.mid.values)
        side = -np.sign(frame.deviation.values)   # +1 buy when cheap
        long_pnl = fut_bid / frame.best_ask.values - 1
        short_pnl = frame.best_bid.values / fut_ask - 1
        frame[f"taker_{h}"] = np.where(side > 0, long_pnl,
                                       np.where(side < 0, short_pnl, np.nan)) \
            - 2 * FEE_PER_SIDE
    return frame


def bucket_table(frame, horizons=HORIZONS_MIN):
    data = frame.dropna(subset=["deviation"]).copy()
    data["ratio"] = data.deviation.abs() / data.spread
    data["bucket"] = pd.cut(data.ratio, BUCKETS, right=False)
    rows = []
    for bucket, chunk in data.groupby("bucket", observed=True):
        row = {"dev/spread": str(bucket), "n": len(chunk),
               "mean_|dev|_bp": round(chunk.deviation.abs().mean() * 1e4, 2),
               "mean_spread_bp": round(chunk.spread.mean() * 1e4, 2)}
        for h in horizons:
            move = chunk[f"move_{h}"]
            # Reversion: share of the deviation closed by Injective's move.
            closed = (-move * np.sign(chunk.deviation)).dropna()
            taker = chunk[f"taker_{h}"].dropna()
            row[f"closed_{h}m_bp"] = round(closed.mean() * 1e4, 2)
            row[f"taker_{h}m_bp"] = round(taker.mean() * 1e4, 2)
            row[f"taker_{h}m_t"] = round(
                taker.mean() / (taker.std() / np.sqrt(len(taker))), 1) \
                if len(taker) > 2 and taker.std() > 0 else None
        rows.append(row)
    return pd.DataFrame(rows)


def regression_slope(frame, h):
    data = frame[["deviation", f"move_{h}"]].dropna()
    if len(data) < 10:
        return None
    x, y = data.deviation.values, data[f"move_{h}"].values
    return float(np.polyfit(x, y, 1)[0])


def analyze(symbol):
    inj = load_injective(symbol)
    okx = load_okx_minutes(symbol)
    frame = add_outcomes(add_deviation(attach_reference(inj, okx)))
    frame = frame.dropna(subset=["okx_ref"])
    return frame


def main():
    pd.set_option("display.width", 200)
    for symbol in SYMBOLS:
        frame = analyze(symbol)
        if frame.empty:
            print(f"{symbol}: no overlapping data")
            continue
        print(f"=== {symbol}: {len(frame)} Injective observations "
              f"{frame.index.min()} -> {frame.index.max()}, "
              f"median spread {frame.spread.median() * 1e4:.1f} bp, "
              f"basis std {frame.deviation.std() * 1e4:.1f} bp")
        print("slope of Injective move on deviation (−1 = full catch-up): " +
              ", ".join(f"{h}m {regression_slope(frame, h):+.2f}"
                        for h in HORIZONS_MIN))
        print(bucket_table(frame).to_string(index=False))
        half = frame.index.min() + (frame.index.max() - frame.index.min()) / 2
        for label, part in (("first half", frame[frame.index < half]),
                            ("second half", frame[frame.index >= half])):
            table = bucket_table(part)
            top = table[table["dev/spread"].str.startswith("[2.0")]
            if not top.empty:
                print(f"  {label}, |dev| >= 2x spread: n={int(top.n.iloc[0])}, "
                      f"taker 5m {top['taker_5m_bp'].iloc[0]} bp "
                      f"(t={top['taker_5m_t'].iloc[0]})")
        print()


if __name__ == "__main__":
    main()
