"""
Cross-venue funding carry: Injective vs Hyperliquid (research only).

Idea: hold opposite perp positions on the same coin on two venues so price
moves cancel, and collect the funding difference. If Injective funding is
above Hyperliquid's, short Injective and long Hyperliquid; else the reverse.

Rules (fixed before results were seen):
  - Daily decision at 00:00 UTC from the trailing 7-day mean of
    (Injective daily funding - Hyperliquid daily funding).
  - Hold the hedge in the direction of that sign if its annualized size
    exceeds HURDLE_APR, else stay flat.
  - P&L per day held: side * next-day funding difference.
  - Costs per change of one unit of hedge (both legs):
      Injective: measured taker half-spread (EXP006), fee ~0
      Hyperliquid: 0.045% taker fee + 0.01% half-spread (assumed)
  - Not modeled: basis between venue prices while held (mean-reverting,
    a few bp, see EXP005), margin/collateral on two venues, liquidation
    risk on either leg, and our own impact on thin Injective funding.

Reads strategy_lab/data/market_history.db only.
"""

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "market_history.db"
LOOKBACK_DAYS = 7
HURDLE_APR = 0.05
INJ_HALF_SPREAD = {"BTC": 0.000387, "ETH": 0.000373, "INJ": 0.001077,
                   "SOL": 0.002011}
DEFAULT_INJ_HALF_SPREAD = 0.00225
HL_COST_PER_SIDE = 0.00045 + 0.0001
# Injective spot half-spreads read 2026-11-10 (INJ/USDC 1 bp, WETH/USDC 5 bp).
SPOT_HALF_SPREAD = {"INJ": 0.00006, "ETH": 0.00026}


def load_daily_funding(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        f = pd.read_sql(
            "SELECT venue, symbol, funding_time, rate FROM funding "
            "WHERE venue IN ('INJECTIVE', 'HYPERLIQUID')", conn)
    finally:
        conn.close()
    f["day"] = pd.to_datetime(f.funding_time, unit="ms").dt.floor("D")
    hours = f.groupby(["venue", "symbol", "day"]).size()
    daily = f.groupby(["venue", "symbol", "day"]).rate.sum()
    # Complete days only (>= 23 hourly prints on each venue).
    daily = daily[hours >= 23]
    inj = daily.loc["INJECTIVE"].unstack("symbol")
    hl = daily.loc["HYPERLIQUID"].unstack("symbol")
    common = inj.index.intersection(hl.index)
    cols = inj.columns.intersection(hl.columns)
    return inj.loc[common, cols], hl.loc[common, cols]


def positions(diff):
    """+1 = short Injective / long Hyperliquid (collect diff),
    -1 = the reverse. Decided at day t from data through day t."""
    signal = diff.rolling(LOOKBACK_DAYS, min_periods=LOOKBACK_DAYS).mean()
    side = np.sign(signal)
    side[signal.abs() * 365 < HURDLE_APR] = 0.0
    return side.where(signal.notna())


def cost_per_change(columns):
    return pd.Series({s: INJ_HALF_SPREAD.get(s, DEFAULT_INJ_HALF_SPREAD)
                      + HL_COST_PER_SIDE for s in columns})


def run(inj, hl):
    diff = inj - hl
    side = positions(diff)
    held = side.fillna(0)
    change = held.diff().abs()
    change.iloc[0] = held.iloc[0].abs()
    pnl = held * diff.shift(-1) - change * cost_per_change(diff.columns)
    return side, pnl.shift(1).iloc[1:]   # book on the day funding is earned


def run_spot_perp(inj, symbols=tuple(SPOT_HALF_SPREAD)):
    """Single-venue cash-and-carry on Injective: long spot + short perp
    when trailing 7-day Injective funding exceeds HURDLE_APR, else flat.
    Long-only carry (spot cannot be shorted)."""
    funding = inj[list(symbols)]
    signal = funding.rolling(LOOKBACK_DAYS, min_periods=LOOKBACK_DAYS).mean()
    side = (signal * 365 > HURDLE_APR).astype(float).where(signal.notna())
    held = side.fillna(0)
    change = held.diff().abs()
    change.iloc[0] = held.iloc[0].abs()
    cost = pd.Series({sym: INJ_HALF_SPREAD[sym] + SPOT_HALF_SPREAD[sym]
                      for sym in symbols})
    pnl = held * funding.shift(-1) - change * cost
    return side, pnl.shift(1).iloc[1:]


def summary(pnl, side):
    rows = []
    for symbol in pnl.columns:
        p = pnl[symbol].dropna()
        held_days = int((side[symbol].shift(1).reindex(p.index).abs() > 0).sum())
        rows.append({
            "symbol": symbol, "days": len(p), "days_held": held_days,
            "apr_pct": round(p.mean() * 365 * 100, 1),
            "sharpe": round(p.mean() / p.std() * np.sqrt(365), 2) if p.std() > 0 else None,
            "worst_day_bp": round(p.min() * 1e4, 1),
            "switches": int((side[symbol].diff().abs() > 0).sum()),
        })
    return pd.DataFrame(rows).set_index("symbol")


def main():
    pd.set_option("display.width", 200)
    inj, hl = load_daily_funding()
    diff = inj - hl
    print(f"days {inj.index.min().date()} -> {inj.index.max().date()} ({len(inj)})")
    stats = pd.DataFrame({
        "inj_apr%": inj.mean() * 365 * 100,
        "hl_apr%": hl.mean() * 365 * 100,
        "diff_apr%": diff.mean() * 365 * 100,
        "diff_median_apr%": diff.median() * 365 * 100,
        "days_diff>0 %": (diff > 0).mean() * 100,
        "autocorr_1d": diff.apply(lambda s: s.autocorr(1)),
        "autocorr_7d_mean": diff.rolling(7).mean().apply(lambda s: s.autocorr(7)),
    }).round(2)
    print("Funding difference (Injective - Hyperliquid), annualized:")
    print(stats.to_string())
    print()
    side, pnl = run(inj, hl)
    print("Carry rule, net of entry/exit costs:")
    print(summary(pnl, side).to_string())
    half = pnl.index[len(pnl) // 2]
    for label, part in (("first half", pnl[pnl.index < half]),
                        ("second half", pnl[pnl.index >= half])):
        print(f"{label}: " + ", ".join(
            f"{s} {part[s].mean() * 365 * 100:+.0f}%" for s in pnl.columns))
    port = pnl.mean(axis=1)
    print(f"Equal-weight portfolio: APR {port.mean() * 365 * 100:.1f}%, "
          f"Sharpe {port.mean() / port.std() * np.sqrt(365):.2f}, "
          f"worst day {port.min() * 1e4:.1f} bp")
    print()
    side, pnl = run_spot_perp(inj)
    print("Injective spot-perp carry (long spot, short perp), net of costs:")
    print(summary(pnl, side).to_string())
    monthly = pnl.groupby(pnl.index.to_period("M")).sum() * 100
    print("Monthly carry, % of notional:")
    print(monthly.round(2).to_string())


if __name__ == "__main__":
    main()
