import sqlite3
import time


DB_FILE = "sentinel_history.db"

ANOMALY_THRESHOLD = 50

# 60m horizon + MARK fallback window (600s) + margin.
OUTCOME_RECOVERY_SECONDS = 3600 + 600 + 1800


def initialize_paper_tables():

    with sqlite3.connect(DB_FILE) as conn:

        # --------------------------------------------------
        # PAPER EVENTS
        # --------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS paper_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                detected_at INTEGER NOT NULL,
                window_start INTEGER NOT NULL,

                reference_price REAL NOT NULL,

                anomaly_score INTEGER NOT NULL,

                trade_ratio REAL,
                notional_ratio REAL,
                range_ratio REAL,
                buy_pct REAL,
                price_change_pct REAL,

                long_liquidations INTEGER,
                short_liquidations INTEGER,

                direction TEXT,
                direction_score INTEGER,
                direction_reasons TEXT,

                price_5m REAL,
                price_15m REAL,
                price_30m REAL,
                price_60m REAL,

                return_5m REAL,
                return_15m REAL,
                return_30m REAL,
                return_60m REAL,

                UNIQUE(symbol, window_start)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_paper_events_symbol_time
            ON paper_events(symbol, window_start)
        """)

        # --------------------------------------------------
        # MARKET PRICE OBSERVATIONS
        # --------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS
            market_price_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                observed_at INTEGER NOT NULL,
                price REAL NOT NULL,
                price_source TEXT NOT NULL,

                UNIQUE(
                    symbol,
                    observed_at,
                    price_source
                )
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_market_price_observations_symbol_time
            ON market_price_observations(
                symbol,
                observed_at
            )
        """)

        conn.commit()




def migrate_paper_tables():

    new_columns = {
        "buy_pct": "REAL",
        "price_change_pct": "REAL",
        "long_liquidations": "INTEGER",
        "short_liquidations": "INTEGER",
        "direction": "TEXT",
        "direction_score": "INTEGER",
        "direction_reasons": "TEXT",
    }

    with sqlite3.connect(DB_FILE) as conn:

        existing = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(paper_events)"
            ).fetchall()
        }

        for column, column_type in new_columns.items():

            if column not in existing:

                print(
                    f"Adding paper event column: {column}"
                )

                conn.execute(
                    f"ALTER TABLE paper_events "
                    f"ADD COLUMN {column} {column_type}"
                )

        conn.commit()

def record_event(
    symbol,
    window_start,
    reference_price,
    anomaly_score,
    trade_ratio,
    notional_ratio,
    range_ratio,
    buy_pct=None,
    price_change_pct=None,
    long_liquidations=None,
    short_liquidations=None,
    direction=None,
    direction_score=None,
    direction_reasons=None
):

    if isinstance(direction_reasons, list):
        direction_reasons = ", ".join(direction_reasons)

    with sqlite3.connect(DB_FILE) as conn:

        cursor = conn.execute("""
            INSERT OR IGNORE INTO paper_events (
                symbol,
                detected_at,
                window_start,
                reference_price,
                anomaly_score,
                trade_ratio,
                notional_ratio,
                range_ratio,

                buy_pct,
                price_change_pct,
                long_liquidations,
                short_liquidations,
                direction,
                direction_score,
                direction_reasons
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            )
        """, (
            symbol,
            int(time.time()),
            window_start,
            reference_price,
            anomaly_score,
            trade_ratio,
            notional_ratio,
            range_ratio,

            buy_pct,
            price_change_pct,
            long_liquidations,
            short_liquidations,
            direction,
            direction_score,
            direction_reasons
        ))

        conn.commit()

        return cursor.rowcount > 0
    
def calculate_return(entry_price, future_price):

    if entry_price is None or future_price is None:
        return None

    if entry_price <= 0:
        return None

    return (
        (future_price - entry_price)
        / entry_price
    ) * 100

def record_market_price_observation(
    symbol,
    observed_at,
    price,
    price_source="MARK"
):

    try:
        observed_at = int(observed_at)
        price = float(price)
    except (TypeError, ValueError):
        return False

    if not symbol:
        return False

    if observed_at <= 0 or price <= 0:
        return False

    with sqlite3.connect(DB_FILE) as conn:

        cursor = conn.execute("""
            INSERT OR IGNORE INTO
            market_price_observations (
                symbol,
                observed_at,
                price,
                price_source
            )
            VALUES (?, ?, ?, ?)
        """, (
            symbol,
            observed_at,
            price,
            price_source,
        ))

        conn.commit()

        return cursor.rowcount > 0

def find_future_price(
    conn,
    symbol,
    event_window,
    minutes
):

    target_time = (
        event_window
        + (minutes * 60)
    )

    # Allow only one 5-minute window of tolerance.
    max_time = target_time + 300

    # --------------------------------------------------
    # PRIMARY SOURCE: EXECUTED-TRADE WINDOW CLOSE
    # --------------------------------------------------

    row = conn.execute("""
        SELECT
            close_price,
            window_start
        FROM market_windows
        WHERE symbol = ?
          AND window_start >= ?
          AND window_start <= ?
          AND close_price IS NOT NULL
        ORDER BY window_start ASC
        LIMIT 1
    """, (
        symbol,
        target_time,
        max_time
    )).fetchone()

    if row:
        return row[0]

    # --------------------------------------------------
    # FALLBACK SOURCE: FRESH MARK-PRICE OBSERVATION
    # --------------------------------------------------
    #
    # The primary source above returns the CLOSE of the
    # window starting at target_time, i.e. the price at
    # about target_time + 300. The event's reference price
    # is likewise the close of its own window
    # (event_window + 300).
    #
    # The MARK fallback must therefore look at the same
    # moment: target_time + 300 onwards. Previously it
    # searched from target_time, which for the 5m horizon
    # is the reference time itself, so quiet markets got
    # ~0% "5m" returns instead of real outcomes.

    mark_start = target_time + 300
    mark_end = mark_start + 300

    row = conn.execute("""
        SELECT
            price,
            observed_at
        FROM market_price_observations
        WHERE symbol = ?
          AND observed_at >= ?
          AND observed_at <= ?
          AND price_source = 'MARK'
          AND price IS NOT NULL
          AND price > 0
        ORDER BY observed_at ASC
        LIMIT 1
    """, (
        symbol,
        mark_start,
        mark_end
    )).fetchone()

    if not row:
        return None

    return row[0]

def update_event_outcomes():

    horizons = [
        (5, "price_5m", "return_5m"),
        (15, "price_15m", "return_15m"),
        (30, "price_30m", "return_30m"),
        (60, "price_60m", "return_60m"),
    ]

    # The latest data that can ever fill the 60m horizon
    # is the MARK fallback window ending at
    # window_start + 3600 + 600. Events older than that
    # (plus margin) can no longer change, so they are not
    # re-queried every cycle. Missing horizons on those
    # events remain NULL and display as NO DATA.
    recoverable_since = (
        int(time.time())
        - OUTCOME_RECOVERY_SECONDS
    )

    with sqlite3.connect(DB_FILE, timeout=10) as conn:

        events = conn.execute("""
            SELECT
                id,
                symbol,
                window_start,
                reference_price
            FROM paper_events
            WHERE window_start >= ?
              AND (
                  price_5m IS NULL
                  OR price_15m IS NULL
                  OR price_30m IS NULL
                  OR price_60m IS NULL
              )
        """, (
            recoverable_since,
        )).fetchall()

        for (
            event_id,
            symbol,
            window_start,
            reference_price
        ) in events:

            for (
                minutes,
                price_column,
                return_column
            ) in horizons:

                existing = conn.execute(
                    f"""
                    SELECT {price_column}
                    FROM paper_events
                    WHERE id = ?
                    """,
                    (event_id,)
                ).fetchone()

                if (
                    existing
                    and existing[0] is not None
                ):
                    continue

                future_price = find_future_price(
                    conn,
                    symbol,
                    window_start,
                    minutes
                )

                if future_price is None:
                    continue

                future_return = calculate_return(
                    reference_price,
                    future_price
                )

                conn.execute(
                    f"""
                    UPDATE paper_events
                    SET
                        {price_column} = ?,
                        {return_column} = ?
                    WHERE id = ?
                    """,
                    (
                        future_price,
                        future_return,
                        event_id
                    )
                )

        conn.commit()

def get_events():

    with sqlite3.connect(DB_FILE) as conn:

        return conn.execute("""
            SELECT
                id,
                symbol,
                window_start,
                reference_price,
                anomaly_score,
                trade_ratio,
                notional_ratio,
                range_ratio,
                            
                buy_pct,
                price_change_pct,
                long_liquidations,
                short_liquidations,
                direction,
                direction_score,
                direction_reasons,

                price_5m,
                return_5m,

                price_15m,
                return_15m,

                price_30m,
                return_30m,

                price_60m,
                return_60m

            FROM paper_events

            ORDER BY window_start DESC
        """).fetchall()
    
def format_return(value):

    if value is None:
        return "PENDING"

    return f"{value:+.2f}%"


def main():

    initialize_paper_tables()
    migrate_paper_tables()
    update_event_outcomes()

    events = get_events()

    print("\n" + "=" * 80)
    print("SENTINEL PAPER OBSERVATION ENGINE")
    print("=" * 80)

    if not events:

        print("\nNo paper events recorded yet.")

    else:

        for event in events:

            (
                event_id,
                symbol,
                window_start,
                reference_price,
                anomaly_score,
                trade_ratio,
                notional_ratio,
                range_ratio,

                buy_pct,
                price_change_pct,
                long_liquidations,
                short_liquidations,
                direction,
                direction_score,
                direction_reasons,

                price_5m,
                return_5m,

                price_15m,
                return_15m,

                price_30m,
                return_30m,

                price_60m,
                return_60m

            ) = event

            print(
                f"\n#{event_id} {symbol}"
            )

            print(
                f"Reference price: "
                f"${reference_price:,.6f}"
            )

            print(
                f"Anomaly score:   "
                f"{anomaly_score}/100"
            )

            if direction is not None:

                print(
                    f"Direction:       "
                    f"{direction} "
                    f"({direction_score:+d})"
                )

                print(
                    f"Buy pressure:    "
                    f"{buy_pct:.1f}%"
                    if buy_pct is not None
                    else "Buy pressure:    N/A"
                )

                print(
                    f"Price move:      "
                    f"{price_change_pct:+.3f}%"
                    if price_change_pct is not None
                    else "Price move:      N/A"
                )

                print(
                    f"Liquidations:    "
                    f"Long={long_liquidations or 0} | "
                    f"Short={short_liquidations or 0}"
                )

                if direction_reasons:

                    print(
                        f"Evidence:        "
                        f"{direction_reasons}"
                    )
            print(
                "\nOUTCOMES"
            )

            print(
                f"  +5m:  "
                f"{format_return(return_5m)}"
            )

            print(
                f" +15m:  "
                f"{format_return(return_15m)}"
            )

            print(
                f" +30m:  "
                f"{format_return(return_30m)}"
            )

            print(
                f" +60m:  "
                f"{format_return(return_60m)}"
            )

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()
