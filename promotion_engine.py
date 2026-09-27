import asyncio
import sqlite3
import time
from pathlib import Path

from universe_candidates import generate_candidates
from injective_candidate_matcher import (
    fetch_active_injective_perpetuals,
    match_candidate,
)


DB_FILE = Path("sentinel_history.db")


# ==========================================
# PROMOTION CONFIGURATION
# ==========================================

# Require a market to qualify multiple times
# before promotion. This prevents a single
# noisy observation from causing promotion.
PROMOTION_CONFIRMATIONS = 3

# Once promoted, require several consecutive
# non-interesting observations before demotion.
DEMOTION_CONFIRMATIONS = 6

# Only these candidate states are eligible
# to progress toward promotion.
PROMOTION_STATES = {
    "WATCH",
    "CANDIDATE",
}


# ==========================================
# DATABASE
# ==========================================

def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row

    return conn


def initialize_promotion_tables():

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS market_promotions (
                coin_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                market_id TEXT,
                injective_ticker TEXT,

                promotion_state TEXT NOT NULL,

                qualifying_count INTEGER NOT NULL DEFAULT 0,
                normal_count INTEGER NOT NULL DEFAULT 0,

                candidate_state TEXT,
                candidate_score REAL,

                first_seen INTEGER,
                last_seen INTEGER,
                promoted_at INTEGER,
                demoted_at INTEGER,

                match_method TEXT
            )
        """)
        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(market_promotions)"
            ).fetchall()
        }

        if "last_processed_snapshot" not in columns:

            conn.execute("""
                ALTER TABLE market_promotions
                ADD COLUMN last_processed_snapshot INTEGER
            """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_market_promotions_state
            ON market_promotions(promotion_state)
        """)

        conn.commit()


# ==========================================
# STATE LOOKUP
# ==========================================

def load_promotion_state(conn, coin_id):

    return conn.execute("""
        SELECT *
        FROM market_promotions
        WHERE coin_id = ?
    """, (coin_id,)).fetchone()


# ==========================================
# MARKET HELPERS
# ==========================================

def get_market_value(market, key):

    if isinstance(market, dict):
        return market.get(key)

    return getattr(market, key, None)


def extract_market_identity(market):

    market_id = (
        get_market_value(market, "market_id")
        or get_market_value(market, "marketId")
    )

    ticker = (
        get_market_value(market, "ticker")
        or ""
    )

    return market_id, ticker


# ==========================================
# STATE MACHINE
# ==========================================

def update_qualifying_market(
    conn,
    candidate,
    match_result,
    now,
):

    coin_id = candidate["coin_id"]
    symbol = candidate["symbol"]

    existing = load_promotion_state(
        conn,
        coin_id
    )

    markets = match_result["markets"]

    if not markets:
        return None

    market = markets[0]

    market_id, ticker = extract_market_identity(
        market
    )

    snapshot_time = candidate["snapshot_time"]

    if existing:

        current_state = (
            existing["promotion_state"]
        )

        promoted_at = existing["promoted_at"]

        last_processed_snapshot = (
            existing["last_processed_snapshot"]
        )

        if (
            last_processed_snapshot
            == snapshot_time
        ):
            qualifying_count = (
                existing["qualifying_count"]
            )

        else:
            qualifying_count = (
                existing["qualifying_count"] + 1
            )

    else:

        qualifying_count = 1
        current_state = "WATCH"
        promoted_at = None

    if current_state == "PROMOTED":

        new_state = "PROMOTED"
        qualifying_count = max(
            qualifying_count,
            PROMOTION_CONFIRMATIONS,
        )

    elif qualifying_count >= PROMOTION_CONFIRMATIONS:

        new_state = "PROMOTED"

        if promoted_at is None:
            promoted_at = now

    else:

        new_state = "PENDING"

    conn.execute("""
        INSERT INTO market_promotions (
            coin_id,
            symbol,
            market_id,
            injective_ticker,
            promotion_state,
            qualifying_count,
            normal_count,
            candidate_state,
            candidate_score,
            first_seen,
            last_seen,
            promoted_at,
            demoted_at,
            match_method,
            last_processed_snapshot
        )

        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(coin_id) DO UPDATE SET
            symbol = excluded.symbol,
            market_id = excluded.market_id,
            injective_ticker = excluded.injective_ticker,
            promotion_state = excluded.promotion_state,
            qualifying_count = excluded.qualifying_count,
            normal_count = excluded.normal_count,
            candidate_state = excluded.candidate_state,
            candidate_score = excluded.candidate_score,
            last_seen = excluded.last_seen,
            promoted_at = excluded.promoted_at,
            demoted_at = excluded.demoted_at,
            match_method = excluded.match_method,
            last_processed_snapshot =
            excluded.last_processed_snapshot
    """, (
        coin_id,
        symbol,
        market_id,
        ticker,
        new_state,
        qualifying_count,
        0,
        candidate["candidate_state"],
        candidate["candidate_score"],
        (
            existing["first_seen"]
            if existing
            else now
        ),
        now,
        promoted_at,
        None,
        match_result["method"],
        snapshot_time,
    ))

    return {
        "coin_id": coin_id,
        "symbol": symbol,
        "state": new_state,
        "qualifying_count": qualifying_count,
        "normal_count": 0,
        "candidate_state":
            candidate["candidate_state"],
        "candidate_score":
            candidate["candidate_score"],
        "ticker": ticker,
        "market_id": market_id,
        "match_method":
            match_result["method"],
    }


def update_nonqualifying_market(
    conn,
    existing,
    now,
    latest_snapshot,
):

    current_state = existing["promotion_state"]

    
    if (
        latest_snapshot is not None
        and existing["last_processed_snapshot"]
        == latest_snapshot
    ):
        return

    if (
        existing["last_processed_snapshot"]
        == latest_snapshot
    ):
        return

    # Pending markets simply lose their
    # confirmation streak.
    if current_state in ("WATCH", "PENDING"):

        conn.execute("""
            UPDATE market_promotions
            SET
                promotion_state = 'WATCH',
                qualifying_count = 0,
                normal_count = 0,
                last_seen = ?
            WHERE coin_id = ?
        """, (
            now,
            existing["coin_id"],
        ))

        return

    if current_state != "PROMOTED":
        return

    normal_count = (
        existing["normal_count"] + 1
    )

    if normal_count >= DEMOTION_CONFIRMATIONS:

        new_state = "DEMOTED"
        demoted_at = now

    else:

        new_state = "PROMOTED"
        demoted_at = None

    conn.execute("""
        UPDATE market_promotions
        SET
            promotion_state = ?,
            normal_count = ?,
            last_seen = ?,
            demoted_at = ?
        WHERE coin_id = ?
    """, (
        new_state,
        normal_count,
        now,
        demoted_at,
        existing["coin_id"],
    ))


# ==========================================
# PROMOTION CYCLE
# ==========================================

async def process_promotions():

    initialize_promotion_tables()

    candidates = generate_candidates()

    interesting = [
        candidate
        for candidate in candidates
        if candidate["candidate_state"]
        in PROMOTION_STATES
    ]

    markets = (
        await fetch_active_injective_perpetuals()
    )

    now = int(time.time())

    snapshot_times = [
        candidate["snapshot_time"]
        for candidate in candidates
        if candidate.get("snapshot_time")
        is not None
    ]

    latest_snapshot = (
        max(snapshot_times)
        if snapshot_times
        else None
    )

    qualifying_coin_ids = set()
    results = []

    with get_connection() as conn:

        for candidate in interesting:

            try:

                match_result = match_candidate(
                    candidate,
                    markets,
                )

                if not match_result["matched"]:
                    continue

                qualifying_coin_ids.add(
                    candidate["coin_id"]
                )

                result = update_qualifying_market(
                    conn,
                    candidate,
                    match_result,
                    now,
                )

                if result:
                    results.append(result)

            except Exception as error:

                print(
                    "WARNING: promotion processing "
                    f"failed for "
                    f"{candidate.get('symbol', 'UNKNOWN')}: "
                    f"{error}"
                )

        existing_rows = conn.execute("""
            SELECT *
            FROM market_promotions
        """).fetchall()

        for existing in existing_rows:

            if (
                existing["coin_id"]
                in qualifying_coin_ids
            ):
                continue

            try:

                update_nonqualifying_market(
                    conn,
                    existing,
                    now,
                    latest_snapshot,
                )

            except Exception as error:

                print(
                    "WARNING: demotion processing "
                    f"failed for "
                    f"{existing['symbol']}: "
                    f"{error}"
                )

        conn.commit()

        all_states = conn.execute("""
            SELECT *
            FROM market_promotions
            ORDER BY
                CASE promotion_state
                    WHEN 'PROMOTED' THEN 1
                    WHEN 'PENDING' THEN 2
                    WHEN 'WATCH' THEN 3
                    WHEN 'DEMOTED' THEN 4
                    ELSE 5
                END,
                candidate_score DESC
        """).fetchall()

    return all_states


# ==========================================
# DISPLAY
# ==========================================

def display_promotions(rows):

    print()
    print("=" * 120)
    print("SENTINEL PROMOTION ENGINE")
    print("=" * 120)

    promoted = [
        row
        for row in rows
        if row["promotion_state"] == "PROMOTED"
    ]

    pending = [
        row
        for row in rows
        if row["promotion_state"] == "PENDING"
    ]

    print()
    print(f"Tracked markets: {len(rows)}")
    print(f"Pending promotion: {len(pending)}")
    print(f"Promoted: {len(promoted)}")

    print()
    print(
        f"{'SYM':<10}"
        f"{'STATE':<12}"
        f"{'CANDIDATE':<12}"
        f"{'CONFIRM':>9}"
        f"{'NORMAL':>9}"
        f"{'SCORE':>10}  "
        f"{'MATCH':<14}"
        f"INJECTIVE MARKET"
    )

    print("-" * 120)

    for row in rows:

        score = row["candidate_score"]

        score_display = (
            f"{score:.2f}"
            if score is not None
            else "N/A"
        )

        print(
            f"{row['symbol']:<10}"
            f"{row['promotion_state']:<12}"
            f"{str(row['candidate_state'] or '-'): <12}"
            f"{row['qualifying_count']:>9}"
            f"{row['normal_count']:>9}"
            f"{score_display:>10}  "
            f"{str(row['match_method'] or '-'): <14}"
            f"{row['injective_ticker'] or '-'}"
        )

    print()
    print("=" * 120)

    print(
        "Diagnostic only - promotion state does "
        "NOT alter scanner subscriptions or trading."
    )

    print("=" * 120)


# ==========================================
# MAIN
# ==========================================

async def main():

    rows = await process_promotions()

    display_promotions(rows)


if __name__ == "__main__":
    asyncio.run(main())