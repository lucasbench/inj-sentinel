"""
Forward evaluation of the frozen FC1 candidates (see FC1_FROZEN_SPEC.md).

Recomputes every eligible forward trade from recorded MARK prices on each
run, so it is deterministic and needs no ledger. Research only: the
production database is opened read-only and nothing is written unless
--json is given.
"""

import argparse
import json
import math
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

DB_URI = "file:sentinel_history.db?mode=ro"
BAR_SECONDS = 300
FORWARD_START = 1794272400  # 2026-11-10 01:00:00 UTC
WARMUP_SECONDS = 4 * 86400
FFILL_LIMIT_BARS = 3
Z_WINDOW_BARS = 864
Z_MIN_BARS = 288
FEE_PCT = 0.10
SPREAD_PCT = {"BTC": 0.081, "ETH": 0.075, "INJ": 0.217, "SOL": 0.402}
MIN_TRADES = 30
MIN_T_STAT = 2.0


@dataclass(frozen=True)
class Candidate:
    id: str
    mode: str  # "mom" or "rev"
    lookback: int
    hold: int
    z_threshold: float


CANDIDATES = (
    Candidate("FC1-MOM", "mom", 12, 48, 2.0),
    Candidate("FC1-REV", "rev", 144, 144, 1.0),
)


def load_prices(conn, symbols, since):
    frames = {}
    for symbol in symbols:
        rows = conn.execute(
            """
            SELECT (observed_at / ?) * ? AS bar, AVG(price)
            FROM market_price_observations
            WHERE symbol = ? AND price_source = 'MARK'
              AND observed_at >= ?
            GROUP BY bar
            """,
            (BAR_SECONDS, BAR_SECONDS, symbol, since),
        ).fetchall()
        if rows:
            frames[symbol] = pd.Series(dict(rows), dtype=float)
    return pd.DataFrame(frames)


def to_grid(prices):
    if prices.empty:
        return prices
    grid = np.arange(
        prices.index.min(), prices.index.max() + BAR_SECONDS, BAR_SECONDS
    )
    return prices.reindex(grid).ffill(limit=FFILL_LIMIT_BARS)


def evaluate_candidate(prices, candidate, start=FORWARD_START):
    """Return a DataFrame of forward trades for one candidate.

    prices: DataFrame indexed by bar epoch on a regular 300s grid,
    one column per symbol.
    """
    log_price = np.log(prices)
    move = log_price - log_price.shift(candidate.lookback)
    vol = move.rolling(Z_WINDOW_BARS, min_periods=Z_MIN_BARS).std()
    z = move / vol
    signal = np.sign(move).where(z.abs() > candidate.z_threshold, 0.0)
    if candidate.mode == "rev":
        signal = -signal
    forward = log_price.shift(-candidate.hold) - log_price

    bars = prices.index
    eligible = (bars >= start) & ((bars // BAR_SECONDS) % candidate.hold == 0)

    trades = []
    for bar in bars[eligible]:
        for symbol in prices.columns:
            side = signal.at[bar, symbol]
            ret = forward.at[bar, symbol]
            if not side or pd.isna(side) or pd.isna(ret):
                continue
            gross = side * (math.exp(ret) - 1) * 100
            cost = FEE_PCT + SPREAD_PCT.get(symbol, 0.0)
            trades.append({
                "candidate": candidate.id,
                "symbol": symbol,
                "entry_bar": int(bar),
                "exit_bar": int(bar + candidate.hold * BAR_SECONDS),
                "side": "LONG" if side > 0 else "SHORT",
                "gross_pct": gross,
                "net_pct": gross - cost,
            })
    return pd.DataFrame(trades, columns=[
        "candidate", "symbol", "entry_bar", "exit_bar",
        "side", "gross_pct", "net_pct",
    ])


def verdict(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "verdict": "PENDING"}
    net = trades.net_pct
    mean = float(net.mean())
    std = float(net.std(ddof=1)) if n > 1 else float("nan")
    t_stat = mean / (std / math.sqrt(n)) if n > 1 and std > 0 else float("nan")
    if n < MIN_TRADES:
        status = "PENDING"
    elif mean > 0 and t_stat >= MIN_T_STAT:
        status = "PASS"
    else:
        status = "FAIL"
    return {
        "n": n,
        "mean_net_pct": round(mean, 4),
        "win_rate": round(float((net > 0).mean()), 4),
        "t_stat": None if math.isnan(t_stat) else round(t_stat, 3),
        "by_symbol": trades.symbol.value_counts().to_dict(),
        "verdict": status,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", help="write the report to this path")
    args = parser.parse_args()

    with sqlite3.connect(DB_URI, uri=True) as conn:
        prices = to_grid(load_prices(
            conn, list(SPREAD_PCT), FORWARD_START - WARMUP_SECONDS
        ))

    report = {"forward_start": FORWARD_START, "candidates": {}}
    for candidate in CANDIDATES:
        trades = evaluate_candidate(prices, candidate)
        report["candidates"][candidate.id] = verdict(trades)

    print(json.dumps(report, indent=2))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)


if __name__ == "__main__":
    main()
