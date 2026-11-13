import sqlite3
import time
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

PRODUCTION = Path("sentinel_history.db")
LEDGER = Path("strategy_lab/ml/h1_forward_research.db")

START = 1791849600  # 2026-10-13 00:00:00 UTC
HORIZON = 900
MAX_DELAY = 120
COST_PCT = 0.10

def main():
    source = sqlite3.connect(
        f"file:{PRODUCTION}?mode=ro",
        uri=True
    )
    research = sqlite3.connect(LEDGER)

    try:
        # A new machine has no ledger yet. This leaves an existing
        # ledger untouched.
        research.execute("""
            CREATE TABLE IF NOT EXISTS h1_signals (
                symbol TEXT NOT NULL,
                window_end INTEGER NOT NULL,
                window_change_pct REAL,
                trade_count INTEGER,
                detected_at INTEGER,
                status TEXT NOT NULL,
                entry_observed_at INTEGER,
                entry_price REAL,
                exit_observed_at INTEGER,
                exit_price REAL,
                gross_return_pct REAL,
                net_return_pct REAL,
                evaluated_at INTEGER,
                PRIMARY KEY (symbol, window_end)
            )
        """)

        # Record every qualifying signal, even if prices are missing.
        signals = source.execute("""
            SELECT symbol, window_end, price_change_pct, trade_count
            FROM market_windows
            WHERE window_end >= ?
              AND price_change_pct >= 1.0
              AND trade_count > 0
        """, (START,)).fetchall()

        inserted = 0

        for symbol, end, change, count in signals:
            # The spec limits how late the MARK entry and exit prices
            # may be, not how late this script notices the signal.
            # Prices are recorded independently by the scanner, so a
            # signal found late is evaluated on the same prices as one
            # found on time. detected_at keeps the detection delay.
            detected_at = int(time.time())
            status = "PENDING"

            result = research.execute("""
                INSERT OR IGNORE INTO h1_signals (
                    symbol, window_end, window_change_pct,
                    trade_count, detected_at, status
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                symbol, end, change, count, detected_at, status
            ))

            inserted += result.rowcount

        # Earlier versions marked signals found more than MAX_DELAY
        # seconds after the window closed as LATE_DETECTION and never
        # evaluated them. With a five-minute schedule that was most
        # signals. Put them back in the queue.
        requeued = research.execute("""
            UPDATE h1_signals
            SET status = 'PENDING'
            WHERE status = 'LATE_DETECTION'
        """).rowcount

        research.commit()

        pending = research.execute("""
            SELECT symbol, window_end
            FROM h1_signals
            WHERE status = 'PENDING'
        """).fetchall()

        if not pending:
            print("New signals:", inserted)
            print("Re-queued late detections:", requeued)
            print("Pending signals: 0")
            print("Evaluation complete")
            return

        # Fetch MARK prices only for symbols with pending signals.
        symbols = sorted(set(symbol for symbol, _ in pending))
        prices = defaultdict(list)

        for symbol in symbols:
            earliest = min(
                end for s, end in pending if s == symbol
            )

            observations = source.execute("""
                SELECT observed_at, price
                FROM market_price_observations
                WHERE symbol = ?
                  AND price_source = 'MARK'
                  AND price > 0
                  AND observed_at >= ?
                ORDER BY observed_at
            """, (symbol, earliest)).fetchall()

            prices[symbol] = observations

        evaluated = 0

        for symbol, end in pending:
            observations = prices[symbol]
            timestamps = [p[0] for p in observations]

            entry_idx = bisect_left(timestamps, end)
            exit_target = end + HORIZON
            exit_idx = bisect_left(timestamps, exit_target)

            # Wait until the complete exit-observation window has passed.
            # Use wall-clock time only to determine when data is overdue.
            deadline = exit_target + MAX_DELAY

            if int(time.time()) <= deadline:
                continue

            valid_entry = (
                entry_idx < len(observations)
                and observations[entry_idx][0] - end <= MAX_DELAY
            )
            valid_exit = (
                exit_idx < len(observations)
                and observations[exit_idx][0] - exit_target <= MAX_DELAY
            )

            if not valid_entry or not valid_exit:
                # Do not finalize missing data while collection is behind.
                latest_mark = source.execute(
                    """
                    SELECT MAX(observed_at)
                    FROM market_price_observations
                    WHERE symbol = ?
                      AND price_source = 'MARK'
                    """,
                    (symbol,)
                ).fetchone()[0]

                if latest_mark is None or latest_mark <= deadline:
                    continue

                research.execute('''
                    UPDATE h1_signals
                    SET status = 'MISSING_DATA',
                        evaluated_at = ?
                    WHERE symbol = ?
                      AND window_end = ?
                      AND status = 'PENDING'
                ''', (int(time.time()), symbol, end))
                continue

            entry_ts, entry_price = observations[entry_idx]
            exit_ts, exit_price = observations[exit_idx]

            gross = -(exit_price / entry_price - 1) * 100
            net = gross - COST_PCT

            research.execute("""
                UPDATE h1_signals
                SET status = 'EVALUATED',
                    entry_observed_at = ?,
                    entry_price = ?,
                    exit_observed_at = ?,
                    exit_price = ?,
                    gross_return_pct = ?,
                    net_return_pct = ?,
                    evaluated_at = ?
                WHERE symbol = ?
                  AND window_end = ?
                  AND status = 'PENDING'
            """, (
                entry_ts, entry_price,
                exit_ts, exit_price,
                gross, net, int(time.time()),
                symbol, end
            ))

            evaluated += 1

        research.commit()

        statuses = research.execute("""
            SELECT status, COUNT(*)
            FROM h1_signals
            GROUP BY status
        """).fetchall()

        print("New signals:", inserted)
        print("Re-queued late detections:", requeued)
        print("Evaluated this run:", evaluated)
        print("Ledger statuses:", dict(statuses))
        print("Production database: read-only")

    finally:
        research.close()
        source.close()

if __name__ == "__main__":
    main()
