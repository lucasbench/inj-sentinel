"""
EXP008: the FC3 carry rule on 4.5 years of Injective funding.

Joins the legacy USDT-perp funding (venue INJECTIVE_USDT, 2021 -> May 2026)
with the current USDC-perp funding (venue INJECTIVE, May 2026 -> now) and
runs the frozen FC3 rule per asset:

  hold the hedged short (long spot + short perp) on day t when the mean
  daily funding of the 7 complete days before t, annualized, exceeds 5%.

Nothing is tuned. Costs are the INJ round trip measured by the FC3 book
sampler (entry 0.363%, exit 0.129% of notional). Other assets have no
usable Injective spot market, so their rows are "if it were hedgeable at
INJ's cost": an upper bound, not a tradable result.

Also measures INJ price spikes (OKX 1h candles) against the short's
liquidation distance at 2x, the main risk the funding numbers leave out.

Read-only on market_history.db; never touches sentinel_history.db.

    .venv\\Scripts\\python.exe strategy_lab\\research\\carry_history.py
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "market_history.db"
SYMBOLS = ("INJ", "ETH", "BTC", "BNB", "SOL", "XRP", "TIA", "SUI")
LOOKBACK_DAYS = 7          # FC3 frozen
HURDLE_APR = 0.05          # FC3 frozen
ENTRY_COST = 0.00363       # FC3 book samples, median, INJ
EXIT_COST = 0.00129
LIQUIDATION_RISE = 1.5 / 1.02 - 1    # short at 2x, 2% maintenance: ~+47%
REBALANCE_RISE = 0.125               # leverage reaches 3x (FC3 rebalance band)


def load_daily(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        f = pd.read_sql("SELECT venue, symbol, funding_time, rate FROM funding "
                        "WHERE venue IN ('INJECTIVE', 'INJECTIVE_USDT')", conn)
    finally:
        conn.close()
    f["day"] = pd.to_datetime(f.funding_time, unit="ms").dt.floor("D")
    g = f.groupby(["venue", "symbol", "day"]).rate
    daily = g.sum()[g.size() >= 23]          # complete days only
    out = {}
    for symbol in SYMBOLS:
        def series(venue):
            try:
                return daily.xs((venue, symbol), level=("venue", "symbol"))
            except KeyError:
                return pd.Series(dtype=float)
        legacy, current = series("INJECTIVE_USDT"), series("INJECTIVE")
        if len(current):
            legacy = legacy[legacy.index < current.index.min()]
        out[symbol] = pd.concat([legacy, current]).sort_index()
    return out


def fc3_rule(daily, hurdle=HURDLE_APR, entry=ENTRY_COST, exit_=EXIT_COST):
    """Daily P&L (fraction of hedged notional) of the frozen FC3 rule."""
    days = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    d = daily.reindex(days)
    # Signal needs 7 complete days; a gap leaves the signal undefined (flat).
    signal = d.shift(1).rolling(LOOKBACK_DAYS, min_periods=LOOKBACK_DAYS).mean() * 365
    held = (signal > hurdle).astype(float)
    change = held.diff().fillna(held)
    cost = change.clip(lower=0) * entry + (-change).clip(lower=0) * exit_
    pnl = held * d.fillna(0) - cost
    return pd.DataFrame({"funding": d, "held": held, "pnl": pnl,
                         "entries": change.clip(lower=0)})


def yearly(frame):
    rows = []
    for year, y in frame.groupby(frame.index.year):
        held = y.held.sum()
        rows.append({
            "year": year,
            "days": len(y),
            "held": int(held),
            "funding_apr": y.funding.mean() * 365 * 100,
            "rule_return": y.pnl.sum() * 100,
            "apr_held": (y.pnl.sum() / held * 365 * 100) if held else 0.0,
            "entries": int(y.entries.sum()),
            "worst_30d": y.pnl.rolling(30).sum().min() * 100,
        })
    return pd.DataFrame(rows).set_index("year")


def spike_risk(db_path=DB_PATH, symbol="INJ"):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        c = pd.read_sql("SELECT open_time, high, close FROM candles WHERE venue='OKX' "
                        "AND symbol=? AND interval='1h' ORDER BY open_time", conn,
                        params=(symbol,))
    finally:
        conn.close()
    c.index = pd.to_datetime(c.open_time, unit="ms")
    # Rebalance happens once a day at ~01:30 UTC; the worst case for the short
    # is the highest price in the next 24h relative to that rebalance price.
    anchor = c.close[c.index.hour == 1]
    worst = []
    for t, price in anchor.items():
        window = c.high[(c.index > t) & (c.index <= t + pd.Timedelta(hours=24))]
        if len(window):
            worst.append(window.max() / price - 1)
    worst = pd.Series(worst)
    return {
        "since": str(c.index.min().date()),
        "days": len(worst),
        "max_24h_rise_pct": worst.max() * 100,
        "days_over_rebalance": int((worst > REBALANCE_RISE).sum()),
        "days_over_25pct": int((worst > 0.25).sum()),
        "days_over_liquidation": int((worst > LIQUIDATION_RISE).sum()),
    }


def main():
    pd.set_option("display.width", 140)
    data = load_daily()
    print("EXP008  FC3 rule (7-day mean > 5%/yr) on Injective funding, legacy USDT + USDC perps")
    print(f"Costs: entry {ENTRY_COST:.3%}, exit {EXIT_COST:.3%} of notional (INJ, measured)\n")
    summary = []
    for symbol in SYMBOLS:
        daily = data[symbol]
        if len(daily) < 30:
            continue
        frame = fc3_rule(daily)
        years = len(frame) / 365
        held = frame.held.sum()
        summary.append({
            "symbol": symbol,
            "from": str(frame.index.min().date()),
            "years": round(years, 1),
            "funding_apr": frame.funding.mean() * 365 * 100,
            "pos_days_pct": (frame.funding > 0).mean() * 100,
            "held_pct": held / len(frame) * 100,
            "rule_apr": frame.pnl.sum() / years * 100,
            "apr_held": frame.pnl.sum() / held * 365 * 100 if held else 0,
            "entries": int(frame.entries.sum()),
            "worst_30d": frame.pnl.rolling(30).sum().min() * 100,
            "losing_months": int((frame.pnl.resample("MS").sum() < 0).sum()),
            "months": int(frame.pnl.resample("MS").sum().size),
        })
        if symbol in ("INJ", "ETH", "BTC"):
            print(f"--- {symbol} by year (rule_return = % of notional earned that year) ---")
            print(yearly(frame).round(2).to_string(), "\n")
    print("--- All assets (rule_apr = per year over the whole period, on notional) ---")
    print(pd.DataFrame(summary).set_index("symbol").round(1).to_string())
    print("\nOnly INJ has a usable Injective spot hedge; other rows are upper bounds.\n")
    print("--- INJ price spikes vs the 2x short (OKX 1h, 24h after each daily rebalance) ---")
    print(spike_risk())


if __name__ == "__main__":
    main()
