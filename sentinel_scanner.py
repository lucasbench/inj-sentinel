import asyncio
import time
import sqlite3
import sys

from sentinel_logging import setup_logger
from paper_engine import (
    update_event_outcomes,
    record_market_price_observation,
)
from anomaly_engine import process_latest_windows

from decision_engine import generate_trade_decisions
from paper_trading import (
    initialize_paper_trading_tables,
    open_paper_trade,
    update_open_paper_trades,
    update_live_paper_position,
    update_paper_positions_from_price,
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

# ==========================================
# POSITION MARKET MONITOR
# ==========================================

POSITION_MARK_POLL_SECONDS = 15

REFERENCE_PRICE_POLL_SECONDS = 30
# ==========================================
# POSITION MARKET-DATA HEALTH
# ==========================================
#
# These thresholds classify the reliability
# of the independent position mark-price feed.
#
# Health classification does NOT close trades.
# Risk actions remain a separate policy layer.

POSITION_HEALTH_DEGRADED_AGE_SECONDS = 45
POSITION_HEALTH_STALE_AGE_SECONDS = 90
POSITION_HEALTH_FAILURE_AGE_SECONDS = 180

POSITION_HEALTH_DEGRADED_FAILURES = 1
POSITION_HEALTH_STALE_FAILURES = 3
POSITION_HEALTH_DATA_FAILURES = 6

# ==========================================
# POSITION PRICE INTEGRITY
# ==========================================
#
# Mark price is independently validated
# against Injective top-of-book data.
#
# Threshold enforcement remains disabled
# while we collect real market observations.

POSITION_PRICE_INTEGRITY_ENABLED = True

# Observation thresholds only for now.
# These do NOT block or close positions.
POSITION_MAX_SPREAD_PCT = 2.0
POSITION_MAX_MARK_MID_DIVERGENCE_PCT = 1.0
# Observe first. When False, mark prices are collected
# and health is monitored but cannot close positions.
POSITION_MARK_EXECUTION_ENABLED = True

# Retired 2026-11-12 with the user's approval: the alert strategy had no
# edge after costs (strategy_lab/research/EXP002_paper_strategy_review.md).
# The scanner keeps collecting market data and alerts, and keeps managing
# already-open paper positions to their stop or target, but opens no new
# paper trades. The active strategies are FC3 carry and FC2 trend.
OPEN_NEW_PAPER_TRADES = False

# Sentinel will populate these automatically at startup
MARKETS = {}
MARKET_BY_ID = {}

# Start conservatively.
# We can increase this after validating the scanner.
MAX_MARKETS = 20

DB_FILE = Path("sentinel_history.db")

def save_live_watchlist(
    subscribed_markets,
    core_symbols,
    promoted_market_ids,
    position_market_ids=None
):

    now = int(time.time())

    position_market_ids = (
        set(position_market_ids)
        if position_market_ids
        else set()
    )

    with sqlite3.connect(
        DB_FILE,
        timeout=10
    ) as conn:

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

        for market in subscribed_markets:

            market_id = market["market_id"]
            symbol = market["symbol"]

            # Position ownership takes precedence.
            # If Sentinel has exposure to the market,
            # the subscription exists because risk
            # management requires it.
            if market_id in position_market_ids:
                source = "POSITION"

            elif symbol in core_symbols:
                source = "CORE"

            elif market_id in promoted_market_ids:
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
                market_id,
                symbol,
                market.get("ticker"),
                source,
                market.get("mark_price"),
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

    # Windows-only; imported here so the module can be
    # imported by tests on other platforms.
    import msvcrt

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

    import msvcrt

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

                validated_high_price REAL,
                validated_low_price REAL,
                validated_trade_count INTEGER,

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
            # Prices that passed the TRADE-price gate.
            # Only these may manage paper positions.
            "validated_high_price": "REAL",
            "validated_low_price": "REAL",
            "validated_trade_count": "INTEGER",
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

    # -------------------------
    # VALIDATED PRICE RANGE
    # -------------------------
    #
    # Raw OHLC above keeps every streamed trade for
    # research. Position management may only use trades
    # that passed the TRADE-price integrity gate.

    validated_prices = [
        trade["price"]
        for trade in window_trades
        if trade.get("price_validated") is True
    ]

    validated_high_price = (
        max(validated_prices)
        if validated_prices
        else None
    )

    validated_low_price = (
        min(validated_prices)
        if validated_prices
        else None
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
                    short_liquidations,

                    validated_high_price,
                    validated_low_price,
                    validated_trade_count
                )
                VALUES (
                    ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?,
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
                short_liquidations,

                validated_high_price,
                validated_low_price,
                len(validated_prices),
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

    with sqlite3.connect(DB_FILE, timeout=10) as conn:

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
class RecentTradeIds:
    """Trade ids already seen for one market, capped in size.

    Works like a set for add / in / discard. Once it holds more than
    MAX_SEEN_TRADE_IDS ids it forgets the oldest, so a scanner that runs
    for weeks does not keep every trade id it ever saw in memory.
    """

    def __init__(self):
        self._ids = {}

    def __contains__(self, trade_id):
        return trade_id in self._ids

    def __len__(self):
        return len(self._ids)

    def add(self, trade_id):
        self._ids[trade_id] = None
        while len(self._ids) > MAX_SEEN_TRADE_IDS:
            del self._ids[next(iter(self._ids))]

    def discard(self, trade_id):
        self._ids.pop(trade_id, None)


MAX_SEEN_TRADE_IDS = 50_000

seen_trade_ids = defaultdict(RecentTradeIds)
database_windows = defaultdict(list)


def load_open_position_market_ids():

    if not DB_FILE.exists():
        return {}

    try:

        with sqlite3.connect(DB_FILE) as conn:

            conn.row_factory = sqlite3.Row

            # Positions carry their own market_id
            # (see paper_trading.migrate_paper_trade_market_ids).
            rows = conn.execute("""
                SELECT DISTINCT
                    pt.symbol,
                    pt.market_id
                FROM paper_trades pt
                WHERE pt.status = 'OPEN'
                  AND pt.market_id IS NOT NULL
                  AND pt.market_id != ''
            """).fetchall()

        return {
            row["symbol"]: row["market_id"]
            for row in rows
        }

    except sqlite3.Error as error:

        db_logger.warning(
            "Could not load open-position markets: %s",
            error
        )

        return {}

def load_reference_price_markets():

    if not DB_FILE.exists():
        return {}

    now = int(time.time())

    try:

        with sqlite3.connect(DB_FILE) as conn:

            conn.row_factory = sqlite3.Row

            rows = conn.execute("""
                WITH identified AS (
                    SELECT symbol, market_id, ticker, 'WATCHLIST' AS source,
                           0 AS priority, 0 AS last_seen
                    FROM live_watchlist
                    WHERE market_id IS NOT NULL AND market_id != ''

                    UNION ALL

                    SELECT symbol, market_id, injective_ticker, 'HISTORICAL',
                           1, COALESCE(last_seen, 0)
                    FROM market_promotions
                    WHERE promotion_state = 'PROMOTED'
                      AND market_id IS NOT NULL AND market_id != ''

                    UNION ALL

                    SELECT symbol, market_id, symbol, 'HISTORICAL', 2, 0
                    FROM paper_trades
                    WHERE status = 'OPEN'
                      AND market_id IS NOT NULL AND market_id != ''
                ),
                pending_symbols AS (
                    SELECT DISTINCT symbol
                    FROM paper_events
                    -- Horizon m is measured from the event window's
                    -- close (window_start + 300). The MARK fallback
                    -- for horizon m reads observations in
                    --   [window_start + m*60 + 300,
                    --    window_start + m*60 + 600]
                    -- (see paper_engine.find_future_price), so a
                    -- horizon is recoverable until
                    -- window_start + m*60 + 600.
                    WHERE (price_5m IS NULL AND ? <= window_start + 900)
                       OR (price_15m IS NULL AND ? <= window_start + 1500)
                       OR (price_30m IS NULL AND ? <= window_start + 2400)
                       OR (price_60m IS NULL AND ? <= window_start + 4200)
                ),
                known_markets AS (
                    SELECT symbol, market_id, ticker, source, priority, last_seen
                    FROM identified
                    UNION ALL
                    SELECT symbol, market_id, injective_ticker, 'HISTORICAL',
                           3, COALESCE(last_seen, 0)
                    FROM market_promotions
                    WHERE market_id IS NOT NULL AND market_id != ''
                ),
                unique_pending AS (
                    SELECT km.symbol, MIN(km.market_id) AS market_id
                    FROM known_markets km
                    JOIN pending_symbols ps ON ps.symbol = km.symbol
                    GROUP BY km.symbol
                    HAVING COUNT(DISTINCT km.market_id) = 1
                ),
                candidates AS (
                    SELECT * FROM identified
                    UNION ALL
                    SELECT km.*
                    FROM known_markets km
                    JOIN unique_pending up
                      ON up.symbol = km.symbol AND up.market_id = km.market_id
                ),
                ranked AS (
                    SELECT *,
                           ROW_NUMBER() OVER (
                               PARTITION BY market_id
                               ORDER BY priority, last_seen DESC
                           ) AS rn
                    FROM candidates
                )
                SELECT symbol, market_id, ticker, source
                FROM ranked
                WHERE rn = 1
                ORDER BY symbol, market_id
            """, (
                now,
                now,
                now,
                now,
            )).fetchall()

        return {
            row["market_id"]: {
                "symbol": row["symbol"],
                "market_id": row["market_id"],
                "ticker": row["ticker"],
                "source": row["source"],
            }
            for row in rows
        }

    except sqlite3.Error as error:

        db_logger.warning(
            "Could not load reference-price markets: %s",
            error
        )

        return {}


def load_open_position_markets():

    if not DB_FILE.exists():
        return []

    try:

        with sqlite3.connect(DB_FILE) as conn:

            conn.row_factory = sqlite3.Row

            # Independent of Universe Radar / promotion
            # state: the position's own market_id is used.
            #
            # The watchlist only supplies a display ticker.
            # Monitoring an open position must not depend
            # on that table existing.
            has_watchlist = conn.execute("""
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'live_watchlist'
            """).fetchone() is not None

            if has_watchlist:

                rows = conn.execute("""
                    SELECT DISTINCT
                        pt.symbol,
                        pt.market_id,
                        COALESCE(
                            lw.ticker,
                            pt.symbol
                        ) AS injective_ticker

                    FROM paper_trades pt

                    LEFT JOIN live_watchlist lw
                        ON lw.market_id = pt.market_id

                    WHERE pt.status = 'OPEN'
                      AND pt.market_id IS NOT NULL
                      AND pt.market_id != ''

                    ORDER BY pt.symbol
                """).fetchall()

            else:

                rows = conn.execute("""
                    SELECT DISTINCT
                        pt.symbol,
                        pt.market_id,
                        pt.symbol AS injective_ticker

                    FROM paper_trades pt

                    WHERE pt.status = 'OPEN'
                      AND pt.market_id IS NOT NULL
                      AND pt.market_id != ''

                    ORDER BY pt.symbol
                """).fetchall()

            unmapped = conn.execute("""
                SELECT COUNT(*)
                FROM paper_trades
                WHERE status = 'OPEN'
                  AND (market_id IS NULL OR market_id = '')
            """).fetchone()[0]

        if unmapped:
            db_logger.error(
                "Open paper positions without market_id "
                "cannot be MARK-monitored | count=%s",
                unmapped,
            )

        return [
            {
                "symbol": row["symbol"],
                "market_id": row["market_id"],
                "ticker": row["injective_ticker"],
            }
            for row in rows
        ]

    except sqlite3.Error as error:

        db_logger.warning(
            "Could not load open-position markets: %s",
            error
        )

        return []

async def discover_markets(network):

    global MARKETS
    global MARKET_BY_ID

    print("Discovering Injective markets...")

    client = AsyncClient(network)

    promoted_market_ids = load_promoted_market_ids()

    open_position_markets = (
    load_open_position_market_ids()
    )

    open_position_market_ids = set(
        open_position_markets.values()
    )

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
            and market_id not in open_position_market_ids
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

    # ------------------------------------------
    # PIN OPEN POSITION MARKETS
    # ------------------------------------------
    #
    # MAX_MARKETS limits discovery/watchlist
    # selection only. Markets with open positions
    # remain subscribed independently until the
    # final position for that symbol is closed.

    position_pinned = []

    for market in candidates:

        if (
            market["market_id"]
            not in open_position_market_ids
        ):
            continue

        already_selected = any(
            existing["market_id"]
            == market["market_id"]
            for existing in selected
        )

        if not already_selected:
            position_pinned.append(market)


    subscribed_markets = (
        selected + position_pinned
    )


    MARKETS = {
        market["symbol"]: market["market_id"]
        for market in subscribed_markets
    }

    MARKET_BY_ID = {
        market_id: symbol
        for symbol, market_id in MARKETS.items()
    }

    save_live_watchlist(
        subscribed_markets,
        core_symbols,
        promoted_market_ids,
        open_position_market_ids
    )

    print(
        f"Eligible crypto perpetuals: "
        f"{len(candidates)}"
    )

    print(
        f"Markets selected: "
        f"{len(selected)}"
    )

    print(
    f"Open-position markets pinned: "
    f"{len(position_pinned)}"
    )

    print(
        f"Total stream subscriptions: "
        f"{len(subscribed_markets)}"
    )

    if position_pinned:

        print("\n===== POSITION-PINNED MARKETS =====")

        for market in position_pinned:

            print(
                f"{market['symbol']:<8} "
                f"${market['mark_price']:>12,.4f} "
                f"POSITION"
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

#Process DB window

def process_database_window(symbol, trade):
    database_windows[symbol].append(trade)


def process_paper_trading():

    decisions = generate_trade_decisions()

    opened = 0
    skipped = 0

    for decision in decisions:

        if not OPEN_NEW_PAPER_TRADES:
            skipped += 1
            continue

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

    # Legacy OHLC exits are disabled because market_windows
    # are matched by symbol rather than exact market_id.
    # Positions are managed through market-ID-aware TRADE/MARK paths.
    management = {
        "closed_trades": [],
        "trades_closed": 0,
        "open_trades_checked": 0,
    }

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

def initialize_position_market_health():

    with sqlite3.connect(
        DB_FILE,
        timeout=10
    ) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS position_market_health (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,

                last_mark_price REAL,

                last_attempt_at INTEGER,
                last_success_at INTEGER,
                last_failure_at INTEGER,

                consecutive_failures INTEGER
                    NOT NULL DEFAULT 0,

                total_successes INTEGER
                    NOT NULL DEFAULT 0,

                total_failures INTEGER
                    NOT NULL DEFAULT 0,

                last_error TEXT,

                health_status TEXT
                    NOT NULL DEFAULT 'UNKNOWN',

                health_changed_at INTEGER,

                updated_at INTEGER NOT NULL
            )
        """)

        conn.commit()

def initialize_position_price_integrity():

    with sqlite3.connect(
        DB_FILE,
        timeout=10
    ) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS position_price_integrity (
                market_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,

                mark_price REAL,
                best_bid REAL,
                best_ask REAL,
                mid_price REAL,

                spread_pct REAL,
                mark_mid_divergence_pct REAL,

                integrity_status TEXT
                    NOT NULL DEFAULT 'UNKNOWN',

                last_error TEXT,

                observed_at INTEGER,
                updated_at INTEGER NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS
            position_price_integrity_history (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,

                mark_price REAL NOT NULL,
                best_bid REAL NOT NULL,
                best_ask REAL NOT NULL,
                mid_price REAL,

                spread_pct REAL,
                mark_mid_divergence_pct REAL,

                integrity_status TEXT NOT NULL,

                observed_at INTEGER NOT NULL
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_position_price_integrity_history_market_time

            ON position_price_integrity_history (
                market_id,
                observed_at
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_position_price_integrity_history_symbol_time

            ON position_price_integrity_history (
                symbol,
                observed_at
            )
        """)
        conn.commit()

def calculate_position_price_integrity(
    mark_price,
    best_bid,
    best_ask
):

    try:
        mark_price = float(mark_price)
        best_bid = float(best_bid)
        best_ask = float(best_ask)

    except (TypeError, ValueError):

        return {
            "status": "INVALID",
            "reason": "non-numeric price",
        }

    if (
        mark_price <= 0
        or best_bid <= 0
        or best_ask <= 0
    ):
        return {
            "status": "INVALID",
            "reason": "non-positive price",
        }

    if best_bid > best_ask:
        return {
            "status": "INVALID",
            "reason": "crossed order book",
        }

    mid_price = (
        best_bid + best_ask
    ) / 2.0

    spread_pct = (
        (best_ask - best_bid)
        / mid_price
        * 100
    )

    mark_mid_divergence_pct = (
        abs(mark_price - mid_price)
        / mid_price
        * 100
    )

    if (
        spread_pct
        > POSITION_MAX_SPREAD_PCT
        or mark_mid_divergence_pct
        > POSITION_MAX_MARK_MID_DIVERGENCE_PCT
    ):
        status = "SUSPICIOUS"

    else:
        status = "VALID"

    return {
        "status": status,
        "reason": None,
        "mid_price": mid_price,
        "spread_pct": spread_pct,
        "mark_mid_divergence_pct":
            mark_mid_divergence_pct,
    }


def evaluate_position_execution_gate(
    health_status,
    integrity_status
):
    """
    Decide whether a market observation is trusted enough
    to manage an open paper position.

    This function does not close positions.
    It only returns an execution decision.
    """

    if health_status != "HEALTHY":

        return {
            "allowed": False,
            "reason": (
                "MARKET_HEALTH_"
                f"{health_status or 'UNKNOWN'}"
            ),
        }

    if integrity_status != "VALID":

        return {
            "allowed": False,
            "reason": (
                "PRICE_INTEGRITY_"
                f"{integrity_status or 'UNKNOWN'}"
            ),
        }

    return {
        "allowed": True,
        "reason": "EXECUTION_ALLOWED",
    }

def record_position_price_integrity(
    symbol,
    market_id,
    mark_price,
    best_bid,
    best_ask,
    result,
    observed_at=None
):

    if observed_at is None:
        observed_at = int(time.time())

    with sqlite3.connect(
        DB_FILE,
        timeout=5
    ) as conn:

        conn.execute("""
            INSERT INTO position_price_integrity (
                market_id,
                symbol,
                mark_price,
                best_bid,
                best_ask,
                mid_price,
                spread_pct,
                mark_mid_divergence_pct,
                integrity_status,
                last_error,
                observed_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?
            )

            ON CONFLICT(market_id)
            DO UPDATE SET

                symbol =
                    excluded.symbol,

                mark_price =
                    excluded.mark_price,

                best_bid =
                    excluded.best_bid,

                best_ask =
                    excluded.best_ask,

                mid_price =
                    excluded.mid_price,

                spread_pct =
                    excluded.spread_pct,

                mark_mid_divergence_pct =
                    excluded.mark_mid_divergence_pct,

                integrity_status =
                    excluded.integrity_status,

                last_error =
                    excluded.last_error,

                observed_at =
                    excluded.observed_at,

                updated_at =
                    excluded.updated_at
        """, (
            market_id,
            symbol,
            float(mark_price),
            float(best_bid) if best_bid is not None else None,
            float(best_ask) if best_ask is not None else None,
            result.get("mid_price"),
            result.get("spread_pct"),
            result.get(
                "mark_mid_divergence_pct"
            ),
            result["status"],
            result.get("reason"),
            observed_at,
            observed_at,
        ))
        if best_bid is not None and best_ask is not None:
            conn.execute("""
            INSERT INTO position_price_integrity_history (
                market_id,
                symbol,
                mark_price,
                best_bid,
                best_ask,
                mid_price,
                spread_pct,
                mark_mid_divergence_pct,
                integrity_status,
                observed_at
            )
            VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?
            )
        """, (
            market_id,
            symbol,
            float(mark_price),
            float(best_bid) if best_bid is not None else None,
            float(best_ask) if best_ask is not None else None,
            result.get("mid_price"),
            result.get("spread_pct"),
            result.get(
                "mark_mid_divergence_pct"
            ),
            result["status"],
            observed_at,
        ))
        conn.commit()


def classify_position_market_health(
    last_success_at,
    consecutive_failures,
    now=None
):
    """
    Classify position market-data health.

    This function is deliberately policy-free:
    it reports data health but does not take
    trading action.
    """

    if now is None:
        now = int(time.time())

    failures = int(
        consecutive_failures or 0
    )

    # No successful observation has ever
    # been recorded for this market.
    if last_success_at is None:

        if (
            failures
            >= POSITION_HEALTH_DATA_FAILURES
        ):
            return "DATA_FAILURE"

        if (
            failures
            >= POSITION_HEALTH_STALE_FAILURES
        ):
            return "STALE"

        if (
            failures
            >= POSITION_HEALTH_DEGRADED_FAILURES
        ):
            return "DEGRADED"

        return "OBSERVING"

    age_seconds = max(
        0,
        now - int(last_success_at)
    )

    # Severe failure condition.
    if (
        failures
        >= POSITION_HEALTH_DATA_FAILURES
        or age_seconds
        > POSITION_HEALTH_FAILURE_AGE_SECONDS
    ):
        return "DATA_FAILURE"

    # Feed is stale enough that position
    # management should not trust it as live.
    if (
        failures
        >= POSITION_HEALTH_STALE_FAILURES
        or age_seconds
        > POSITION_HEALTH_STALE_AGE_SECONDS
    ):
        return "STALE"

    # Early warning state.
    if (
        failures
        >= POSITION_HEALTH_DEGRADED_FAILURES
        or age_seconds
        > POSITION_HEALTH_DEGRADED_AGE_SECONDS
    ):
        return "DEGRADED"

    return "HEALTHY"

def refresh_position_market_health(
    market_id,
    evaluated_at=None
):
    """
    Recalculate and persist market-data health.

    health_changed_at changes only when the
    classified health state actually changes.
    """

    if evaluated_at is None:
        evaluated_at = int(time.time())

    with sqlite3.connect(
        DB_FILE,
        timeout=5
    ) as conn:

        conn.row_factory = sqlite3.Row

        row = conn.execute("""
            SELECT
                last_success_at,
                consecutive_failures,
                health_status,
                health_changed_at
            FROM position_market_health
            WHERE market_id = ?
        """, (
            market_id,
        )).fetchone()

        if row is None:
            return None

        old_status = row["health_status"]

        new_status = classify_position_market_health(
            last_success_at=row["last_success_at"],
            consecutive_failures=row[
                "consecutive_failures"
            ],
            now=evaluated_at,
        )

        if new_status != old_status:

            conn.execute("""
                UPDATE position_market_health
                SET
                    health_status = ?,
                    health_changed_at = ?,
                    updated_at = ?
                WHERE market_id = ?
            """, (
                new_status,
                evaluated_at,
                evaluated_at,
                market_id,
            ))

            db_logger.warning(
                "Position market health changed | "
                "market_id=%s | %s -> %s",
                market_id,
                old_status,
                new_status,
            )

        else:

            conn.execute("""
                UPDATE position_market_health
                SET updated_at = ?
                WHERE market_id = ?
            """, (
                evaluated_at,
                market_id,
            ))

        conn.commit()

        return {
            "old_status": old_status,
            "new_status": new_status,
            "changed": new_status != old_status,
        }

def record_position_mark_success(
    symbol,
    market_id,
    mark_price,
    observed_at=None
):

    if observed_at is None:
        observed_at = int(time.time())

    with sqlite3.connect(
        DB_FILE,
        timeout=5
    ) as conn:

        conn.execute("""
            INSERT INTO position_market_health (
                market_id,
                symbol,
                last_mark_price,
                last_attempt_at,
                last_success_at,
                last_failure_at,
                consecutive_failures,
                total_successes,
                total_failures,
                last_error,
                health_status,
                health_changed_at,
                updated_at
            )
            VALUES (
                ?, ?, ?,
                ?, ?,
                NULL,
                0,
                1,
                0,
                NULL,
                'OBSERVING',
                ?,
                ?
            )

            ON CONFLICT(market_id)
            DO UPDATE SET

                symbol =
                    excluded.symbol,

                last_mark_price =
                    excluded.last_mark_price,

                last_attempt_at =
                    excluded.last_attempt_at,

                last_success_at =
                    excluded.last_success_at,

                consecutive_failures = 0,

                total_successes =
                    position_market_health.total_successes + 1,

                last_error = NULL,

                updated_at =
                    excluded.updated_at
        """, (
            market_id,
            symbol,
            float(mark_price),
            observed_at,
            observed_at,
            observed_at,
            observed_at,
        ))

        conn.commit()

    return refresh_position_market_health(
        market_id,
        evaluated_at=observed_at,
    )

def record_position_mark_failure(
    symbol,
    market_id,
    error,
    attempted_at=None
):

    if attempted_at is None:
        attempted_at = int(time.time())

    error_text = str(error)

    # Prevent an unexpectedly huge exception
    # from bloating the database.
    error_text = error_text[:1000]

    with sqlite3.connect(
        DB_FILE,
        timeout=5
    ) as conn:

        conn.execute("""
            INSERT INTO position_market_health (
                market_id,
                symbol,
                last_mark_price,
                last_attempt_at,
                last_success_at,
                last_failure_at,
                consecutive_failures,
                total_successes,
                total_failures,
                last_error,
                health_status,
                health_changed_at,
                updated_at
            )
            VALUES (
                ?, ?,
                NULL,
                ?,
                NULL,
                ?,
                1,
                0,
                1,
                ?,
                'OBSERVING',
                ?,
                ?
            )

            ON CONFLICT(market_id)
            DO UPDATE SET

                symbol =
                    excluded.symbol,

                last_attempt_at =
                    excluded.last_attempt_at,

                last_failure_at =
                    excluded.last_failure_at,

                consecutive_failures =
                    position_market_health.consecutive_failures + 1,

                total_failures =
                    position_market_health.total_failures + 1,

                last_error =
                    excluded.last_error,

                updated_at =
                    excluded.updated_at
        """, (
            market_id,
            symbol,
            attempted_at,
            attempted_at,
            error_text,
            attempted_at,
            attempted_at,
        ))

        conn.commit()

    refresh_position_market_health(
        market_id,
        evaluated_at=attempted_at,
    )

def sweep_position_market_health(
    evaluated_at=None
):
    """
    Re-evaluate market-data health only for markets
    that currently back an OPEN paper position.

    Historical health rows are retained for telemetry,
    but closed-position markets are not treated as
    active risk.
    """

    if evaluated_at is None:
        evaluated_at = int(time.time())

    with sqlite3.connect(
        DB_FILE,
        timeout=5
    ) as conn:

        conn.row_factory = sqlite3.Row

        rows = conn.execute("""
            SELECT DISTINCT
                pmh.market_id
            FROM position_market_health pmh

            INNER JOIN paper_trades pt
                ON pt.market_id = pmh.market_id

            WHERE pt.status = 'OPEN'
        """).fetchall()

    results = []

    for row in rows:

        market_id = row["market_id"]

        result = refresh_position_market_health(
            market_id,
            evaluated_at=evaluated_at,
        )

        if result is not None:

            results.append({
                "market_id": market_id,
                **result,
            })

    return results

async def position_market_monitor(network):
    """
    Independent market-data monitor for open paper positions.

    This service is intentionally independent from:
        - Universe Radar
        - promotion state
        - activity ranking
        - ChainStream trade activity

    An open position remains monitored until it is closed.
    """
    initialize_position_market_health()
    initialize_position_price_integrity()

    print(
        "Position market monitor started "
        f"(poll={POSITION_MARK_POLL_SECONDS}s, "
        f"execution="
        f"{'ENABLED' if POSITION_MARK_EXECUTION_ENABLED else 'OBSERVE-ONLY'})"
    )

    client = AsyncClient(network)

    try:

        while True:

            cycle_started = int(time.time())

            try:

                sweep_position_market_health(
                    evaluated_at=cycle_started
                )

            except sqlite3.Error as error:

                db_logger.warning(
                    "Position market health sweep failed: %s",
                    error,
                )

            markets = load_open_position_markets()

            if not markets:

                await asyncio.sleep(
                    POSITION_MARK_POLL_SECONDS
                )

                continue

            for market in markets:

                symbol = market["symbol"]
                market_id = market["market_id"]

                try:

                    response = (
                        await client.fetch_chain_derivative_market(
                            market_id=market_id
                        )
                    )

                    market_data = response.get(
                        "market",
                        {}
                    )

                    mark_price_raw = market_data.get(
                        "markPrice"
                    )

                    if mark_price_raw is None:
                        raise ValueError(
                            "markPrice missing from response"
                        )

                    mark_price = (
                        int(mark_price_raw)
                        / 10**18
                    )

                    if mark_price <= 0:
                        raise ValueError(
                            f"invalid mark price: {mark_price}"
                        )

                    price_time = int(time.time())

                    # Fail closed if integrity checking is
                    # switched off: the execution gate below
                    # requires a VALID integrity status.
                    integrity = {
                        "status": "INTEGRITY_DISABLED",
                    }

                    # MARK health is independent of order-book
                    # availability, so record it before the
                    # top-of-book fetch (which can fail).
                    health_result = record_position_mark_success(
                        symbol=symbol,
                        market_id=market_id,
                        mark_price=mark_price,
                        observed_at=price_time,
                    )

                    # ----------------------------------
                    # PRICE INTEGRITY
                    # ----------------------------------

                    if POSITION_PRICE_INTEGRITY_ENABLED:

                        tob_response = (
                            await client.fetch_derivative_mid_price_and_tob(
                                market_id=market_id
                            )
                        )

                        best_bid_raw = tob_response.get(
                            "bestBuyPrice"
                        )

                        best_ask_raw = tob_response.get(
                            "bestSellPrice"
                        )

                        if (
                            best_bid_raw in (None, "")
                            or best_ask_raw in (None, "")
                        ):
                            best_bid = None
                            best_ask = None
                            integrity = {
                                "status": "INVALID",
                                "reason": "top-of-book bid/ask unavailable",
                            }
                        else:
                            best_bid = int(best_bid_raw) / 10**18
                            best_ask = int(best_ask_raw) / 10**18
                            integrity = calculate_position_price_integrity(
                                mark_price,
                                best_bid,
                                best_ask,
                            )

                        record_position_price_integrity(
                            symbol=symbol,
                            market_id=market_id,
                            mark_price=mark_price,
                            best_bid=best_bid,
                            best_ask=best_ask,
                            result=integrity,
                            observed_at=price_time,
                        )

                        db_logger.info(
                            "Position price integrity | "
                            "symbol=%s | status=%s | "
                            "mark=%s | mid=%s | "
                            "spread_pct=%s | divergence_pct=%s",
                            symbol,
                            integrity["status"],
                            mark_price,
                            integrity.get("mid_price"),
                            integrity.get("spread_pct"),
                            integrity.get(
                                "mark_mid_divergence_pct"
                            ),
                        )

                    # ----------------------------------
                    # RECORD MARKET-DATA HEALTH
                    # ----------------------------------

                    record_market_price_observation(
                        symbol=symbol,
                        observed_at=price_time,
                        price=mark_price,
                        price_source="MARK",
                    )

                    # ----------------------------------
                    # UPDATE MARKET STATE
                    # ----------------------------------

                    update_live_market_price(
                        market_id,
                        mark_price
                    )

                    db_logger.info(
                        "Position mark observed | "
                        "symbol=%s | price=%s | "
                        "market_id=%s",
                        symbol,
                        mark_price,
                        market_id,
                    )

                    # ----------------------------------
                    # POSITION EXECUTION GATE
                    # ----------------------------------
                    #
                    # A mark price may manage a position only
                    # when:
                    #
                    #   1. market-data health is HEALTHY
                    #   2. price integrity is VALID
                    #   3. mark execution is enabled
                    #
                    # Health/integrity failures fail closed.

                    # Use the health status actually persisted
                    # in position_market_health. The previous
                    # code classified synthetic inputs
                    # (fresh success, zero failures), which
                    # could only ever return HEALTHY.
                    #
                    # Note: right after a successful poll the
                    # stored status is normally HEALTHY too;
                    # the substantive protection for this
                    # path is the integrity check. Reading the
                    # stored row makes the gate truthful and
                    # fail-closed if the row is missing.
                    health_status = (
                        health_result["new_status"]
                        if health_result
                        else "UNKNOWN"
                    )

                    integrity_status = integrity.get(
                        "status"
                    )

                    execution_gate = (
                        evaluate_position_execution_gate(
                            health_status=health_status,
                            integrity_status=integrity_status,
                        )
                    )

                    if not execution_gate["allowed"]:

                        db_logger.warning(
                            "Position execution blocked | "
                            "symbol=%s | market_id=%s | "
                            "health=%s | integrity=%s | "
                            "reason=%s | mark=%s",
                            symbol,
                            market_id,
                            health_status,
                            integrity_status,
                            execution_gate["reason"],
                            mark_price,
                        )

                    elif not POSITION_MARK_EXECUTION_ENABLED:

                        db_logger.info(
                            "Position execution would be allowed | "
                            "symbol=%s | market_id=%s | "
                            "health=%s | integrity=%s | "
                            "mark=%s | mode=OBSERVE_ONLY",
                            symbol,
                            market_id,
                            health_status,
                            integrity_status,
                            mark_price,
                        )

                    else:

                        result = (
                            update_paper_positions_from_price(
                                symbol=symbol,
                                current_price=mark_price,
                                price_source="MARK",
                                price_updated_at=price_time,
                                market_id=market_id,
                            )
                        )

                        db_logger.info(
                            "Position execution allowed | "
                            "symbol=%s | market_id=%s | "
                            "health=%s | integrity=%s | "
                            "mark=%s | positions_checked=%s | "
                            "positions_closed=%s",
                            symbol,
                            market_id,
                            health_status,
                            integrity_status,
                            mark_price,
                            result["checked"],
                            result["closed"],
                        )

                        for closed_trade in (
                            result["closed_trades"]
                        ):

                            db_logger.info(
                                "Paper position closed from mark | "
                                "trade_id=%s | symbol=%s | "
                                "reason=%s | trigger_price=%s | "
                                "exit_price=%s | pnl=%.4f",
                                closed_trade["trade_id"],
                                closed_trade["symbol"],
                                closed_trade["exit_reason"],
                                closed_trade["trigger_price"],
                                closed_trade["exit_price"],
                                closed_trade["pnl_amount"],
                            )

                except asyncio.CancelledError:
                    raise

                except Exception as error:
                    
                    record_position_mark_failure(
                        symbol=symbol,
                        market_id=market_id,
                        error=error,
                    )

                    db_logger.warning(
                        "Position mark fetch failed | "
                        "symbol=%s | market_id=%s | %s",
                        symbol,
                        market_id,
                        error,
                    )

            elapsed = (
                int(time.time())
                - cycle_started
            )

            sleep_seconds = max(
                1,
                POSITION_MARK_POLL_SECONDS
                - elapsed
            )

            await asyncio.sleep(
                sleep_seconds
            )

    except asyncio.CancelledError:

        db_logger.info(
            "Position market monitor cancelled."
        )

        raise

    finally:

        try:
            await client.close()

        except Exception as error:

            db_logger.warning(
                "Error closing position "
                "market monitor client: %s",
                error,
            )

def record_reference_mark_failure(symbol, market_id, error):
    record_position_mark_failure(
        symbol=symbol,
        market_id=market_id,
        error=error,
    )


async def reference_price_monitor(network):
    """
    Lightweight independent mark-price collector for:

        - current live-watchlist markets
        - open paper-position markets
        - symbols with recoverable pending evaluations

    This monitor records reference prices only.

    It does NOT:
        - evaluate position health
        - perform top-of-book integrity checks
        - close positions
        - generate signals
        - open trades
    """

    print(
        "Reference price monitor started "
        f"(poll={REFERENCE_PRICE_POLL_SECONDS}s)"
    )

    client = AsyncClient(network)

    try:

        while True:

            targets = load_reference_price_markets()

            if not targets:

                await asyncio.sleep(
                    REFERENCE_PRICE_POLL_SECONDS
                )

                continue

            cycle_started = int(time.time())
            recorded = 0
            failed = 0

            # Open positions retain their independent monitor.
            open_market_ids = {
                market["market_id"]
                for market in load_open_position_markets()
            }

            semaphore = asyncio.Semaphore(5)

            async def process_reference_market(symbol, target):
                nonlocal recorded, failed

                async with semaphore:
                    market_id = target["market_id"]

                    try:

                        response = (
                            await asyncio.wait_for(
                                client.fetch_chain_derivative_market(
                                    market_id=market_id
                                ),
                                timeout=10,
                            )
                        )

                        market_data = response.get(
                            "market",
                            {}
                        )

                        mark_price_raw = market_data.get(
                            "markPrice"
                        )

                        if mark_price_raw is None:
                            raise ValueError(
                                "markPrice missing from response"
                            )

                        mark_price = (
                            int(mark_price_raw)
                            / 10**18
                        )

                        if mark_price <= 0:
                            raise ValueError(
                                f"invalid mark price: {mark_price}"
                            )

                        observed_at = int(time.time())

                        inserted = (
                            record_market_price_observation(
                                symbol=symbol,
                                observed_at=observed_at,
                                price=mark_price,
                                price_source="MARK",
                            )
                        )

                        if inserted:
                            recorded += 1

                        # MARK collection succeeds independently of TOB.
                        if market_id not in open_market_ids:
                            record_position_mark_success(
                                symbol=symbol,
                                market_id=market_id,
                                mark_price=mark_price,
                                observed_at=observed_at,
                            )

                        # Refresh pre-entry references without touching
                        # position execution or open-position monitoring.
                        if market_id not in open_market_ids:

                            if POSITION_PRICE_INTEGRITY_ENABLED:
                                try:
                                    tob_response = await asyncio.wait_for(
                                        client.fetch_derivative_mid_price_and_tob(
                                            market_id=market_id
                                        ),
                                        timeout=10,
                                    )

                                    best_bid_raw = tob_response.get("bestBuyPrice")
                                    best_ask_raw = tob_response.get("bestSellPrice")

                                    if (
                                        best_bid_raw is None
                                        or best_ask_raw is None
                                        or str(best_bid_raw).strip() == ""
                                        or str(best_ask_raw).strip() == ""
                                    ):
                                        raise ValueError(
                                            "top-of-book unavailable: empty bid/ask"
                                        )

                                    best_bid = int(best_bid_raw) / 10**18
                                    best_ask = int(best_ask_raw) / 10**18

                                    integrity = calculate_position_price_integrity(
                                        mark_price,
                                        best_bid,
                                        best_ask,
                                    )

                                    record_position_price_integrity(
                                        symbol=symbol,
                                        market_id=market_id,
                                        mark_price=mark_price,
                                        best_bid=best_bid,
                                        best_ask=best_ask,
                                        result=integrity,
                                        observed_at=observed_at,
                                    )

                                except asyncio.CancelledError:
                                    raise

                                except Exception as tob_error:
                                    db_logger.warning(
                                        "Order-book integrity unavailable | "
                                        "symbol=%s | market_id=%s | %s",
                                        symbol,
                                        market_id,
                                        tob_error,
                                    )

                                    try:
                                        record_position_price_integrity(
                                            symbol=symbol,
                                            market_id=market_id,
                                            mark_price=mark_price,
                                            best_bid=None,
                                            best_ask=None,
                                            result={
                                                "status": "INVALID",
                                                "reason": str(tob_error)[:1000],
                                            },
                                            observed_at=int(time.time()),
                                        )
                                    except Exception:
                                        db_logger.exception(
                                            "TOB integrity failure recording failed | "
                                            "symbol=%s | market_id=%s",
                                            symbol,
                                            market_id,
                                        )

                        # Keep live-watchlist telemetry fresh
                        # when this market is currently watched.
                        if target["source"] == "WATCHLIST":

                            update_live_market_price(
                                market_id,
                                mark_price
                            )

                    except asyncio.CancelledError:
                        raise

                    except Exception as error:

                        failed += 1

                        if (
                            market_id not in open_market_ids
                            and POSITION_PRICE_INTEGRITY_ENABLED
                        ):
                            try:
                                record_reference_mark_failure(
                                    symbol=symbol,
                                    market_id=market_id,
                                    error=error,
                                )
                            except Exception:
                                db_logger.exception(
                                    "Pre-entry health failure recording failed | "
                                    "symbol=%s | market_id=%s",
                                    symbol,
                                    market_id,
                                )

                        db_logger.warning(
                            "Reference price fetch failed | "
                            "symbol=%s | market_id=%s | %s",
                            symbol,
                            market_id,
                            error,
                        )

            await asyncio.gather(*(
                process_reference_market(target['symbol'], target)
                for symbol, target in targets.items()
            ))

            db_logger.info(
                "Reference price cycle completed | "
                "targets=%s | recorded=%s | "
                "failed=%s | started_at=%s",
                len(targets),
                recorded,
                failed,
                cycle_started,
            )

            await asyncio.sleep(
                REFERENCE_PRICE_POLL_SECONDS
            )

    except asyncio.CancelledError:

        db_logger.info(
            "Reference price monitor cancelled."
        )

        raise

    finally:

        try:
            await client.close_chain_channel()
            await client.close_chain_stream_channel()

        except Exception as error:

            db_logger.warning(
                "Error closing reference "
                "price monitor client: %s",
                error,
            )

async def supervise_task(name, factory, restart_delay=5):
    """
    Keep a background coroutine running.

    asyncio tasks that raise are otherwise lost silently:
    the exception is only reported when the task is garbage
    collected, while the rest of the scanner keeps running
    and the stream heartbeat still reports ONLINE.
    """

    while True:

        try:
            await factory()

            db_logger.error(
                "Background task exited unexpectedly | "
                "task=%s | restarting in %ss",
                name,
                restart_delay,
            )

        except asyncio.CancelledError:
            raise

        except Exception as error:

            db_logger.exception(
                "Background task crashed | task=%s | %s | "
                "restarting in %ss",
                name,
                error,
                restart_delay,
            )

            print(
                f"WARNING: background task {name} crashed "
                f"({error}). Restarting in {restart_delay}s."
            )

        update_heartbeat(
            component=name,
            status="RESTARTING",
            details="Background task crashed or exited; restarting",
        )

        await asyncio.sleep(restart_delay)


def persist_completed_windows(completed_window):
    """
    Save one completed window for every subscribed market.

    A failure for one market must not prevent the other
    markets, anomaly processing or paper trading from running.
    Returns the number of markets that failed to save.
    """

    failures = 0

    for symbol in list(MARKETS):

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

        try:

            if completed_trades:

                saved = save_market_window(
                    symbol,
                    completed_window,
                    completed_trades
                )

                if not saved:
                    failures += 1

            else:

                save_empty_market_window(
                    symbol,
                    completed_window
                )

        except Exception as error:

            failures += 1

            db_logger.exception(
                "Window save failed | symbol=%s | "
                "window=%s | %s",
                symbol,
                completed_window,
                error,
            )

        # Keep only trades belonging to future windows.
        # Done even after a failed save so the buffer
        # cannot grow without bound.
        database_windows[symbol] = [
            trade
            for trade in window_trades
            if (
                trade["timestamp"]
                >= completed_window
                + WINDOW_SECONDS
            )
        ]

    return failures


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

        save_failures = persist_completed_windows(
            completed_window
        )

        print(
            f"Saved window for "
            f"{len(MARKETS) - save_failures}/"
            f"{len(MARKETS)} markets."
        )

        cycle_errors = []

        if save_failures:
            cycle_errors.append(
                f"window save failures={save_failures}"
            )

        try:

            analysis_summary = process_latest_windows(
                completed_window
            )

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

            cycle_errors.append("anomaly processing")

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

        except Exception as error:

            # Previously only sqlite3.Error was caught here;
            # any other exception escaped and killed this task.
            cycle_errors.append("outcome update")

            db_logger.exception(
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

            cycle_errors.append("paper trading")

            db_logger.exception(
                "Paper trading cycle failed: %s",
                error
            )

            print(
                "WARNING: Paper trading cycle failed. "
                "Scanner will continue."
            )

        # Independent liveness signal for the window
        # pipeline. The stream heartbeat ("scanner")
        # only proves trades are arriving.
        update_heartbeat(
            component="window_clock",
            status="DEGRADED" if cycle_errors else "ONLINE",
            details=(
                f"window={completed_window}"
                + (
                    " | errors: " + ", ".join(cycle_errors)
                    if cycle_errors
                    else ""
                )
            ),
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


def validate_streamed_trade_price(**kwargs):
    """Read-only TRADE execution gate; independent of MARK monitoring."""
    from stream_price_validator import (
        validate_streamed_trade_price as validate_trade_price
    )

    return validate_trade_price(
        db_path=DB_FILE,
        health_classifier=classify_position_market_health,
        max_deviation_pct=5.0,
        **kwargs,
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
    observed_at = int(time.time())

    record_market_price_observation(
        symbol=symbol,
        observed_at=observed_at,
        price=price,
        price_source="TRADE",
    )
    # Validate TRADE execution prices against the independent
    # MARK health and top-of-book integrity records.
    # Rejected prices remain in raw historical collection.
    validation = validate_streamed_trade_price(
        symbol=symbol,
        market_id=market_id,
        trade_price=price,
        now=observed_at,
    )

    if validation["allowed"]:
        update_live_market_price(
            market_id,
            price
        )

        management = update_live_paper_position(
            symbol=symbol,
            current_price=price,
            price_updated_at=observed_at,
            market_id=market_id,
        )
    else:
        management = None
        db_logger.warning(
            "TRADE execution blocked | symbol=%s | "
            "market_id=%s | price=%s | reason=%s",
            symbol,
            market_id,
            price,
            validation["reason"],
        )

    if management and management.get("closed"):

        db_logger.info(
            "Paper trade closed from live stream | "
            "trade_id=%s | symbol=%s | "
            "reason=%s | pnl=%.4f",
            management["trade_id"],
            management["symbol"],
            management["exit_reason"],
            management["pnl_amount"],
        )

        print(
            "Paper trade CLOSED LIVE: "
            f"{management['symbol']} | "
            f"{management['exit_reason']} | "
            f"P&L ${management['pnl_amount']:+.2f}"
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
        # Whether this price passed the TRADE-price gate.
        # Candle-based position exits use only these.
        "price_validated": bool(validation.get("allowed")),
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

    # Seen trade ids are deliberately kept after a trade leaves the
    # rolling window, so a replayed trade is still ignored. Their memory
    # use is bounded by RecentTradeIds.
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

    # Keep references so tasks are not garbage collected,
    # and supervise them so a crash restarts the task
    # instead of silently stopping it.
    background_tasks = [
        asyncio.create_task(
            supervise_task(
                "window_clock",
                database_window_clock,
            )
        ),
        asyncio.create_task(
            supervise_task(
                "reference_price_monitor",
                lambda: reference_price_monitor(network),
            )
        ),
        asyncio.create_task(
            supervise_task(
                "position_market_monitor",
                lambda: position_market_monitor(network),
            )
        ),
    ]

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
