"""
FC2-TREND forward evaluator (research only; never places orders).

Frozen spec: strategy_lab/research/FC2_FROZEN_SPEC.md. Do not change the
constants below based on forward results; a change is a new candidate.

Reads strategy_lab/data/market_history.db only (OKX hourly candles and
Hyperliquid funding). Run with --update to fetch new data first via the
research collector, which never touches sentinel_history.db.

    .venv\\Scripts\\python.exe strategy_lab\\research\\fc2_trend.py --update
"""

import argparse
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "strategy_lab" / "data" / "market_history.db"
COLLECTOR = ROOT / "strategy_lab" / "collectors" / "market_history.py"

# ---- Frozen spec (2026-11-10) ----
SYMBOLS = ("BTC", "ETH")
LOOKBACK_DAYS = 60
VOL_WINDOW_DAYS = 20
TARGET_DAILY_VOL = 0.01
MAX_ABS_POSITION = 1.0
REBALANCE_BAND = 0.25            # trade only if |target - held| > band
MAKER_COST_PER_SIDE = {"BTC": 0.000173, "ETH": 0.000275}  # EXP006, 5-min wait
FORWARD_START = pd.Timestamp("2026-11-11")   # first day whose return counts
REVIEW_AFTER_DAYS = 180
KILL_DRAWDOWN = -0.30            # stop if forward drawdown exceeds backtest worst (-29.8%)


def load_daily(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        marks = ",".join("?" * len(SYMBOLS))
        candles = pd.read_sql(
            f"""SELECT symbol, open_time, close FROM candles
                WHERE venue='OKX' AND interval='1h' AND symbol IN ({marks})""",
            conn, params=SYMBOLS)
        funding = pd.read_sql(
            f"""SELECT symbol, funding_time, rate FROM funding
                WHERE venue='HYPERLIQUID' AND symbol IN ({marks})""",
            conn, params=SYMBOLS)
    finally:
        conn.close()
    candles["day"] = pd.to_datetime(candles.open_time, unit="ms").dt.floor("D")
    counts = candles.groupby(["day", "symbol"]).size().unstack()
    close = (candles.sort_values("open_time")
             .groupby(["day", "symbol"]).close.last().unstack())
    # Keep only complete UTC days (24 hourly bars for every symbol).
    close = close[(counts == 24).all(axis=1)]
    funding["day"] = pd.to_datetime(funding.funding_time, unit="ms").dt.floor("D")
    daily_funding = (funding.groupby(["day", "symbol"]).rate.sum().unstack()
                     .reindex(index=close.index, columns=close.columns))
    return close[list(SYMBOLS)], daily_funding[list(SYMBOLS)]


def target_positions(close):
    """Target at day t close, from data up to and including day t."""
    momentum = np.sign(close / close.shift(LOOKBACK_DAYS) - 1)
    vol = close.pct_change().rolling(VOL_WINDOW_DAYS,
                                     min_periods=VOL_WINDOW_DAYS).std()
    scale = (TARGET_DAILY_VOL / vol).clip(upper=MAX_ABS_POSITION)
    return momentum * scale


def apply_band(target):
    """Held position: move to target only when it differs by > band."""
    held = target.copy() * np.nan
    for symbol in target.columns:
        current = 0.0
        values = []
        for value in target[symbol].to_numpy():
            if np.isnan(value):
                values.append(np.nan)
                continue
            if abs(value - current) > REBALANCE_BAND or \
                    (np.sign(value) != np.sign(current) and value != 0):
                current = value
            values.append(current)
        held[symbol] = values
    return held


def ledger(close, funding):
    """Daily P&L per symbol: position held at day t close earns day t+1's
    return, pays maker cost on changes at t, and pays/receives day t+1
    funding (longs pay positive funding)."""
    held = apply_band(target_positions(close))
    ret_next = close.pct_change().shift(-1)
    change = held.fillna(0).diff().abs()
    change.iloc[0] = held.iloc[0].abs().fillna(0)
    cost = change * pd.Series(MAKER_COST_PER_SIDE)
    pnl = held * ret_next - cost - held * funding.shift(-1).fillna(0)
    # Book P&L on the day the return is realized (t+1).
    pnl = pnl.shift(1)
    portfolio = pnl.mean(axis=1, skipna=True).where(held.shift(1).notna().any(axis=1))
    return held, portfolio.dropna()


def max_drawdown(daily):
    """Worst fall from peak, counting the starting equity of 1.0."""
    equity = np.concatenate([[1.0], (1 + daily).cumprod().to_numpy()])
    return float((equity / np.maximum.accumulate(equity) - 1).min())


def summarize(daily):
    if len(daily) < 2:
        return {"days": len(daily)}
    equity = (1 + daily).cumprod()
    std = daily.std()
    return {
        "days": len(daily),
        "total_pct": float(round((equity.iloc[-1] - 1) * 100, 2)),
        "sharpe": float(round(daily.mean() / std * np.sqrt(365), 2)) if std > 0 else None,
        "max_dd_pct": round(max_drawdown(daily) * 100, 1),
    }


def verdict(forward):
    if forward.empty:
        return "PENDING (no forward days yet)"
    drawdown = max_drawdown(forward)
    if drawdown <= KILL_DRAWDOWN:
        return f"STOP (forward drawdown {drawdown:.1%} beyond {KILL_DRAWDOWN:.0%})"
    if len(forward) < REVIEW_AFTER_DAYS:
        return f"PENDING ({len(forward)}/{REVIEW_AFTER_DAYS} days)"
    return "REVIEW DUE (compare with backtest; see spec)"


def update_data():
    subprocess.run([sys.executable, str(COLLECTOR), "--symbols", *SYMBOLS],
                   check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true",
                        help="fetch new OKX candles and funding first")
    args = parser.parse_args()
    if args.update:
        update_data()

    close, funding = load_daily()
    held, daily = ledger(close, funding)
    last_day = close.index.max()
    print(f"FC2-TREND  data through {last_day.date()} (complete UTC days)")
    print("Position to hold now (fraction of equity per symbol, after band):")
    latest = held.iloc[-1]
    target = target_positions(close).iloc[-1]
    for symbol in SYMBOLS:
        print(f"  {symbol}: hold {latest[symbol]:+.3f}  (raw target {target[symbol]:+.3f})")

    backtest = daily[daily.index < FORWARD_START]
    forward = daily[daily.index >= FORWARD_START]
    print(f"Backtest reference (not evidence): {summarize(backtest)}")
    print(f"Forward since {FORWARD_START.date()}: {summarize(forward)}")
    print(f"Verdict: {verdict(forward)}")
    stale = (pd.Timestamp.now(tz="UTC").tz_localize(None).floor("D") - last_day).days
    if stale > 1:
        print(f"WARNING: data is {stale} days old; run with --update")


if __name__ == "__main__":
    main()
