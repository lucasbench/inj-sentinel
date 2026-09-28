import sqlite3
import time

from pathlib import Path


DB_FILE = Path("sentinel_history.db")


def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row

    return conn


def initialize_paper_trading_tables():

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS paper_trades (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                alert_id INTEGER NOT NULL UNIQUE,

                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,

                opened_at INTEGER NOT NULL,
                closed_at INTEGER,

                entry_price REAL NOT NULL,
                stop_price REAL NOT NULL,
                target_price REAL NOT NULL,

                quantity REAL NOT NULL,
                position_notional REAL NOT NULL,

                risk_amount REAL NOT NULL,
                risk_pct REAL NOT NULL,
                risk_reward_ratio REAL NOT NULL,

                status TEXT NOT NULL DEFAULT 'OPEN',

                exit_price REAL,
                exit_reason TEXT,

                pnl_amount REAL,
                pnl_pct REAL,

                FOREIGN KEY(alert_id)
                    REFERENCES alerts(id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
                idx_paper_trades_status
            ON paper_trades(status)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
                idx_paper_trades_symbol
            ON paper_trades(symbol)
        """)

        conn.commit()


def open_paper_trade(
    alert_id,
    symbol,
    direction,
    proposal
):

    if direction not in ("LONG", "SHORT"):
        return {
            "opened": False,
            "reason": "invalid direction",
        }

    if proposal is None:
        return {
            "opened": False,
            "reason": "missing trade proposal",
        }

    required_fields = (
        "entry_price",
        "stop_price",
        "target_price",
        "quantity",
        "position_notional",
        "risk_amount",
        "risk_pct",
        "risk_reward_ratio",
    )

    for field in required_fields:

        if proposal.get(field) is None:
            return {
                "opened": False,
                "reason": f"missing proposal field: {field}",
            }

    with get_connection() as conn:

        # Duplicate protection.
        existing = conn.execute("""
            SELECT id, status
            FROM paper_trades
            WHERE alert_id = ?
        """, (
            alert_id,
        )).fetchone()

        if existing:

            return {
                "opened": False,
                "reason": "alert already processed",
                "trade_id": existing["id"],
                "status": existing["status"],
            }
                # ------------------------------------------
        # ONE OPEN POSITION PER SYMBOL
        # ------------------------------------------

        open_position = conn.execute("""
            SELECT
                id,
                direction,
                opened_at,
                entry_price,
                stop_price,
                target_price
            FROM paper_trades
            WHERE symbol = ?
              AND status = 'OPEN'
            ORDER BY opened_at DESC
            LIMIT 1
        """, (
            symbol,
        )).fetchone()

        if open_position:

            return {
                "opened": False,
                "reason": "position already open for symbol",
                "trade_id": open_position["id"],
                "status": "OPEN",
                "direction": open_position["direction"],
            }

        
        try:

            cursor = conn.execute("""
                INSERT INTO paper_trades (
                    alert_id,
                    symbol,
                    direction,
                    opened_at,
                    entry_price,
                    stop_price,
                    target_price,
                    quantity,
                    position_notional,
                    risk_amount,
                    risk_pct,
                    risk_reward_ratio,
                    status
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, 'OPEN'
                )
            """, (
                alert_id,
                symbol,
                direction,
                int(time.time()),
                proposal["entry_price"],
                proposal["stop_price"],
                proposal["target_price"],
                proposal["quantity"],
                proposal["position_notional"],
                proposal["risk_amount"],
                proposal["risk_pct"],
                proposal["risk_reward_ratio"],
            ))

            conn.commit()

            return {
                "opened": True,
                "reason": "paper trade opened",
                "trade_id": cursor.lastrowid,
                "status": "OPEN",
            }

        except sqlite3.IntegrityError:

            return {
                "opened": False,
                "reason": "alert already processed",
            }

def calculate_pnl(
    direction,
    entry_price,
    exit_price,
    quantity
):

    if direction == "LONG":
        pnl_amount = (
            exit_price - entry_price
        ) * quantity

    elif direction == "SHORT":
        pnl_amount = (
            entry_price - exit_price
        ) * quantity

    else:
        return None, None

    position_notional = (
        entry_price * quantity
    )

    pnl_pct = (
        (pnl_amount / position_notional) * 100
        if position_notional > 0
        else None
    )

    return pnl_amount, pnl_pct


def update_open_paper_trades():

    closed_trades = []
    open_trades_checked = 0

    with get_connection() as conn:

        open_trades = conn.execute("""
            SELECT *
            FROM paper_trades
            WHERE status = 'OPEN'
            ORDER BY opened_at ASC
        """).fetchall()

        for trade in open_trades:

            open_trades_checked += 1

            # Only inspect completed market windows
            # that occurred after this trade was opened.
            windows = conn.execute("""
                SELECT
                    window_start,
                    window_end,
                    high_price,
                    low_price,
                    close_price
                FROM market_windows
                WHERE symbol = ?
                  AND window_end > ?
                ORDER BY window_start ASC
            """, (
                trade["symbol"],
                trade["opened_at"]
            )).fetchall()

            for window in windows:

                high_price = window["high_price"]
                low_price = window["low_price"]

                if (
                    high_price is None
                    or low_price is None
                ):
                    continue

                stop_hit = False
                target_hit = False

                if trade["direction"] == "LONG":

                    stop_hit = (
                        low_price
                        <= trade["stop_price"]
                    )

                    target_hit = (
                        high_price
                        >= trade["target_price"]
                    )

                elif trade["direction"] == "SHORT":

                    stop_hit = (
                        high_price
                        >= trade["stop_price"]
                    )

                    target_hit = (
                        low_price
                        <= trade["target_price"]
                    )

                else:
                    continue

                # With 5-minute OHLC data we cannot
                # determine which level was touched
                # first if both occurred in one candle.
                #
                # Use the conservative assumption:
                # stop loss occurred first.
                if stop_hit and target_hit:

                    exit_price = trade["stop_price"]
                    exit_reason = "AMBIGUOUS_STOP_FIRST"

                elif stop_hit:

                    exit_price = trade["stop_price"]
                    exit_reason = "STOP_LOSS"

                elif target_hit:

                    exit_price = trade["target_price"]
                    exit_reason = "TAKE_PROFIT"

                else:
                    continue

                pnl_amount, pnl_pct = calculate_pnl(
                    trade["direction"],
                    trade["entry_price"],
                    exit_price,
                    trade["quantity"]
                )

                conn.execute("""
                    UPDATE paper_trades

                    SET
                        status = 'CLOSED',
                        closed_at = ?,
                        exit_price = ?,
                        exit_reason = ?,
                        pnl_amount = ?,
                        pnl_pct = ?

                    WHERE id = ?
                      AND status = 'OPEN'
                """, (
                    window["window_end"],
                    exit_price,
                    exit_reason,
                    pnl_amount,
                    pnl_pct,
                    trade["id"]
                ))

                closed_trades.append({
                    "trade_id": trade["id"],
                    "symbol": trade["symbol"],
                    "direction": trade["direction"],
                    "exit_price": exit_price,
                    "exit_reason": exit_reason,
                    "pnl_amount": pnl_amount,
                    "pnl_pct": pnl_pct,
                })

                # This position is closed.
                # Do not process later candles.
                break

        conn.commit()

    return {
        "open_trades_checked":
            open_trades_checked,

        "trades_closed":
            len(closed_trades),

        "closed_trades":
            closed_trades,
    }

def main():

    initialize_paper_trading_tables()

    print(
        "Paper trading tables initialized."
    )


if __name__ == "__main__":
    main()