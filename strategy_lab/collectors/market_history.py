"""
Collect long-horizon public market history into a separate research DB.

Sources (public, no API key, no orders):
  - OKX USDT perpetual 1h candles   (/api/v5/market/history-candles)
  - Hyperliquid hourly funding rates (POST /info, type=fundingHistory)

Binance and Bybit refuse requests from this location and are not used.

The collector is idempotent and resumable: it fills newer data first,
then backfills older data down to --since. It never touches
sentinel_history.db.

Usage:
    .venv\\Scripts\\python.exe strategy_lab\\collectors\\market_history.py
    .venv\\Scripts\\python.exe strategy_lab\\collectors\\market_history.py --symbols BTC ETH
"""

import argparse
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "market_history.db"
DEFAULT_SYMBOLS = (
    "BTC", "ETH", "SOL", "INJ", "BNB", "XRP",
    "DOGE", "AVAX", "LINK", "SUI", "TIA", "SEI",
)
DEFAULT_SINCE = "2021-01-01"
OKX_URL = "https://www.okx.com/api/v5/market/history-candles"
HL_URL = "https://api.hyperliquid.xyz/info"
OKX_PAGE = 100
OKX_BARS = {"1h": "1H", "1m": "1m"}
HL_PAGE = 500
HOUR_MS = 3_600_000
REQUEST_PAUSE_SECONDS = 0.15
HEADERS = {"User-Agent": "research-collector/1.0"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    venue TEXT NOT NULL,
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    open_time INTEGER NOT NULL,      -- ms epoch, bar open
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume_base REAL,
    volume_quote REAL,
    PRIMARY KEY (venue, symbol, interval, open_time)
);
CREATE TABLE IF NOT EXISTS funding (
    venue TEXT NOT NULL,
    symbol TEXT NOT NULL,
    funding_time INTEGER NOT NULL,   -- ms epoch
    rate REAL NOT NULL,              -- per funding interval
    premium REAL,
    PRIMARY KEY (venue, symbol, funding_time)
);
"""


def connect(path=DB_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def http_get_json(session, url, params=None, json_body=None, retries=4):
    for attempt in range(retries):
        try:
            if json_body is None:
                response = session.get(url, params=params, timeout=20)
            else:
                response = session.post(url, json=json_body, timeout=20)
            if response.status_code == 429:
                raise requests.HTTPError("rate limited")
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError):
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
    return None


# ------------------------------------------------------------------
# OKX candles
# ------------------------------------------------------------------

def parse_okx_candles(rows):
    """OKX rows: [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm].
    Keep confirmed bars only."""
    parsed = []
    for row in rows:
        if len(row) < 9 or row[8] != "1":
            continue
        parsed.append((
            int(row[0]), float(row[1]), float(row[2]), float(row[3]),
            float(row[4]), float(row[6]), float(row[7]),
        ))
    return parsed


def store_candles(conn, symbol, bars, interval="1h"):
    conn.executemany(
        """INSERT OR IGNORE INTO candles
           VALUES ('OKX', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(symbol, interval, *bar) for bar in bars],
    )
    conn.commit()


def okx_page_backward(fetch, symbol, before_ms, interval="1h"):
    """Return bars strictly older than before_ms (newest first)."""
    data = fetch({
        "instId": f"{symbol}-USDT-SWAP",
        "bar": OKX_BARS[interval],
        "limit": OKX_PAGE,
        "after": before_ms,
    })
    return parse_okx_candles(data or [])


def collect_okx_candles(conn, symbol, since_ms, fetch, now_ms=None,
                        interval="1h"):
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    newest, oldest = conn.execute(
        """SELECT MAX(open_time), MIN(open_time) FROM candles
           WHERE venue='OKX' AND symbol=? AND interval=?""",
        (symbol, interval),
    ).fetchone()

    added = 0
    # Phase 1: newest data down to what is already stored.
    cursor = now_ms + HOUR_MS
    stop_at = newest if newest is not None else since_ms
    while True:
        bars = okx_page_backward(fetch, symbol, cursor, interval)
        if not bars:
            break
        store_candles(conn, symbol, bars, interval)
        added += len(bars)
        cursor = min(bar[0] for bar in bars)
        if cursor <= stop_at:
            break

    # Phase 2: backfill older than the oldest stored bar.
    if newest is not None:
        cursor = oldest
        while cursor > since_ms:
            bars = okx_page_backward(fetch, symbol, cursor, interval)
            if not bars:
                break
            store_candles(conn, symbol, bars, interval)
            added += len(bars)
            cursor = min(bar[0] for bar in bars)
    return added


# ------------------------------------------------------------------
# Hyperliquid funding
# ------------------------------------------------------------------

def parse_hl_funding(rows):
    return [
        (int(row["time"]), float(row["fundingRate"]),
         float(row["premium"]) if row.get("premium") is not None else None)
        for row in rows
    ]


def collect_hl_funding(conn, symbol, since_ms, fetch, now_ms=None):
    if now_ms is None:
        now_ms = int(time.time() * 1000)
    last = conn.execute(
        """SELECT MAX(funding_time) FROM funding
           WHERE venue='HYPERLIQUID' AND symbol=?""",
        (symbol,),
    ).fetchone()[0]
    start = since_ms if last is None else last + 1
    added = 0
    while start < now_ms:
        rows = parse_hl_funding(fetch({
            "type": "fundingHistory", "coin": symbol, "startTime": start,
        }) or [])
        if not rows:
            break
        conn.executemany(
            """INSERT OR IGNORE INTO funding
               VALUES ('HYPERLIQUID', ?, ?, ?, ?)""",
            [(symbol, *row) for row in rows],
        )
        conn.commit()
        added += len(rows)
        newest = max(row[0] for row in rows)
        if len(rows) < HL_PAGE or newest < start:
            break
        start = newest + 1
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=list(DEFAULT_SYMBOLS))
    parser.add_argument("--since", default=DEFAULT_SINCE,
                        help="UTC date YYYY-MM-DD")
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--interval", choices=sorted(OKX_BARS), default="1h")
    parser.add_argument("--no-funding", action="store_true")
    parser.add_argument("--no-candles", action="store_true",
                        help="collect Hyperliquid funding only")
    args = parser.parse_args()

    since_ms = int(datetime.strptime(args.since, "%Y-%m-%d")
                   .replace(tzinfo=timezone.utc).timestamp() * 1000)
    session = requests.Session()
    session.headers.update(HEADERS)

    def okx_fetch(params):
        time.sleep(REQUEST_PAUSE_SECONDS)
        body = http_get_json(session, OKX_URL, params=params)
        if body.get("code") != "0":
            raise RuntimeError(f"OKX error: {body}")
        return body["data"]

    def hl_fetch(body):
        time.sleep(REQUEST_PAUSE_SECONDS)
        return http_get_json(session, HL_URL, json_body=body)

    conn = connect(Path(args.db))
    for symbol in args.symbols:
        try:
            candles = 0 if args.no_candles else collect_okx_candles(
                conn, symbol, since_ms, okx_fetch, interval=args.interval)
            funding = 0 if args.no_funding else collect_hl_funding(
                conn, symbol, since_ms, hl_fetch)
            print(f"{symbol}: +{candles} candles, +{funding} funding rows",
                  flush=True)
        except Exception as error:  # keep going with other symbols
            print(f"{symbol}: FAILED {error}", flush=True)
    conn.close()


if __name__ == "__main__":
    main()
