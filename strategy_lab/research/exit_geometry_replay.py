"""
Replay closed paper-trade entries against recorded MARK price
paths under alternative exit geometries (stop %, reward:risk,
maximum holding time), with round-trip fees and gap-through stop
fills. Research only: opens the production database read-only.

Usage:
    .venv\\Scripts\\python.exe strategy_lab\\research\\exit_geometry_replay.py
"""

import itertools
import sqlite3

import numpy as np
import pandas as pd

DB_URI = "file:sentinel_history.db?mode=ro"
ROUND_TRIP_FEE_PCT = 0.10
MAX_HORIZON_SECONDS = 6 * 3600
TRAIN_FRACTION = 0.6


def load(conn):
    trades = pd.read_sql(
        """
        SELECT id, symbol, direction, opened_at, entry_price
        FROM paper_trades
        WHERE status = 'CLOSED'
        ORDER BY opened_at
        """,
        conn,
    )
    paths = {}
    for row in trades.itertuples():
        paths[row.id] = pd.read_sql(
            """
            SELECT observed_at, price
            FROM market_price_observations
            WHERE symbol = ? AND price_source = 'MARK'
              AND observed_at BETWEEN ? AND ?
            ORDER BY observed_at
            """,
            conn,
            params=(row.symbol, row.opened_at,
                    row.opened_at + MAX_HORIZON_SECONDS),
        ).values
    keep = trades.id.map(lambda i: len(paths[i]) > 10)
    return trades[keep].reset_index(drop=True), paths


def simulate(trade, path, stop, rr, max_hours, flip):
    elapsed = path[:, 0] - trade.opened_at
    sign = 1 if trade.direction == "LONG" else -1
    if flip:
        sign = -sign
    ret = sign * (path[:, 1] / trade.entry_price - 1) * 100
    ret = ret[elapsed <= max_hours * 3600]
    if len(ret) == 0:
        return np.nan
    stop_hits = np.flatnonzero(ret <= -stop)
    target_hits = np.flatnonzero(ret >= stop * rr)
    first_stop = stop_hits[0] if len(stop_hits) else None
    first_target = target_hits[0] if len(target_hits) else None
    if first_stop is None and first_target is None:
        outcome = ret[-1]
    elif first_target is None or (
        first_stop is not None and first_stop <= first_target
    ):
        outcome = min(-stop, ret[first_stop])
    else:
        outcome = stop * rr
    return (outcome - ROUND_TRIP_FEE_PCT) / stop


def main():
    with sqlite3.connect(DB_URI, uri=True) as conn:
        trades, paths = load(conn)
    split = int(len(trades) * TRAIN_FRACTION)
    rows = []
    grid = itertools.product(
        [0.5, 1, 1.5, 2, 3], [1, 1.5, 2, 3], [1, 2, 4, 6], [False, True]
    )
    for stop, rr, hours, flip in grid:
        r = np.array([
            simulate(t, paths[t.id], stop, rr, hours, flip)
            for t in trades.itertuples()
        ])
        rows.append({
            "stop_pct": stop, "rr": rr, "max_hours": hours, "flip": flip,
            "train_R": np.nanmean(r[:split]), "test_R": np.nanmean(r[split:]),
        })
    result = pd.DataFrame(rows)
    result["worst_R"] = result[["train_R", "test_R"]].min(axis=1)
    print(f"trades replayed: {len(trades)} (train {split})")
    print(result.sort_values("worst_R", ascending=False)
          .head(15).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
