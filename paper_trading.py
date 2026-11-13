import sqlite3
import time

from pathlib import Path


DB_FILE = Path("sentinel_history.db")

PAPER_ENTRY_MAX_PRICE_AGE_SECONDS = 30

# Maximum position notional as % of current equity.
# Before 2026-11-10, sizing by stop distance alone made each
# position 50% of equity (0.5% risk / 1% stop); trade 817
# (PONS) gapped 36% through its stop and lost ~17% of equity.
PAPER_MAX_POSITION_NOTIONAL_PCT = 20.0

# ==========================================
# ENTRY ORDER-BOOK GATE
# ==========================================
#
# Evidence (production DB, 2026-11-09 review):
#   - Positions opened on markets without a usable order
#     book (e.g. PONS, XAUT) could never be exited because
#     the position execution gate correctly blocks exits
#     when top-of-book is unavailable. They occupied
#     portfolio slots and risk indefinitely.
#   - Median pre-entry spread was ~0.4%. On a 1% stop that
#     is ~0.4R of round-trip execution cost before fees,
#     which paper entries at MARK do not account for.
#
# A new entry therefore requires a fresh VALID top-of-book
# integrity reading for the exact market ID, with a spread
# no wider than a fraction of the configured stop distance.
# The gate fails closed when evidence is missing.

PAPER_ENTRY_REQUIRE_BOOK_INTEGRITY = True
PAPER_ENTRY_MAX_INTEGRITY_AGE_SECONDS = 90
PAPER_ENTRY_MAX_SPREAD_STOP_FRACTION = 0.5


def check_entry_book_integrity(
    conn,
    market_id,
    stop_loss_pct,
    now=None,
):
    """
    Return (allowed, details) for a prospective entry on
    market_id, based on the latest recorded top-of-book
    integrity observation.
    """

    if not PAPER_ENTRY_REQUIRE_BOOK_INTEGRITY:
        return True, {}

    if now is None:
        now = int(time.time())

    try:
        row = conn.execute("""
            SELECT
                integrity_status,
                spread_pct,
                observed_at
            FROM position_price_integrity
            WHERE market_id = ?
        """, (
            market_id,
        )).fetchone()

    except sqlite3.OperationalError:
        row = None

    if row is None:
        return False, {
            "reason": "entry book integrity unavailable",
        }

    status = row["integrity_status"]
    spread_pct = row["spread_pct"]
    observed_at = row["observed_at"]

    if status != "VALID":
        return False, {
            "reason": "entry book integrity not valid",
            "integrity_status": status,
        }

    if observed_at is None:
        return False, {
            "reason": "entry book integrity unavailable",
        }

    integrity_age = max(0, int(now) - int(observed_at))

    if integrity_age > PAPER_ENTRY_MAX_INTEGRITY_AGE_SECONDS:
        return False, {
            "reason": "entry book integrity stale",
            "integrity_age_seconds": integrity_age,
        }

    max_spread_pct = (
        float(stop_loss_pct)
        * PAPER_ENTRY_MAX_SPREAD_STOP_FRACTION
    )

    if spread_pct is None or float(spread_pct) > max_spread_pct:
        return False, {
            "reason": "entry spread too wide",
            "spread_pct": spread_pct,
            "max_spread_pct": max_spread_pct,
        }

    return True, {
        "integrity_status": status,
        "spread_pct": float(spread_pct),
        "integrity_age_seconds": integrity_age,
    }


# initialize_paper_trading_tables() is called often
# (every settings read); run the market_id migration and
# backfill once per process.
_market_id_migration_done = False


def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row

    return conn


def initialize_paper_trading_tables():

    global _market_id_migration_done

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS paper_settings (

                id INTEGER PRIMARY KEY
                    CHECK (id = 1),

                account_balance REAL NOT NULL
                    DEFAULT 100.00,

                risk_per_trade_pct REAL NOT NULL
                    DEFAULT 1.0,

                max_portfolio_risk_pct REAL NOT NULL
                    DEFAULT 5.0,

                max_open_positions INTEGER NOT NULL
                    DEFAULT 5,

                stop_loss_pct REAL NOT NULL
                    DEFAULT 1.0,

                risk_reward_ratio REAL NOT NULL
                    DEFAULT 2.0,

                updated_at INTEGER NOT NULL
            )
        """)

        conn.execute("""
            INSERT OR IGNORE INTO paper_settings (
                id,
                account_balance,
                risk_per_trade_pct,
                max_portfolio_risk_pct,
                max_open_positions,
                stop_loss_pct,
                risk_reward_ratio,
                updated_at
            )
            VALUES (
                1,
                100.00,
                1.0,
                5.0,
                5,
                1.0,
                2.0,
                ?
            )
        """, (
            int(time.time()),
        ))

        conn.execute("""
            CREATE TABLE IF NOT EXISTS paper_trades (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                alert_id INTEGER NOT NULL UNIQUE,

                symbol TEXT NOT NULL,
                market_id TEXT,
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

        # Additive migration for databases created before market_id.
        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(paper_trades)"
            ).fetchall()
        }

        if "market_id" not in columns:
            conn.execute(
                "ALTER TABLE paper_trades ADD COLUMN market_id TEXT"
            )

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

        if not _market_id_migration_done:
            migrate_paper_trade_market_ids(conn)

        conn.commit()

    _market_id_migration_done = True


def table_exists(conn, table_name):

    return conn.execute("""
        SELECT 1
        FROM sqlite_master
        WHERE type = 'table'
          AND name = ?
    """, (
        table_name,
    )).fetchone() is not None


def migrate_paper_trade_market_ids(conn):
    """
    Positions are identified by their exact Injective
    market_id, not by symbol.

    Previously every position-monitoring query resolved a
    position's market by joining on symbol to
    market_promotions, which only holds Universe Radar
    matches. Positions on markets never promoted (e.g.
    core BTC/ETH/INJ/SOL) got no MARK monitoring or
    pinning, and duplicate symbols could resolve to the
    wrong market.

    Additive and idempotent:
        - adds the market_id column if missing
        - fills market_id only for OPEN trades where it
          is NULL (closed history is left untouched)
    """

    columns = {
        row[1]
        for row in conn.execute(
            "PRAGMA table_info(paper_trades)"
        ).fetchall()
    }

    if "market_id" not in columns:

        conn.execute("""
            ALTER TABLE paper_trades
            ADD COLUMN market_id TEXT
        """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS
            idx_paper_trades_market_status
        ON paper_trades(market_id, status)
    """)

    # Backfill from the market currently subscribed for
    # the symbol first, then from the most recent
    # promotion match.
    if table_exists(conn, "live_watchlist"):

        conn.execute("""
            UPDATE paper_trades
            SET market_id = (
                SELECT lw.market_id
                FROM live_watchlist lw
                WHERE lw.symbol = paper_trades.symbol
                  AND lw.market_id IS NOT NULL
                  AND lw.market_id != ''
                ORDER BY lw.updated_at DESC
                LIMIT 1
            )
            WHERE status = 'OPEN'
              AND (market_id IS NULL OR market_id = '')
        """)

    if table_exists(conn, "market_promotions"):

        conn.execute("""
            UPDATE paper_trades
            SET market_id = (
                SELECT mp.market_id
                FROM market_promotions mp
                WHERE mp.symbol = paper_trades.symbol
                  AND mp.market_id IS NOT NULL
                  AND mp.market_id != ''
                ORDER BY mp.last_seen DESC
                LIMIT 1
            )
            WHERE status = 'OPEN'
              AND (market_id IS NULL OR market_id = '')
        """)


def get_paper_settings():

    initialize_paper_trading_tables()

    with get_connection() as conn:

        row = conn.execute("""
            SELECT
                account_balance,
                risk_per_trade_pct,
                max_portfolio_risk_pct,
                max_open_positions,
                stop_loss_pct,
                risk_reward_ratio,
                updated_at
            FROM paper_settings
            WHERE id = 1
        """).fetchone()

    if row is None:
        raise RuntimeError(
            "paper settings are unavailable"
        )

    return dict(row)

def update_paper_settings(
    account_balance,
    risk_per_trade_pct,
    max_portfolio_risk_pct,
    max_open_positions,
    stop_loss_pct,
    risk_reward_ratio,
):

    values = {
        "account_balance": float(account_balance),
        "risk_per_trade_pct": float(risk_per_trade_pct),
        "max_portfolio_risk_pct":
            float(max_portfolio_risk_pct),
        "max_open_positions":
            int(max_open_positions),
        "stop_loss_pct": float(stop_loss_pct),
        "risk_reward_ratio":
            float(risk_reward_ratio),
    }

    # ------------------------------------------
    # SETTINGS VALIDATION
    # ------------------------------------------

    if values["account_balance"] <= 0:
        raise ValueError(
            "account balance must be greater than zero"
        )

    if not 0 < values["risk_per_trade_pct"] <= 100:
        raise ValueError(
            "risk per trade must be between 0 and 100"
        )

    if not 0 < values["max_portfolio_risk_pct"] <= 100:
        raise ValueError(
            "maximum portfolio risk must be between 0 and 100"
        )

    if values["max_open_positions"] < 1:
        raise ValueError(
            "maximum open positions must be at least 1"
        )

    if not 0 < values["stop_loss_pct"] < 100:
        raise ValueError(
            "stop loss must be between 0 and 100"
        )

    if values["risk_reward_ratio"] <= 0:
        raise ValueError(
            "risk/reward ratio must be greater than zero"
        )

    if (
        values["risk_per_trade_pct"]
        > values["max_portfolio_risk_pct"]
    ):
        raise ValueError(
            "risk per trade cannot exceed "
            "maximum portfolio risk"
        )

    initialize_paper_trading_tables()

    with get_connection() as conn:

        conn.execute("""
            UPDATE paper_settings
            SET
                account_balance = ?,
                risk_per_trade_pct = ?,
                max_portfolio_risk_pct = ?,
                max_open_positions = ?,
                stop_loss_pct = ?,
                risk_reward_ratio = ?,
                updated_at = ?
            WHERE id = 1
        """, (
            values["account_balance"],
            values["risk_per_trade_pct"],
            values["max_portfolio_risk_pct"],
            values["max_open_positions"],
            values["stop_loss_pct"],
            values["risk_reward_ratio"],
            int(time.time()),
        ))

        conn.commit()

    return get_paper_settings()

def get_paper_portfolio_status():

    settings = get_paper_settings()

    with get_connection() as conn:

        closed = conn.execute("""
            SELECT
                COUNT(*) AS closed_trades,
                COALESCE(SUM(pnl_amount), 0) AS realized_pnl,
                COALESCE(
                    SUM(
                        CASE
                            WHEN pnl_amount > 0 THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS wins,
                COALESCE(
                    SUM(
                        CASE
                            WHEN pnl_amount < 0 THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS losses
            FROM paper_trades
            WHERE status = 'CLOSED'
        """).fetchone()

        open_positions = conn.execute("""
            SELECT
                COUNT(*) AS position_count,
                COALESCE(SUM(risk_amount), 0) AS open_risk
            FROM paper_trades
            WHERE status = 'OPEN'
        """).fetchone()

    starting_balance = float(
        settings["account_balance"]
    )

    realized_pnl = float(
        closed["realized_pnl"]
    )

    current_equity = (
        starting_balance
        + realized_pnl
    )

    risk_per_trade_pct = float(
        settings["risk_per_trade_pct"]
    )

    max_portfolio_risk_pct = float(
        settings["max_portfolio_risk_pct"]
    )

    risk_per_trade_amount = (
        current_equity
        * risk_per_trade_pct
        / 100
    )

    max_portfolio_risk_amount = (
        current_equity
        * max_portfolio_risk_pct
        / 100
    )

    current_open_risk = float(
        open_positions["open_risk"]
    )

    remaining_risk_capacity = max(
        0.0,
        max_portfolio_risk_amount
        - current_open_risk
    )

    return {
        "starting_balance":
            starting_balance,

        "realized_pnl":
            realized_pnl,

        "current_equity":
            current_equity,

        "closed_trades":
            int(closed["closed_trades"]),

        "wins":
            int(closed["wins"]),

        "losses":
            int(closed["losses"]),

        "open_positions":
            int(open_positions["position_count"]),

        "current_open_risk":
            current_open_risk,

        "risk_per_trade_pct":
            risk_per_trade_pct,

        "risk_per_trade_amount":
            risk_per_trade_amount,

        "max_portfolio_risk_pct":
            max_portfolio_risk_pct,

        "max_portfolio_risk_amount":
            max_portfolio_risk_amount,

        "remaining_risk_capacity":
            remaining_risk_capacity,

        "max_open_positions":
            int(settings["max_open_positions"]),
    }


def build_live_execution_proposal(
    direction,
    execution_price,
    settings,
    portfolio,
):

    if direction not in ("LONG", "SHORT"):
        return None

    try:
        execution_price = float(execution_price)
    except (TypeError, ValueError):
        return None

    if execution_price <= 0:
        return None

    account_balance = float(
        portfolio["current_equity"]
    )

    risk_per_trade_pct = float(
        settings["risk_per_trade_pct"]
    )

    stop_loss_pct = float(
        settings["stop_loss_pct"]
    )

    risk_reward_ratio = float(
        settings["risk_reward_ratio"]
    )

    if account_balance <= 0:
        return None

    risk_amount = (
        account_balance
        * risk_per_trade_pct
        / 100
    )

    stop_distance = (
        execution_price
        * stop_loss_pct
        / 100
    )

    if stop_distance <= 0:
        return None

    quantity = (
        risk_amount
        / stop_distance
    )

    # Cap notional so a gap through the stop cannot cost
    # more than a bounded share of equity. Risk is then
    # whatever the capped size implies at the stop.
    max_notional = (
        account_balance
        * PAPER_MAX_POSITION_NOTIONAL_PCT
        / 100
    )

    if quantity * execution_price > max_notional:
        quantity = max_notional / execution_price
        risk_amount = quantity * stop_distance
        risk_per_trade_pct = (
            risk_amount / account_balance * 100
        )

    target_distance = (
        stop_distance
        * risk_reward_ratio
    )

    if direction == "LONG":

        stop_price = (
            execution_price
            - stop_distance
        )

        target_price = (
            execution_price
            + target_distance
        )

    else:

        stop_price = (
            execution_price
            + stop_distance
        )

        target_price = (
            execution_price
            - target_distance
        )

    position_notional = (
        quantity
        * execution_price
    )

    return {
        "entry_price": execution_price,
        "stop_price": stop_price,
        "target_price": target_price,
        "quantity": quantity,
        "position_notional": position_notional,
        "risk_amount": risk_amount,
        "risk_pct": risk_per_trade_pct,
        "risk_reward_ratio": risk_reward_ratio,
    }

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

        # ==========================================
        # PORTFOLIO RISK GUARD
        # ==========================================


        settings = get_paper_settings()

        portfolio = get_paper_portfolio_status()

        # ==========================================
        # FRESH EXECUTION PRICE
        # ==========================================

        live_price = conn.execute("""
            SELECT
                market_id,
                mark_price,
                updated_at
            FROM live_watchlist
            WHERE symbol = ?
            ORDER BY updated_at DESC
            LIMIT 1
        """, (
            symbol,
        )).fetchone()

        if live_price is None:

            return {
                "opened": False,
                "reason": "live execution price unavailable",
            }

        entry_market_id = live_price["market_id"]

        if not entry_market_id:
            return {
                "opened": False,
                "reason": "live market ID unavailable",
            }

        execution_price = live_price["mark_price"]
        price_updated_at = live_price["updated_at"]
        if (
            execution_price is None
            or price_updated_at is None
        ):

            return {
                "opened": False,
                "reason": "live execution price unavailable",
            }

        now = int(time.time())

        price_age_seconds = max(
            0,
            now - int(price_updated_at)
        )

        if (
            price_age_seconds
            > PAPER_ENTRY_MAX_PRICE_AGE_SECONDS
        ):

            return {
                "opened": False,
                "reason": "live execution price stale",
                "price_age_seconds": price_age_seconds,
                "max_price_age_seconds":
                    PAPER_ENTRY_MAX_PRICE_AGE_SECONDS,
            }

        book_allowed, book_details = check_entry_book_integrity(
            conn,
            market_id=entry_market_id,
            stop_loss_pct=settings["stop_loss_pct"],
            now=now,
        )

        if not book_allowed:

            return {
                "opened": False,
                **book_details,
            }

        proposal = build_live_execution_proposal(
            direction=direction,
            execution_price=execution_price,
            settings=settings,
            portfolio=portfolio,
        )

        if proposal is None:

            return {
                "opened": False,
                "reason":
                    "live execution proposal calculation failed",
            }

        current_open_positions = int(
            portfolio["open_positions"]
        )

        max_open_positions = int(
            settings["max_open_positions"]
        )

        current_open_risk = float(
            portfolio["current_open_risk"]
        )

        max_portfolio_risk = float(
            portfolio["max_portfolio_risk_amount"]
        )

        proposed_risk = float(
            proposal["risk_amount"]
        )

        projected_open_risk = (
            current_open_risk
            + proposed_risk
        )

        # ------------------------------------------
        # MAXIMUM OPEN POSITIONS
        # ------------------------------------------

        if (
            current_open_positions
            >= max_open_positions
        ):

            return {
                "opened": False,
                "reason":
                    "maximum open positions reached",

                "open_positions":
                    current_open_positions,

                "max_open_positions":
                    max_open_positions,

                "current_open_risk":
                    current_open_risk,

                "max_portfolio_risk":
                    max_portfolio_risk,
            }

        # ------------------------------------------
        # MAXIMUM PORTFOLIO RISK
        # ------------------------------------------

        if (
            projected_open_risk
            > max_portfolio_risk
        ):

            return {
                "opened": False,
                "reason":
                    "maximum portfolio risk exceeded",

                "current_open_risk":
                    current_open_risk,

                "proposed_risk":
                    proposed_risk,

                "projected_open_risk":
                    projected_open_risk,

                "max_portfolio_risk":
                    max_portfolio_risk,
            }


        try:

            cursor = conn.execute("""
                INSERT INTO paper_trades (
                    alert_id,
                    symbol,
                    market_id,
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
                    ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, 'OPEN'
                )
            """, (
                alert_id,
                symbol,
                entry_market_id,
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

def get_open_paper_positions():

    now = int(time.time())

    with get_connection() as conn:

        rows = conn.execute("""
            SELECT
                pt.id,
                pt.alert_id,
                pt.symbol,
                pt.direction,
                pt.opened_at,
                pt.entry_price,
                pt.stop_price,
                pt.target_price,
                pt.quantity,
                pt.position_notional,
                pt.risk_amount,
                pt.risk_pct,
                pt.risk_reward_ratio,

                lw.mark_price AS current_price,
                lw.updated_at AS price_updated_at

            FROM paper_trades pt

            LEFT JOIN live_watchlist lw
                ON (
                    lw.market_id = pt.market_id
                    OR (
                        pt.market_id IS NULL
                        AND lw.symbol = pt.symbol
                    )
                )

            WHERE pt.status = 'OPEN'

            ORDER BY pt.opened_at DESC
        """).fetchall()

    positions = []

    for row in rows:

        position = dict(row)

        position["age_seconds"] = max(
            0,
            now - int(position["opened_at"])
        )

        # ------------------------------------------
        # LIVE PRICE FRESHNESS
        # ------------------------------------------

        price_updated_at = position.get(
            "price_updated_at"
        )

        if price_updated_at is not None:

            position["price_age_seconds"] = max(
                0,
                now - int(price_updated_at)
            )

        else:

            position["price_age_seconds"] = None

        # ------------------------------------------
        # UNREALIZED P&L
        # ------------------------------------------

        current_price = position.get(
            "current_price"
        )

        if current_price is not None:

            pnl_amount, pnl_pct = calculate_pnl(
                position["direction"],
                float(position["entry_price"]),
                float(current_price),
                float(position["quantity"]),
            )

            position["unrealized_pnl"] = pnl_amount
            position["unrealized_pnl_pct"] = pnl_pct

        else:

            position["unrealized_pnl"] = None
            position["unrealized_pnl_pct"] = None

        positions.append(position)

    return positions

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

def update_paper_positions_from_price(
    symbol,
    current_price,
    price_source="TRADE",
    price_updated_at=None,
    market_id=None
):
    """
    Evaluate all currently open paper positions for one symbol
    against a fresh market price.

    price_source identifies the provenance of the price used
    for position management.

    Supported sources:
        TRADE - accepted streamed execution price
        MARK  - Injective derivative mark price

    Position management is intentionally independent from
    strategy, Radar, and watchlist membership.
    """

    if not market_id:
        return {
            "checked": 0,
            "closed": 0,
            "closed_trades": [],
        }

    if not symbol:
        return {
            "checked": 0,
            "closed": 0,
            "closed_trades": [],
        }

    try:
        current_price = float(current_price)
    except (TypeError, ValueError):
        return {
            "checked": 0,
            "closed": 0,
            "closed_trades": [],
        }

    if current_price <= 0:
        return {
            "checked": 0,
            "closed": 0,
            "closed_trades": [],
        }

    price_source = str(
        price_source or "TRADE"
    ).upper()

    if price_source not in (
        "TRADE",
        "MARK",
    ):
        return {
            "checked": 0,
            "closed": 0,
            "closed_trades": [],
        }

    now = int(time.time())

    if price_updated_at is None:
        price_updated_at = now

    closed_trades = []
    checked = 0

    with get_connection() as conn:

        trades = conn.execute("""
            SELECT *
            FROM paper_trades
            WHERE symbol = ?
              AND market_id = ?
              AND status = 'OPEN'
            ORDER BY opened_at ASC
        """, (
            symbol,
            market_id,
        )).fetchall()

        for trade in trades:

            checked += 1

            # A market-price observation from before this
            # position opened cannot manage the position.
            if int(price_updated_at) < int(trade["opened_at"]):
                continue

            exit_price = None
            exit_reason = None

            # Stops fill at the worse of the stop level and
            # the observed trigger price: a price that has
            # already gapped through the stop cannot be
            # exited at the stop. Targets stay at the
            # target level (no favourable slippage assumed).

            if trade["direction"] == "LONG":

                if current_price <= trade["stop_price"]:
                    exit_price = min(
                        trade["stop_price"],
                        current_price,
                    )
                    exit_reason = (
                        f"{price_source}_STOP_LOSS"
                    )

                elif current_price >= trade["target_price"]:
                    exit_price = trade["target_price"]
                    exit_reason = (
                        f"{price_source}_TAKE_PROFIT"
                    )

            elif trade["direction"] == "SHORT":

                if current_price >= trade["stop_price"]:
                    exit_price = max(
                        trade["stop_price"],
                        current_price,
                    )
                    exit_reason = (
                        f"{price_source}_STOP_LOSS"
                    )

                elif current_price <= trade["target_price"]:
                    exit_price = trade["target_price"]
                    exit_reason = (
                        f"{price_source}_TAKE_PROFIT"
                    )

            else:
                continue

            if exit_reason is None:
                continue

            pnl_amount, pnl_pct = calculate_pnl(
                trade["direction"],
                trade["entry_price"],
                exit_price,
                trade["quantity"]
            )

            cursor = conn.execute("""
                UPDATE paper_trades

                SET
                    status = 'CLOSED',
                    closed_at = ?,
                    exit_price = ?,
                    exit_reason = ?,
                    pnl_amount = ?,
                    pnl_pct = ?

                WHERE id = ?
                  AND market_id = ?
                  AND status = 'OPEN'
            """, (
                int(price_updated_at),
                exit_price,
                exit_reason,
                pnl_amount,
                pnl_pct,
                trade["id"],
                market_id
            ))

            if cursor.rowcount != 1:
                continue

            closed_trades.append({
                "trade_id": trade["id"],
                "symbol": symbol,
                "direction": trade["direction"],
                "exit_price": exit_price,
                "exit_reason": exit_reason,
                "pnl_amount": pnl_amount,
                "pnl_pct": pnl_pct,
                "price_source": price_source,
                "trigger_price": current_price,
                "price_updated_at": price_updated_at,
            })

        conn.commit()

    return {
        "checked": checked,
        "closed": len(closed_trades),
        "closed_trades": closed_trades,
    }


def update_live_paper_position(
    symbol,
    current_price,
    price_updated_at=None,
    market_id=None
):
    """
    Backward-compatible wrapper for streamed trade prices.
    """

    result = update_paper_positions_from_price(
        symbol=symbol,
        current_price=current_price,
        price_source="TRADE",
        price_updated_at=price_updated_at,
        market_id=market_id,
    )

    if result["checked"] == 0:
        return None

    if result["closed"] == 0:
        return {
            "closed": False,
            "symbol": symbol,
        }

    # Existing scanner code expects one result.
    # New code can use update_paper_positions_from_price()
    # directly when multiple positions must be returned.
    return result["closed_trades"][0]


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
            #
            # Use ONLY the price range built from trades
            # that passed the TRADE-price integrity gate.
            # Raw high/low can contain anomalous prints
            # (e.g. the KAS ~$0.048 observations) and must
            # not close positions. Windows with no validated
            # trades are skipped; the MARK monitor still
            # manages the position in that case.
            windows = conn.execute("""
                SELECT
                    window_start,
                    window_end,
                    validated_high_price AS high_price,
                    validated_low_price AS low_price,
                    close_price
                FROM market_windows
                WHERE symbol = ?
                  AND window_start >= ?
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

                cursor = conn.execute("""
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

                if cursor.rowcount != 1:
                    break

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
