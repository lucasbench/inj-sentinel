"""
Cost-aware daily baselines on long-horizon history (research only).

Reads strategy_lab/data/market_history.db (see collectors/market_history.py).
Daily rebalancing, equal-weight across symbols, positions in {-1, 0, +1}.

Costs per unit of position change: Injective taker fee (0.05% per side)
plus half the measured average Injective spread. Funding: longs pay and
shorts receive the Hyperliquid hourly funding rate (used as a proxy for
Injective funding; venues differ). Before funding data exists, funding
is treated as zero and the period is flagged.

Strategies (kept deliberately few to limit data-snooping):
  BUY_HOLD   long every symbol
  TREND_N    sign of the trailing N-day return, N in {20, 60, 120}
  FUNDING_C  contrarian on 3-day mean funding: short when above its
             expanding 80th percentile, long when below the 20th
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "market_history.db"
FEE_PER_SIDE_PCT = 0.05
INJECTIVE_SPREAD_PCT = {  # measured averages, sentinel_history.db 2026-11
    "BTC": 0.081, "ETH": 0.075, "INJ": 0.217, "BNB": 0.226, "SOL": 0.402,
}
DEFAULT_SPREAD_PCT = 0.45
MIN_HISTORY_DAYS = 120
TARGET_DAILY_VOL = 0.01  # 1% per symbol per day (~19% annualised)


def load_daily(conn):
    candles = pd.read_sql(
        "SELECT symbol, open_time, close FROM candles "
        "WHERE venue='OKX' AND interval='1h'", conn)
    candles["day"] = pd.to_datetime(candles.open_time, unit="ms").dt.floor("D")
    close = (candles.sort_values("open_time")
             .groupby(["day", "symbol"]).close.last().unstack())
    # Drop the last (possibly incomplete) day.
    close = close.iloc[:-1]

    funding = pd.read_sql(
        "SELECT symbol, funding_time, rate FROM funding "
        "WHERE venue='HYPERLIQUID'", conn)
    funding["day"] = pd.to_datetime(funding.funding_time, unit="ms").dt.floor("D")
    daily_funding = funding.groupby(["day", "symbol"]).rate.sum().unstack()
    daily_funding = daily_funding.reindex(index=close.index, columns=close.columns)
    return close, daily_funding


def cost_per_change(columns):
    return pd.Series({
        s: (FEE_PER_SIDE_PCT + INJECTIVE_SPREAD_PCT.get(s, DEFAULT_SPREAD_PCT) / 2) / 100
        for s in columns
    })


def run(position, close, funding):
    """position decided at day t close, held over day t+1."""
    ret = close.pct_change().shift(-1)
    held = position.where(close.notna() & ret.notna())
    turnover = held.fillna(0).diff().abs().fillna(held.abs().fillna(0))
    pnl = (held * ret
           - turnover * cost_per_change(close.columns)
           - held * funding.shift(-1).fillna(0))
    active = held.notna() & (held != 0)
    daily = pnl.where(held.notna()).sum(axis=1) / held.notna().sum(axis=1).clip(lower=1)
    return daily.dropna(), turnover.where(held.notna()).sum(axis=1), active


def summarize(daily):
    if daily.empty:
        return {}
    equity = (1 + daily).cumprod()
    years = len(daily) / 365
    return {
        "days": len(daily),
        "cagr_pct": round((equity.iloc[-1] ** (1 / years) - 1) * 100, 1) if years > 0 else None,
        "sharpe": round(daily.mean() / daily.std() * np.sqrt(365), 2) if daily.std() > 0 else None,
        "max_dd_pct": round(((equity / equity.cummax()) - 1).min() * 100, 1),
    }


def strategies(close, funding):
    eligible = close.notna().cumsum() >= MIN_HISTORY_DAYS
    out = {"BUY_HOLD": pd.DataFrame(1.0, index=close.index, columns=close.columns)}
    for n in (20, 60, 120):
        out[f"TREND_{n}"] = np.sign(close / close.shift(n) - 1)
    f3 = funding.rolling(3, min_periods=3).mean()
    hi = f3.expanding(min_periods=90).quantile(0.8).shift(1)
    lo = f3.expanding(min_periods=90).quantile(0.2).shift(1)
    contrarian = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    contrarian[f3 > hi] = -1.0
    contrarian[f3 < lo] = 1.0
    out["FUNDING_C"] = contrarian.where(f3.notna())
    # Post-hoc mirror of FUNDING_C, added after seeing it lose in every
    # year. Labelled as such: it must be validated forward before use.
    out["FUNDING_M_POSTHOC"] = -out["FUNDING_C"]
    # Standard volatility targeting (fixed a priori, not tuned): scale
    # each position to TARGET_DAILY_VOL using trailing 20-day volatility,
    # never above 1x.
    vol = close.pct_change().rolling(20, min_periods=20).std()
    scale = (TARGET_DAILY_VOL / vol).clip(upper=1.0)
    for n in (60, 120):
        out[f"TREND_{n}_VT"] = out[f"TREND_{n}"] * scale
    return {k: v.where(eligible) for k, v in out.items()}


def main():
    with sqlite3.connect(DB_PATH) as conn:
        close, funding = load_daily(conn)
    print(f"daily bars {close.index.min().date()} -> {close.index.max().date()}, "
          f"symbols {list(close.columns)}")
    print(f"funding available from {funding.dropna(how='all').index.min().date()}")
    rows = []
    for name, position in strategies(close, funding).items():
        daily, _, _ = run(position, close, funding)
        rows.append({"strategy": name, "period": "ALL", **summarize(daily)})
        for year, chunk in daily.groupby(daily.index.year):
            rows.append({"strategy": name, "period": str(year), **summarize(chunk)})
    table = pd.DataFrame(rows)
    print(table.pivot(index="strategy", columns="period", values="sharpe").to_string())
    print()
    print(table[table.period == "ALL"].to_string(index=False))


if __name__ == "__main__":
    main()
