import asyncio
import time
import sqlite3
import msvcrt
import sys

from sentinel_logging import setup_logger
from paper_engine import update_event_outcomes
from anomaly_engine import process_latest_windows

from decision_engine import generate_trade_decisions
from paper_trading import (
    initialize_paper_trading_tables,
    open_paper_trade,
    update_open_paper_trades,
)

logger = setup_logger("sentinel.stream")
db_logger = setup_logger("sentinel.database")

from pathlib import Path
from collections import defaultdict, deque
from injective_quants import ChainStreamClient, chain_stream_pb
from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient
from injective_quants.chain_stream import ChainStreamClient



# ==========================================
# SENTINEL CONFIGURATION
# ==========================================

WINDOW_SECONDS = 300  # 5 minutes

# Sentinel will populate these automatically at startup
MARKETS = {}
MARKET_BY_ID = {}

# Start conservatively.
# We can increase this after validating the scanner.
MAX_MARKETS = 20

DB_FILE = Path("sentinel_history.db")

def save_live_watchlist(selected, core_symbols, promoted_market_ids):

    now = int(time.time())

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS live_watchlist (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                ticker TEXT,
                source TEXT NOT NULL,
                mark_price REAL,
                updated_at INTEGER NOT NULL
            )
        """)

        conn.execute(
            "DELETE FROM live_watchlist"
        )

        for market in selected:

            if market["symbol"] in core_symbols:
                source = "CORE"

            elif market["market_id"] in promoted_market_ids:
                source = "PROMOTED"

            else:
                source = "ACTIVITY"

            conn.execute("""
                INSERT INTO live_watchlist (
                    market_id,
                    symbol,
                    ticker,
                    source,
                    mark_price,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                market["market_id"],
                market["symbol"],
                market["ticker"],
                source,
                market["mark_price"],
                now,
            ))

        conn.commit()

def load_promoted_market_ids():

    if not DB_FILE.exists():
        return set()

    try:

        with sqlite3.connect(DB_FILE) as conn:

            rows = conn.execute("""
                SELECT market_id
                FROM market_promotions
                WHERE promotion_state = 'PROMOTED'
                  AND market_id IS NOT NULL
                  AND market_id != ''
            """).fetchall()

        return {
            row[0]
            for row in rows
            if row[0]
        }

    except sqlite3.Error as error:

        db_logger.warning(
            "Could not load promoted markets: %s",
            error
        )

        return set()

async def wait_for_promotion_change(
    original_promoted_ids,
    check_interval=30,
):
    while True:

        await asyncio.sleep(check_interval)

        current_promoted_ids = (
            load_promoted_market_ids()
        )

        if current_promoted_ids != original_promoted_ids:

            added = (
                current_promoted_ids
                - original_promoted_ids
            )

            removed = (
                original_promoted_ids
                - current_promoted_ids
            )

            db_logger.info(
                "Promotion set changed | "
                "added=%s | removed=%s",
                len(added),
                len(removed),
            )

            print()
            print(
                "Promotion set changed. "
                "Refreshing Sentinel watchlist..."
            )

            if added:
                print(
                    f"Promoted markets added: "
                    f"{len(added)}"
                )

            if removed:
                print(
                    f"Promoted markets removed: "
                    f"{len(removed)}"
                )

            return



LOCK_FILE = Path("sentinel_scanner.lock")
_lock_handle = None

CRYPTO_SYMBOLS = {
    "BTC", "ETH", "INJ", "SOL",
    "BNB", "TIA", "OP", "LTC",
    "APT", "GRAM", "ZRO", "AVAX",
    "TAO", "WIF", "SEI", "LINK",
    "DOGE", "TRUMP", "ARB", "XMR",
    "ATOM", "HYPE", "AAVE", "XRP",
    "SUI", "PUMP", "ZEC",
}

def acquire_single_instance_lock():
    global _lock_handle

    _lock_handle = open(
        LOCK_FILE,
        "a+"
    )

    try:
        _lock_handle.seek(0)

        msvcrt.locking(
            _lock_handle.fileno(),
            msvcrt.LK_NBLCK,
            1
        )

    except OSError:
        _lock_handle.close()
        _lock_handle = None

        print(
            "Sentinel scanner is already running."
        )

        logger.error(
            "Scanner startup blocked: "
            "another Sentinel scanner instance is running."
        )

        return False

    _lock_handle.seek(0)
    _lock_handle.truncate()

    _lock_handle.write(
        str(__import__("os").getpid())
    )

    _lock_handle.flush()

    logger.info(
        "Single-instance scanner lock acquired."
    )

    return True


def release_single_instance_lock():
    global _lock_handle

    if _lock_handle is None:
        return

    try:
        _lock_handle.seek(0)

        msvcrt.locking(
            _lock_handle.fileno(),
            msvcrt.LK_UNLCK,
            1
        )

        logger.info(
            "Single-instance scanner lock released."
        )

    except OSError as error:

        logger.warning(
            "Error releasing scanner lock: %s",
            error
        )

    finally:

        try:
            _lock_handle.close()
        finally:
            _lock_handle = None

#Add the database configuration
def initialize_database():

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS market_windows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                window_end INTEGER NOT NULL,

                open_price REAL,
                close_price REAL,
                high_price REAL,
                low_price REAL,

                price_change_pct REAL,
                price_range_pct REAL,

                trade_count INTEGER NOT NULL,
                quantity REAL NOT NULL,
                notional REAL NOT NULL,

                buy_trades INTEGER,
                sell_trades INTEGER,
                buy_quantity REAL,
                sell_quantity REAL,
                buy_pct REAL,

                liquidations INTEGER NOT NULL,
                long_liquidations INTEGER,
                short_liquidations INTEGER,

                UNIQUE(market_id, window_start)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS system_health (
                component TEXT PRIMARY KEY,
                last_heartbeat INTEGER NOT NULL,
                status TEXT NOT NULL,
                details TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_market_windows_symbol_time
            ON market_windows(symbol, window_start)
        """)

        conn.commit()

    print(f"History database ready: {DB_FILE}")

def update_heartbeat(
    component="scanner",
    status="ONLINE",
    details=None
):
    try:
        with sqlite3.connect(
            DB_FILE,
            timeout=5
        ) as conn:

            conn.execute("""
                INSERT INTO system_health (
                    component,
                    last_heartbeat,
                    status,
                    details
                )
                VALUES (?, ?, ?, ?)

                ON CONFLICT(component)
                DO UPDATE SET
                    last_heartbeat = excluded.last_heartbeat,
                    status = excluded.status,
                    details = excluded.details
            """, (
                component,
                int(time.time()),
                status,
                details
            ))

            conn.commit()

    except sqlite3.Error as error:
        db_logger.warning(
            "Heartbeat update failed: %s",
            error
        )


# Migarte DB

def migrate_database():

    with sqlite3.connect(DB_FILE) as conn:

        columns = conn.execute("""
            PRAGMA table_info(market_windows)
        """).fetchall()

        column_info = {
            column[1]: column
            for column in columns
        }

        columns = conn.execute("""
            PRAGMA table_info(market_windows)
        """).fetchall()

        existing_columns = {
            column[1]
            for column in columns
        }

        directional_columns = {
            "buy_trades": "INTEGER",
            "sell_trades": "INTEGER",
            "buy_quantity": "REAL",
            "sell_quantity": "REAL",
            "buy_pct": "REAL",
            "long_liquidations": "INTEGER",
            "short_liquidations": "INTEGER",
        }

        for column_name, column_type in directional_columns.items():

            if column_name not in existing_columns:

                print(
                    f"Adding database column: "
                    f"{column_name}"
                )

                conn.execute(
                    f"""
                    ALTER TABLE market_windows
                    ADD COLUMN {column_name} {column_type}
                    """
                )

        conn.commit()

        needs_migration = any(
            column_info[name][3] == 1
            for name in [
                "open_price",
                "close_price",
                "high_price",
                "low_price",
                "price_change_pct",
                "price_range_pct",
            ]
        )

        if not needs_migration:
            return

        print("Migrating history database...")

        conn.execute("""
            ALTER TABLE market_windows
            RENAME TO market_windows_old
        """)

        conn.execute("""
            CREATE TABLE market_windows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                window_end INTEGER NOT NULL,

                open_price REAL,
                close_price REAL,
                high_price REAL,
                low_price REAL,

                price_change_pct REAL,
                price_range_pct REAL,

                trade_count INTEGER NOT NULL,
                quantity REAL NOT NULL,
                notional REAL NOT NULL,

                liquidations INTEGER NOT NULL,

                UNIQUE(market_id, window_start)
            )
        """)

        conn.execute("""
            INSERT INTO market_windows (
                id,
                market_id,
                symbol,
                window_start,
                window_end,
                open_price,
                close_price,
                high_price,
                low_price,
                price_change_pct,
                price_range_pct,
                trade_count,
                quantity,
                notional,
                liquidations
            )
            SELECT
                id,
                market_id,
                symbol,
                window_start,
                window_end,
                open_price,
                close_price,
                high_price,
                low_price,
                price_change_pct,
                price_range_pct,
                trade_count,
                quantity,
                notional,
                liquidations
            FROM market_windows_old
        """)

        conn.execute("""
            DROP TABLE market_windows_old
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_market_windows_symbol_time
            ON market_windows(symbol, window_start)
        """)

        conn.commit()

        print("Database migration complete.")

def validate_market_window(
    symbol,
    window_start,
    window_trades
):
    if not isinstance(symbol, str) or not symbol:
        raise ValueError("Invalid market symbol")

    if not isinstance(window_start, int):
        raise ValueError(
            f"Invalid window_start for {symbol}"
        )

    if not isinstance(window_trades, list):
        raise ValueError(
            f"Trades must be a list for {symbol}"
        )

    for trade in window_trades:

        if not isinstance(trade, dict):
            raise ValueError(
                f"Invalid trade record for {symbol}"
            )

        price = trade.get("price")
        quantity = trade.get("quantity")
        timestamp = trade.get("timestamp")

        if not isinstance(price, (int, float)):
            raise ValueError(
                f"Invalid price for {symbol}"
            )

        if not isinstance(quantity, (int, float)):
            raise ValueError(
                f"Invalid quantity for {symbol}"
            )

        if not isinstance(timestamp, (int, float)):
            raise ValueError(
                f"Invalid timestamp for {symbol}"
            )

        if price <= 0:
            raise ValueError(
                f"Non-positive price for {symbol}: {price}"
            )

        if quantity <= 0:
            raise ValueError(
                f"Non-positive quantity for {symbol}: {quantity}"
            )

    return True


#Create a completed-window writer

def save_market_window(symbol, window_start, window_trades):

    market_id = MARKETS.get(symbol)

    if not market_id:
        db_logger.error(
            "Cannot save market window | unknown symbol=%s",
            symbol
        )
        return False

    if not window_trades:
        return False

    try:
        validate_market_window(
            symbol,
            window_start,
            window_trades
        )

    except ValueError as error:

        db_logger.error(
            "Market window validation failed | "
            "%s | window=%s | %s",
            symbol,
            window_start,
            error
        )

        return False
    prices = [
        trade["price"]
        for trade in window_trades
    ]

    quantities = [
        trade["quantity"]
        for trade in window_trades
    ]

    first_price = prices[0]
    last_price = prices[-1]

    high_price = max(prices)
    low_price = min(prices)

    price_change = (
        ((last_price - first_price) / first_price) * 100
        if first_price
        else 0
    )

    price_range = (
        ((high_price - low_price) / low_price) * 100
        if low_price
        else 0
    )

    quantity = sum(quantities)

    notional = sum(
        trade["price"] * trade["quantity"]
        for trade in window_trades
    )

    # -------------------------
    # DIRECTIONAL ACTIVITY
    # -------------------------

    buy_trades = sum(
        1
        for trade in window_trades
        if trade["is_buy"]
    )

    sell_trades = sum(
        1
        for trade in window_trades
        if not trade["is_buy"]
    )

    buy_quantity = sum(
        trade["quantity"]
        for trade in window_trades
        if trade["is_buy"]
    )

    sell_quantity = sum(
        trade["quantity"]
        for trade in window_trades
        if not trade["is_buy"]
    )

    total_directional_quantity = (
        buy_quantity + sell_quantity
    )

    buy_pct = (
        (buy_quantity / total_directional_quantity) * 100
        if total_directional_quantity
        else None
    )

    # -------------------------
    # LIQUIDATIONS
    # -------------------------

    liquidations = sum(
        1
        for trade in window_trades
        if trade["liquidation"]
    )

    long_liquidations = sum(
        1
        for trade in window_trades
        if (
            trade["liquidation"]
            and trade.get("is_long") is True
        )
    )

    short_liquidations = sum(
        1
        for trade in window_trades
        if (
            trade["liquidation"]
            and trade.get("is_long") is False
        )
    )

    window_end = (
        window_start + WINDOW_SECONDS
    )

    try:

        with sqlite3.connect(
            DB_FILE,
            timeout=10
        ) as conn:

            conn.execute("""
                INSERT OR REPLACE INTO market_windows (
                    market_id,
                    symbol,
                    window_start,
                    window_end,

                    open_price,
                    close_price,
                    high_price,
                    low_price,

                    price_change_pct,
                    price_range_pct,

                    trade_count,
                    quantity,
                    notional,

                    buy_trades,
                    sell_trades,
                    buy_quantity,
                    sell_quantity,
                    buy_pct,

                    liquidations,
                    long_liquidations,
                    short_liquidations
                )
                VALUES (
                    ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?
                )
            """, (
                market_id,
                symbol,
                window_start,
                window_end,

                first_price,
                last_price,
                high_price,
                low_price,

                price_change,
                price_range,

                len(window_trades),
                quantity,
                notional,

                buy_trades,
                sell_trades,
                buy_quantity,
                sell_quantity,
                buy_pct,

                liquidations,
                long_liquidations,
                short_liquidations
            ))

            conn.commit()

        return True

    except sqlite3.Error as error:

        db_logger.exception(
            "Database write failed | "
            "%s | window=%s | trades=%s | %s",
            symbol,
            window_start,
            len(window_trades),
            error
        )

        return False


def save_empty_market_window(symbol, window_start):

    market_id = MARKETS.get(symbol)

    if not market_id:
        return

    window_end = window_start + WINDOW_SECONDS

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            INSERT OR IGNORE INTO market_windows (
                market_id,
                symbol,
                window_start,
                window_end,
                open_price,
                close_price,
                high_price,
                low_price,
                price_change_pct,
                price_range_pct,
                trade_count,
                quantity,
                notional,
                liquidations
            )
            VALUES (
                ?, ?, ?, ?,
                NULL, NULL, NULL, NULL,
                NULL, NULL,
                0, 0, 0, 0
            )
        """, (
            market_id,
            symbol,
            window_start,
            window_end
        ))

        conn.commit()

# Each market gets its own rolling trade history
trades = defaultdict(deque)
seen_trade_ids = defaultdict(set)
database_windows = defaultdict(list)


async def discover_markets(network):

    global MARKETS
    global MARKET_BY_ID

    print("Discovering Injective markets...")

    client = AsyncClient(network)

    promoted_market_ids = load_promoted_market_ids()

    response = await client.fetch_chain_derivative_markets()

    candidates = []

    for item in response["markets"]:

        market = item["market"]

        if not market.get("isPerpetual"):
            continue

        if market.get("status") != "Active":
            continue

        ticker = market.get("ticker", "")
        market_id = market.get("marketId", "")

        if not ticker.endswith("/USDC PERP"):
            continue

        symbol = ticker.split("/")[0]

        # Existing approved crypto universe OR
        # dynamically promoted Injective market.
        if (
            symbol not in CRYPTO_SYMBOLS
            and market_id not in promoted_market_ids
        ):
            continue

        mark_price_raw = item.get("markPrice", "0")

        try:
            mark_price = int(mark_price_raw) / 10**18
        except (ValueError, TypeError):
            continue

        if mark_price <= 0:
            continue

        candidates.append({
            "symbol": symbol,
            "ticker": ticker,
            "market_id": market_id,
            "mark_price": mark_price,
            "activity": 0,
        })

    # ------------------------------------------
    # FETCH AGGREGATE ACTIVITY
    # ------------------------------------------

    market_ids = [
        market["market_id"]
        for market in candidates
    ]

    volume_response = (
        await client.fetch_aggregate_market_volumes(
            market_ids=market_ids
        )
    )

    activity_by_id = {}

    for item in volume_response["volumes"]:

        market_id = item["marketId"]
        volume = item["volume"]

        try:
            maker = int(
                volume.get("makerVolume", "0")
            )

            taker = int(
                volume.get("takerVolume", "0")
            )

            activity = maker + taker

        except (ValueError, TypeError):
            activity = 0

        activity_by_id[market_id] = activity

    # Attach activity to each market
    for market in candidates:

        market["activity"] = activity_by_id.get(
            market["market_id"],
            0
        )

    # Highest activity first
    candidates.sort(
        key=lambda x: x["activity"],
        reverse=True
    )

    # ------------------------------------------
    # CORE + DYNAMIC WATCHLIST
    # ------------------------------------------

    core_symbols = [
        "BTC",
        "ETH",
        "INJ",
        "SOL",
    ]

    selected = []

    # Always include core markets
    for symbol in core_symbols:

        match = next(
            (
                market
                for market in candidates
                if market["symbol"] == symbol
            ),
            None
        )

        if match:
            selected.append(match)
    # Add promoted markets before activity-ranked markets
    for market in candidates:

        if len(selected) >= MAX_MARKETS:
            break

        if market["market_id"] not in promoted_market_ids:
            continue

        already_selected = any(
            existing["market_id"]
            == market["market_id"]
            for existing in selected
        )

        if not already_selected:
            selected.append(market)
    # Fill remaining slots using activity ranking
    for market in candidates:

        if len(selected) >= MAX_MARKETS:
            break

        already_selected = any(
            existing["market_id"]
            == market["market_id"]
            for existing in selected
        )

        if not already_selected:
            selected.append(market)

    MARKETS = {
        market["symbol"]: market["market_id"]
        for market in selected
    }

    MARKET_BY_ID = {
        market_id: symbol
        for symbol, market_id in MARKETS.items()
    }

    save_live_watchlist(
        selected,
        core_symbols,
        promoted_market_ids
    )

    print(
        f"Eligible crypto perpetuals: "
        f"{len(candidates)}"
    )

    print(
        f"Markets selected: "
        f"{len(selected)}"
    )

    print("\n===== SENTINEL WATCHLIST =====")

    for number, market in enumerate(
        selected,
        start=1
    ):

        if market["symbol"] in core_symbols:
            source = "CORE"

        elif market["market_id"] in promoted_market_ids:
            source = "PROMOTED"

        else:
            source = "ACTIVITY"
        print(
            f"{number:>2}. "
            f"{market['symbol']:<8} "
            f"${market['mark_price']:>12,.4f} "
            f"{source}"
        )

    print()
    save_live_watchlist(
        selected,
        core_symbols,
        promoted_market_ids,
    )

#Process DB window

def process_database_window(symbol, trade):
    database_windows[symbol].append(trade)


def process_paper_trading():

    decisions = generate_trade_decisions()

    opened = 0
    skipped = 0

    for decision in decisions:

        if (
            decision.get("decision")
            not in ("LONG", "SHORT")
        ):
            skipped += 1
            continue

        if not decision.get("actionable"):
            skipped += 1
            continue

        result = open_paper_trade(
            alert_id=decision["alert_id"],
            symbol=decision["symbol"],
            direction=decision["decision"],
            proposal=decision["proposal"],
        )

        if result["opened"]:

            opened += 1

            db_logger.info(
                "Paper trade opened | "
                "trade_id=%s | alert_id=%s | "
                "symbol=%s | direction=%s",
                result["trade_id"],
                decision["alert_id"],
                decision["symbol"],
                decision["decision"],
            )

            print(
                "Paper trade OPENED: "
                f"{decision['symbol']} "
                f"{decision['decision']} | "
                f"trade #{result['trade_id']}"
            )

        else:

            skipped += 1

    management = update_open_paper_trades()

    for trade in management["closed_trades"]:

        db_logger.info(
            "Paper trade closed | "
            "trade_id=%s | symbol=%s | "
            "reason=%s | pnl=%.4f",
            trade["trade_id"],
            trade["symbol"],
            trade["exit_reason"],
            trade["pnl_amount"],
        )

        print(
            "Paper trade CLOSED: "
            f"{trade['symbol']} | "
            f"{trade['exit_reason']} | "
            f"P&L ${trade['pnl_amount']:+.2f}"
        )

    return {
        "decisions": len(decisions),
        "opened": opened,
        "skipped": skipped,
        "open_trades_checked":
            management["open_trades_checked"],
        "closed":
            management["trades_closed"],
    }

async def database_window_clock():

    while True:

        now = time.time()

        current_window = (
            int(now)
            // WINDOW_SECONDS
            * WINDOW_SECONDS
        )

        next_window = (
            current_window
            + WINDOW_SECONDS
        )

        sleep_seconds = (
            next_window
            - now
            + 1
        )

        await asyncio.sleep(sleep_seconds)

        completed_window = current_window

        print(
            "\nSaving completed "
            "5-minute market window..."
        )

        for symbol in MARKETS:

            window_trades = database_windows.get(
                symbol,
                []
            )

            completed_trades = [
                trade
                for trade in window_trades
                if (
                    completed_window
                    <= trade["timestamp"]
                    < completed_window + WINDOW_SECONDS
                )
            ]

            if completed_trades:

                save_market_window(
                    symbol,
                    completed_window,
                    completed_trades
                )

            else:

                save_empty_market_window(
                    symbol,
                    completed_window
                )

            # Keep only trades belonging to
            # future windows.
            database_windows[symbol] = [
                trade
                for trade in window_trades
                if (
                    trade["timestamp"]
                    >= completed_window
                    + WINDOW_SECONDS
                )
            ]

        print(
            f"Saved window for "
            f"{len(MARKETS)} markets."
        )


        try:

            analysis_summary = process_latest_windows()

            db_logger.info(
                "Anomaly processing completed | "
                "markets=%s | paper_events=%s | alerts=%s",
                analysis_summary["processed"],
                analysis_summary["paper_events_recorded"],
                analysis_summary["alerts_recorded"]
            )

            print(
                "Anomaly processing completed: "
                f"{analysis_summary['processed']} markets | "
                f"{analysis_summary['paper_events_recorded']} "
                "paper events | "
                f"{analysis_summary['alerts_recorded']} alerts"
            )

        except Exception as error:

            db_logger.exception(
                "Anomaly processing failed: %s",
                error
            )

            print(
                "WARNING: Anomaly processing failed. "
                "Scanner will continue."
            )

        try:
            print("Updating paper event outcomes...")
            update_event_outcomes()
            print("Paper event outcomes updated.")
            db_logger.info(
                "Paper event outcomes updated."
            )

        except sqlite3.Error as error:

            db_logger.warning(
                "Paper outcome update failed: %s",
                error
            )
        try:

            paper_summary = process_paper_trading()

            db_logger.info(
                "Paper trading cycle completed | "
                "decisions=%s | opened=%s | "
                "closed=%s",
                paper_summary["decisions"],
                paper_summary["opened"],
                paper_summary["closed"],
            )

            print(
                "Paper trading cycle completed: "
                f"{paper_summary['decisions']} decisions | "
                f"{paper_summary['opened']} opened | "
                f"{paper_summary['closed']} closed"
            )

        except Exception as error:

            db_logger.exception(
                "Paper trading cycle failed: %s",
                error
            )

            print(
                "WARNING: Paper trading cycle failed. "
                "Scanner will continue."
            )
# ==========================================
# TRADE PROCESSING
# ==========================================

def update_live_market_price(
    market_id,
    price
):

    if not market_id:
        return

    if price is None or price <= 0:
        return

    try:

        with sqlite3.connect(
            DB_FILE,
            timeout=5
        ) as conn:

            conn.execute("""
                UPDATE live_watchlist
                SET
                    mark_price = ?,
                    updated_at = ?
                WHERE market_id = ?
            """, (
                float(price),
                int(time.time()),
                market_id,
            ))

            conn.commit()

    except sqlite3.Error as error:

        print(
            "WARNING: live price update failed "
            f"for {market_id}: {error}"
        )


def process_trade(trade):

    market_id = trade.get("marketId")

    if market_id not in MARKET_BY_ID:
        return

    symbol = MARKET_BY_ID[market_id]

    trade_id = trade.get("tradeId", "")

    if not trade_id:
        return

    base_trade_id = trade_id.rsplit("_", 1)[0]

    # Ignore the second side of the same matched trade
    if base_trade_id in seen_trade_ids[symbol]:
        return

    seen_trade_ids[symbol].add(base_trade_id)

    delta = trade.get("positionDelta", {})

    try:
        price = int(delta.get("executionPrice", 0)) / 10**18
        quantity = int(delta.get("executionQuantity", 0)) / 10**18
    except (ValueError, TypeError):
        return

    if price <= 0 or quantity <= 0:
        return

    # Keep the live watchlist price fresh using
    # the latest accepted streamed trade.
    update_live_market_price(
        market_id,
        price
    )

    now = time.time()

    position_delta = trade.get("positionDelta", {})

    trade_record = {
        "timestamp": now,
        "base_trade_id": base_trade_id,
        "price": price,
        "quantity": quantity,
        "is_buy": trade.get("isBuy", False),
        "is_long": position_delta.get("isLong"),
        "liquidation": trade.get("isLiquidation", False),
    }

    # Add trade to live rolling window
    trades[symbol].append(trade_record)

    # Add trade to persistent 5-minute database window
    process_database_window(
        symbol,
        trade_record
    )

    # Remove trades older than the rolling window
    clean_old_trades(symbol)

def clean_old_trades(symbol):

        cutoff = time.time() - WINDOW_SECONDS

        while (
            trades[symbol]
            and trades[symbol][0]["timestamp"] < cutoff
        ):
            old_trade = trades[symbol].popleft()

            seen_trade_ids[symbol].discard(
                old_trade["base_trade_id"]
            )


def clean_old_trades(symbol):

    cutoff = time.time() - WINDOW_SECONDS

    while (
        trades[symbol]
        and trades[symbol][0]["timestamp"] < cutoff
    ):
        trades[symbol].popleft()


# ==========================================
# MARKET STATISTICS
# ==========================================

def calculate_stats(symbol):

    clean_old_trades(symbol)

    data = trades[symbol]

    if not data:
        return None

    prices = [t["price"] for t in data]
    quantities = [t["quantity"] for t in data]

    first_price = prices[0]
    last_price = prices[-1]

    price_change = (
        ((last_price - first_price) / first_price) * 100
        if first_price
        else 0
    )

    high = max(prices)
    low = min(prices)

    price_range = (
        ((high - low) / low) * 100
        if low
        else 0
    )

    total_volume = sum(quantities)

    buy_volume = sum(
        t["quantity"]
        for t in data
        if t["is_buy"]
    )

    sell_volume = total_volume - buy_volume

    buy_pressure = (
        (buy_volume / total_volume) * 100
        if total_volume
        else 0
    )

    liquidations = sum(
        1
        for t in data
        if t["liquidation"]
    )

    return {
        "symbol": symbol,
        "price": last_price,
        "change": price_change,
        "range": price_range,
        "volume": total_volume,
        "trades": len(data),
        "buy_pressure": buy_pressure,
        "buy_volume": buy_volume,
        "sell_volume": sell_volume,
        "liquidations": liquidations,
    }


# ==========================================
# SENTINEL ACTIVITY SCORE
# ==========================================

def calculate_score(stats):

    score = 0
    triggers = []

    change = abs(stats["change"])
    price_range = stats["range"]
    buy_pressure = stats["buy_pressure"]

    # Strong short-term movement
    if change >= 0.5:
        score += 20
        triggers.append("price movement")

    if change >= 1:
        score += 20

    # High intrawindow volatility
    if price_range >= 1:
        score += 20
        triggers.append("volatility")

    # Strong directional trade imbalance
# Only consider trade imbalance when we have
# enough observations to make it meaningful
    if stats["trades"] >= 10:

        if buy_pressure >= 70:
            score += 20
            triggers.append("buy pressure")

        elif buy_pressure <= 30:
            score += 20
            triggers.append("sell pressure")

    # Liquidations
    if stats["liquidations"] > 0:
        score += 20
        triggers.append("liquidations")

    return min(score, 100), triggers


# ==========================================
# DASHBOARD
# ==========================================

def print_dashboard():

    results = []

    for symbol in MARKETS:

        stats = calculate_stats(symbol)

        if stats is None:
            continue

        score, triggers = calculate_score(stats)

        stats["score"] = score
        stats["triggers"] = triggers

        results.append(stats)

    # Most unusual markets first
    results.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    print("\n")
    print("=" * 94)
    print("                         SENTINEL MULTI-MARKET SCANNER")
    print("=" * 94)

    print(
        f"{'MARKET':<8}"
        f"{'PRICE':>14}"
        f"{'5M %':>10}"
        f"{'RANGE':>10}"
        f"{'TRADES':>10}"
        f"{'BUY %':>10}"
        f"{'SCORE':>10}"
    )

    print("-" * 94)

    for stats in results:

        print(
            f"{stats['symbol']:<8}"
            f"${stats['price']:>13,.4f}"
            f"{stats['change']:>+9.2f}%"
            f"{stats['range']:>9.2f}%"
            f"{stats['trades']:>10}"
            f"{stats['buy_pressure']:>9.1f}%"
            f"{stats['score']:>10}"
        )

    print("-" * 94)

    if results:

        leader = results[0]

        print(
            f"\nMost unusual market: "
            f"{leader['symbol']} "
            f"(score {leader['score']}/100)"
        )

        if leader["triggers"]:
            print(
                "Triggers: "
                + ", ".join(leader["triggers"])
            )

    print("=" * 94)
    print("Listening for Injective events...")


# ==========================================
# MAIN
# ==========================================

async def main():

    network = Network.mainnet()

    initialize_database()


    migrate_database()

    await discover_markets(network)

    asyncio.create_task(
        database_window_clock()
    )

    print("Sentinel Multi-Market Scanner")
    print(
    "Markets: "
    + " | ".join(MARKETS.keys())
    )
    print("Rolling window: 5 minutes")
    print("Press CTRL+C to stop.\n")

    last_dashboard = 0
    last_heartbeat = 0

    async def callback(event):

        nonlocal last_dashboard, last_heartbeat

        for trade in event["derivativeTrades"]:
            process_trade(trade)

        now = time.time()

        if (
        event["derivativeTrades"]
        and now - last_heartbeat >= 15
        ):
            update_heartbeat(
                component="scanner",
                status="ONLINE",
                details="Injective stream receiving trades"
            )

            last_heartbeat = now

    reconnect_delay = 5
    max_reconnect_delay = 60

    while True:

        client = ChainStreamClient(network)

        promoted_ids_at_connect = (
            load_promoted_market_ids()
        )

        listener_task = None
        promotion_task = None

        try:

            logger.info(
                "Connecting to Injective stream..."
            )

            print(
                "Connecting to Injective stream..."
            )

            listener_task = asyncio.create_task(
                client.listen(
                    callback=callback,

                    derivative_trades_filter=
                    chain_stream_pb.TradesFilter(
                        market_ids=list(
                            MARKETS.values()
                        )
                    ),
                )
            )

            promotion_task = asyncio.create_task(
                wait_for_promotion_change(
                    promoted_ids_at_connect
                )
            )

            done, pending = await asyncio.wait(
                {
                    listener_task,
                    promotion_task,
                },
                return_when=asyncio.FIRST_COMPLETED,
            )

            # ----------------------------------
            # PROMOTION SET CHANGED
            # ----------------------------------

            if promotion_task in done:

                if listener_task is not None:
                    listener_task.cancel()

                    try:
                        await listener_task

                    except asyncio.CancelledError:
                        pass

                await client.close()

                await discover_markets(network)

                print(
                    "Sentinel watchlist refreshed."
                )

                reconnect_delay = 5

                continue

            # ----------------------------------
            # STREAM ENDED / FAILED
            # ----------------------------------

            if listener_task in done:

                # Propagate any exception raised
                # by the stream listener into the
                # existing reconnect handler.
                await listener_task

                reconnect_delay = 5

        except asyncio.CancelledError:

            logger.info(
                "Injective stream task cancelled."
            )

            raise

        except Exception as error:

            logger.exception(
                "Injective stream disconnected: %s",
                error
            )

            print(
                "\n⚠ Injective stream disconnected."
            )

            print(
                f"Reason: {error}"
            )

            print(
                f"Reconnecting in "
                f"{reconnect_delay} seconds...\n"
            )

            await asyncio.sleep(
                reconnect_delay
            )

            reconnect_delay = min(
                reconnect_delay * 2,
                max_reconnect_delay
            )

        finally:

            for task in (
                listener_task,
                promotion_task,
            ):

                if (
                    task is not None
                    and not task.done()
                ):
                    task.cancel()

            for task in (
                listener_task,
                promotion_task,
            ):

                if task is not None:

                    try:
                        await task

                    except asyncio.CancelledError:
                        pass

                    except Exception:
                        pass

            try:
                await client.close()

            except Exception as close_error:

                logger.warning(
                    "Error closing Injective client: %s",
                    close_error
                )

if __name__ == "__main__":

    if not acquire_single_instance_lock():
        sys.exit(1)

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nSentinel stopped.")

    finally:
        release_single_instance_lock()
