import sqlite3
import time

from sentinel_logging import setup_logger

logger = setup_logger("sentinel.alerts")

DB_FILE = "sentinel_history.db"


def initialize_alert_tables():

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                created_at INTEGER NOT NULL,

                direction TEXT NOT NULL,
                confidence TEXT NOT NULL,
                anomaly_score INTEGER NOT NULL,

                reference_price REAL,

                trade_ratio REAL,
                notional_ratio REAL,
                range_ratio REAL,

                buy_pct REAL,
                price_change_pct REAL,

                status TEXT NOT NULL DEFAULT 'PAPER',

                UNIQUE(symbol, window_start)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_alerts_symbol_time
            ON alerts(symbol, window_start)
        """)

        conn.commit()


def directional_return(direction, market_return):
    if market_return is None:
        return None

    if direction == "BULLISH":
        return market_return

    if direction == "BEARISH":
        return -market_return

    return None

def evaluate_outcome(direction, market_return):
    adjusted = directional_return(
        direction,
        market_return
    )

    if adjusted is None:
        return "PENDING"

    if adjusted > 0:
        return "WIN"

    if adjusted < 0:
        return "LOSS"

    return "FLAT"

def record_alert(
    symbol,
    window_start,
    direction,
    confidence,
    anomaly_score,
    reference_price,
    trade_ratio,
    notional_ratio,
    range_ratio,
    buy_pct,
    price_change_pct
):

    # -----------------------------
    # INPUT VALIDATION
    # -----------------------------

    if not symbol or not isinstance(symbol, str):
        logger.error("Alert rejected: invalid symbol")
        return False

    if direction not in ("BULLISH", "BEARISH"):
        logger.error(
            "Alert rejected for %s: invalid direction=%r",
            symbol,
            direction
        )
        return False

    if confidence not in ("LOW", "MEDIUM", "HIGH"):
        logger.error(
            "Alert rejected for %s: invalid confidence=%r",
            symbol,
            confidence
        )
        return False

    if not isinstance(anomaly_score, (int, float)):
        logger.error(
            "Alert rejected for %s: invalid anomaly score",
            symbol
        )
        return False

    if not 0 <= anomaly_score <= 100:
        logger.error(
            "Alert rejected for %s: anomaly score out of range=%s",
            symbol,
            anomaly_score
        )
        return False

    if (
        not isinstance(reference_price, (int, float))
        or reference_price <= 0
    ):
        logger.error(
            "Alert rejected for %s: invalid reference price=%r",
            symbol,
            reference_price
        )
        return False

    # -----------------------------
    # DATABASE WRITE
    # -----------------------------

    try:

        with sqlite3.connect(DB_FILE, timeout=10) as conn:

            cursor = conn.execute("""
                INSERT OR IGNORE INTO alerts (
                    symbol,
                    window_start,
                    created_at,
                    direction,
                    confidence,
                    anomaly_score,
                    reference_price,
                    trade_ratio,
                    notional_ratio,
                    range_ratio,
                    buy_pct,
                    price_change_pct,
                    status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PAPER')
            """, (
                symbol,
                window_start,
                int(time.time()),
                direction,
                confidence,
                anomaly_score,
                reference_price,
                trade_ratio,
                notional_ratio,
                range_ratio,
                buy_pct,
                price_change_pct
            ))

            inserted = cursor.rowcount > 0

        if inserted:

            logger.info(
                "Alert recorded | %s | %s | %s | score=%s | price=%s",
                symbol,
                direction,
                confidence,
                anomaly_score,
                reference_price
            )

        else:

            logger.info(
                "Duplicate alert ignored | %s | window=%s",
                symbol,
                window_start
            )

        return inserted

    except sqlite3.IntegrityError:

        logger.exception(
            "Alert integrity error | %s | window=%s",
            symbol,
            window_start
        )

        return False

    except sqlite3.OperationalError:

        logger.exception(
            "Alert database operational error | %s | window=%s",
            symbol,
            window_start
        )

        return False

    except sqlite3.DatabaseError:

        logger.exception(
            "Alert database error | %s | window=%s",
            symbol,
            window_start
        )

        return False
def main():

    initialize_alert_tables()

    print("Sentinel alert database ready.")


if __name__ == "__main__":
    main()