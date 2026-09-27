import sqlite3
import time
from pathlib import Path

import asyncio

from promotion_engine import process_promotions

import requests
import statistics
from datetime import datetime, timezone


COINGECKO_URL = (
    "https://api.coingecko.com/api/v3/coins/markets"
)

# Broad enough for our first radar test.
UNIVERSE_SIZE = 500

# Show only the most interesting candidates.
TOP_RESULTS = 25

REQUEST_TIMEOUT = 20

DB_FILE = Path("sentinel_history.db")

RADAR_INTERVAL_SECONDS = 300  # 5 minutes


def initialize_universe_tables():
    """
    Create lightweight external-market history.

    This table is intentionally separate from
    Sentinel's existing market_windows table.
    """

    with sqlite3.connect(DB_FILE, timeout=10) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS universe_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                coin_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                name TEXT,

                snapshot_time INTEGER NOT NULL,

                price REAL,
                market_cap REAL,
                volume_24h REAL,

                move_1h REAL,
                move_24h REAL,
                move_7d REAL,

                market_cap_rank INTEGER,

                UNIQUE(
                    coin_id,
                    snapshot_time
                )
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_universe_snapshots_coin_time
            ON universe_snapshots(
                coin_id,
                snapshot_time
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_universe_snapshots_symbol_time
            ON universe_snapshots(
                symbol,
                snapshot_time
            )
        """)

        conn.commit()

def fetch_market_page(page, per_page=250):

    params = {
        "vs_currency": "usd",
        "order": "market_cap_desc",
        "per_page": per_page,
        "page": page,
        "sparkline": "false",
        "price_change_percentage": "1h,24h,7d",
    }

    response = requests.get(
        COINGECKO_URL,
        params=params,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


def fetch_universe():

    markets = []

    pages_needed = (
        UNIVERSE_SIZE + 249
    ) // 250

    for page in range(1, pages_needed + 1):

        rows = fetch_market_page(page)

        markets.extend(rows)

    return markets[:UNIVERSE_SIZE]


def safe_abs(value):

    if value is None:
        return 0.0

    return abs(float(value))


def calculate_radar_score(asset):
    """
    Temporary discovery score.

    IMPORTANT:
    This is NOT Sentinel's anomaly score.

    Its only purpose is to rank markets for
    further investigation.
    """

    move_1h = safe_abs(
        asset.get(
            "price_change_percentage_1h_in_currency"
        )
    )

    move_24h = safe_abs(
        asset.get(
            "price_change_percentage_24h_in_currency"
        )
    )

    move_7d = safe_abs(
        asset.get(
            "price_change_percentage_7d_in_currency"
        )
    )

    volume = asset.get("total_volume") or 0
    market_cap = asset.get("market_cap") or 0

    volume_to_market_cap = (
        volume / market_cap
        if market_cap > 0
        else 0
    )

    #
    # Discovery ranking only.
    #
    # Short-term movement gets the greatest
    # weighting because we're hunting for
    # markets becoming interesting NOW.
    #

    score = (
        move_1h * 5.0
        + move_24h * 1.5
        + move_7d * 0.20
        + min(volume_to_market_cap * 100, 25)
    )

    return score


def analyze_asset(asset):

    price = asset.get("current_price")

    if price is None:
        return None

    market_cap = asset.get("market_cap") or 0
    volume = asset.get("total_volume") or 0

    volume_ratio = (
        volume / market_cap
        if market_cap > 0
        else None
    )

    return {
        "coin_id": asset.get("id"),
        "rank": asset.get("market_cap_rank"),

        "symbol": (
            asset.get("symbol") or "?"
        ).upper(),

        "name": asset.get("name") or "Unknown",

        "price": price,

        "move_1h": asset.get(
            "price_change_percentage_1h_in_currency"
        ),

        "move_24h": asset.get(
            "price_change_percentage_24h_in_currency"
        ),

        "move_7d": asset.get(
            "price_change_percentage_7d_in_currency"
        ),

        "volume": volume,

        "market_cap": market_cap,

        "volume_market_cap_ratio": volume_ratio,

        "radar_score": calculate_radar_score(asset),
    }

def save_universe_snapshots(results, snapshot_time=None):
    """
    Save one lightweight observation per asset.

    All assets from the same radar scan receive
    the same timestamp.
    """

    if snapshot_time is None:
        snapshot_time = int(time.time())

    rows = []

    for result in results:

        coin_id = result.get("coin_id")

        if not coin_id:
            continue

        rows.append((
            coin_id,
            result["symbol"],
            result["name"],
            snapshot_time,
            result["price"],
            result["market_cap"],
            result["volume"],
            result["move_1h"],
            result["move_24h"],
            result["move_7d"],
            result["rank"],
        ))

    with sqlite3.connect(DB_FILE, timeout=10) as conn:

        conn.executemany("""
            INSERT OR IGNORE INTO universe_snapshots (
                coin_id,
                symbol,
                name,
                snapshot_time,
                price,
                market_cap,
                volume_24h,
                move_1h,
                move_24h,
                move_7d,
                market_cap_rank
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)

        conn.commit()

    return len(rows)

def pct(value):

    if value is None:
        return "N/A"

    return f"{value:+.2f}%"


def money(value):

    if value is None:
        return "N/A"

    if value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.2f}B"

    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"

    if value >= 1_000:
        return f"${value / 1_000:.2f}K"

    return f"${value:.2f}"


def run_scan():
    initialize_universe_tables()

    print()
    print("=" * 100)
    print("SENTINEL CRYPTO UNIVERSE RADAR")
    print("=" * 100)

    print()
    print("Fetching broad crypto universe...")

    try:

        raw_assets = fetch_universe()

    except requests.RequestException as error:

        print()
        print(
            "Radar data request failed:"
        )

        print(error)

        return

    results = []

    for asset in raw_assets:

        try:

            result = analyze_asset(asset)

            if result:
                results.append(result)

        except Exception as error:

            symbol = (
                asset.get("symbol")
                or "UNKNOWN"
            ).upper()

            print(
                f"WARNING: Could not analyze "
                f"{symbol}: {error}"
            )

    
    snapshot_time = int(time.time())

    saved_count = save_universe_snapshots(
        results,
        snapshot_time
    )
    results.sort(
        key=lambda item: item["radar_score"],
        reverse=True,
    )

    now = datetime.now(timezone.utc)

    print()
    print(
        "Scan time:",
        now.strftime("%Y-%m-%d %H:%M:%S UTC")
    )

    print(
        "Markets scanned:",
        len(results)
    )

    print(
        "Snapshots saved:",
        saved_count
    )

    print()
    print(
        f"{'SYM':<9}"
        f"{'RANK':>6}"
        f"{'1H':>10}"
        f"{'24H':>10}"
        f"{'7D':>10}"
        f"{'VOLUME':>14}"
        f"{'MCAP':>14}"
        f"{'SCORE':>10}"
    )

    print("-" * 100)

    for result in results[:TOP_RESULTS]:

        rank = (
            result["rank"]
            if result["rank"] is not None
            else "-"
        )

        print(
            f"{result['symbol']:<9}"
            f"{str(rank):>6}"
            f"{pct(result['move_1h']):>10}"
            f"{pct(result['move_24h']):>10}"
            f"{pct(result['move_7d']):>10}"
            f"{money(result['volume']):>14}"
            f"{money(result['market_cap']):>14}"
            f"{result['radar_score']:>10.1f}"
        )

    print()
    print("=" * 100)

    print(
        "NOTE: Radar score is discovery-only."
    )

    print(
        "It does NOT represent a Sentinel "
        "BUY/SELL signal."
    )

    print("=" * 100)
def run_continuous():

    print()
    print("=" * 100)
    print("SENTINEL UNIVERSE RADAR - CONTINUOUS MODE")
    print("=" * 100)

    print(
        f"Collection interval: "
        f"{RADAR_INTERVAL_SECONDS} seconds"
    )

    print("Press Ctrl+C to stop.")

    while True:

        cycle_started = time.time()

        try:
            run_scan()

        except sqlite3.Error as error:

            print()
            print(
                "WARNING: Universe database error:"
            )
            print(error)

        except Exception as error:

            print()
            print(
                "WARNING: Universe radar cycle failed:"
            )
            print(error)

        else:

            try:

                print()
                print(
                    "Running automatic promotion "
                    "evaluation..."
                )

                promotion_rows = asyncio.run(
                    process_promotions()
                )

                promoted_count = sum(
                    1
                    for row in promotion_rows
                    if row["promotion_state"]
                    == "PROMOTED"
                )

                pending_count = sum(
                    1
                    for row in promotion_rows
                    if row["promotion_state"]
                    == "PENDING"
                )

                print(
                    "Promotion evaluation completed: "
                    f"{promoted_count} promoted | "
                    f"{pending_count} pending"
                )

            except Exception as error:

                print()
                print(
                    "WARNING: Automatic promotion "
                    "evaluation failed."
                )
                print(error)

        elapsed = time.time() - cycle_started

        sleep_seconds = max(
            1,
            RADAR_INTERVAL_SECONDS - elapsed
        )

        print()
        print(
            f"Next universe scan in "
            f"{sleep_seconds:.0f} seconds..."
        )

        try:
            time.sleep(sleep_seconds)

        except KeyboardInterrupt:

            print()
            print(
                "Universe Radar stopped cleanly."
            )
            break


def main():

    import sys

    if "--continuous" in sys.argv:
        run_continuous()

    else:
        run_scan()

if __name__ == "__main__":
    main()