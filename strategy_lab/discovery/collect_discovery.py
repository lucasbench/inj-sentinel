import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "discovery_research.db"
LOCK_PATH = BASE_DIR / "collector.lock"

URL = "https://api.coingecko.com/api/v3/coins/markets"
PAGES = (3, 4)
PAGE_SIZE = 250
TIMEOUT = 25


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def initialize_database(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS discovery_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            coin_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            name TEXT,
            observed_at INTEGER NOT NULL,
            price REAL,
            market_cap REAL,
            volume_24h REAL,
            move_1h REAL,
            move_24h REAL,
            move_7d REAL,
            market_cap_rank INTEGER,
            UNIQUE(coin_id, observed_at)
        )
    """)

    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_discovery_coin_time
        ON discovery_snapshots(coin_id, observed_at)
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS discovery_collection_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL,
            status TEXT NOT NULL,
            assets_fetched INTEGER NOT NULL,
            records_inserted INTEGER NOT NULL,
            error TEXT
        )
    """)


def record_run(started, status, fetched, inserted, error=None):
    with sqlite3.connect(DB_PATH, timeout=15) as conn:
        initialize_database(conn)
        conn.execute("""
            INSERT INTO discovery_collection_runs (
                started_at, finished_at, status,
                assets_fetched, records_inserted, error
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            started, utc_now(), status,
            fetched, inserted, error
        ))


def fetch_assets():
    assets = []

    for page in PAGES:
        response = requests.get(
            URL,
            params={
                "vs_currency": "usd",
                "order": "market_cap_desc",
                "per_page": PAGE_SIZE,
                "page": page,
                "sparkline": "false",
                "price_change_percentage": "1h,24h,7d",
            },
            timeout=TIMEOUT,
        )

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            print(
                f"CoinGecko rate limit on page {page}; "
                f"Retry-After={retry_after or 'not provided'}"
            )
            response.raise_for_status()

        response.raise_for_status()
        rows = response.json()

        if not isinstance(rows, list):
            raise ValueError(
                f"Page {page}: unexpected API response"
            )

        if len(rows) != PAGE_SIZE:
            raise ValueError(
                f"Page {page}: expected {PAGE_SIZE} assets, "
                f"received {len(rows)}"
            )

        assets.extend(rows)
        print(f"Page {page}: {len(rows)} assets")

        if page != PAGES[-1]:
            time.sleep(3)

    return assets


def collect():
    started = utc_now()
    fetched = 0

    try:
        assets = fetch_assets()
        fetched = len(assets)
        observed_at = int(time.time())

        records = []
        seen = set()

        for asset in assets:
            coin_id = asset.get("id")
            symbol = asset.get("symbol")

            if not coin_id or not symbol:
                raise ValueError(
                    "API returned an asset without identity"
                )

            if coin_id in seen:
                raise ValueError(
                    f"Duplicate coin ID: {coin_id}"
                )

            seen.add(coin_id)

            records.append((
                coin_id,
                symbol.upper(),
                asset.get("name"),
                observed_at,
                asset.get("current_price"),
                asset.get("market_cap"),
                asset.get("total_volume"),
                asset.get("price_change_percentage_1h_in_currency"),
                asset.get("price_change_percentage_24h_in_currency"),
                asset.get("price_change_percentage_7d_in_currency"),
                asset.get("market_cap_rank"),
            ))

        with sqlite3.connect(DB_PATH, timeout=15) as conn:
            initialize_database(conn)

            before = conn.total_changes

            conn.executemany("""
                INSERT OR IGNORE INTO discovery_snapshots (
                    coin_id, symbol, name, observed_at,
                    price, market_cap, volume_24h,
                    move_1h, move_24h, move_7d,
                    market_cap_rank
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, records)

            inserted = conn.total_changes - before

            conn.execute("""
                INSERT INTO discovery_collection_runs (
                    started_at, finished_at, status,
                    assets_fetched, records_inserted, error
                ) VALUES (?, ?, 'SUCCESS', ?, ?, NULL)
            """, (
                started, utc_now(), fetched, inserted
            ))

            conn.commit()

        print("\nSENTINEL DISCOVERY V2")
        print(f"Assets fetched: {fetched}")
        print(f"Records inserted: {inserted}")
        print(f"Research database: {DB_PATH}")
        print("Production database: UNCHANGED")

    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        print(f"COLLECTION FAILED: {error}", file=sys.stderr)

        try:
            record_run(started, "FAILED", fetched, 0, error)
        except Exception as log_error:
            print(
                f"Could not record failure: {log_error}",
                file=sys.stderr
            )

        raise


def main():
    # Windows-only, nonblocking, single-instance lock.
    import msvcrt

    with open(LOCK_PATH, "a+b") as lock_file:
        lock_file.seek(0)
        lock_file.write(b"0")
        lock_file.flush()
        lock_file.seek(0)

        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print("Collector already running; skipping.")
            return

        try:
            collect()
        finally:
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    main()
