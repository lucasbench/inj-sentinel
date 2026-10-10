import argparse
import asyncio
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient

DB = Path(__file__).resolve().parents[1] / "sentinel_history.db"


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def decode(value):
    return None if value is None else int(value) / 10**18


def resolve_market_id(symbol):
    with sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True) as conn:
        rows = conn.execute("""
            SELECT DISTINCT market_id
            FROM market_windows
            WHERE symbol = ?
              AND market_id IS NOT NULL
              AND market_id != ''
        """, (symbol,)).fetchall()

    if len(rows) != 1:
        raise ValueError(
            f"{symbol}: expected exactly one historical market ID, "
            f"found {len(rows)}"
        )

    market_id = rows[0][0]

    if (
        len(market_id) != 66
        or not market_id.startswith("0x")
        or any(c not in "0123456789abcdefABCDEF" for c in market_id[2:])
    ):
        raise ValueError("Invalid market ID format")

    return market_id


async def snapshot(symbol, market_id):
    client = AsyncClient(Network.mainnet())

    try:
        market_started = time.time()
        market_response = await client.fetch_chain_derivative_market(
            market_id=market_id
        )
        market_received = time.time()

        book_started = time.time()
        book_response = await client.fetch_derivative_mid_price_and_tob(
            market_id=market_id
        )
        book_received = time.time()

        market = market_response.get("market") or {}

        mark = decode(market.get("markPrice"))
        bid = decode(book_response.get("bestBuyPrice"))
        ask = decode(book_response.get("bestSellPrice"))

        spread_pct = None
        divergence_pct = None
        status = "MISSING_OR_INVALID_QUOTE"

        if (
            mark is not None and mark > 0
            and bid is not None and bid > 0
            and ask is not None and ask >= bid
        ):
            mid = (bid + ask) / 2
            spread_pct = (ask - bid) / mid * 100
            divergence_pct = abs(mark - mid) / mid * 100
            status = "VALID_QUOTE"

        report = {
            "mode": "READ_ONLY_ONE_SHOT",
            "symbol": symbol,
            "market_id": market_id,
            "market_request_started_utc": utc(market_started),
            "market_response_received_utc": utc(market_received),
            "book_request_started_utc": utc(book_started),
            "book_response_received_utc": utc(book_received),
            "mark_price": mark,
            "best_bid": bid,
            "best_ask": ask,
            "spread_pct": spread_pct,
            "mark_mid_divergence_pct": divergence_pct,
            "quote_integrity": status,
            "market_request_seconds": round(
                market_received - market_started, 3
            ),
            "book_request_seconds": round(
                book_received - book_started, 3
            ),
        }

        print(json.dumps(report, indent=2))

    finally:
        close = getattr(client, "close", None)
        if callable(close):
            result = close()
            if asyncio.iscoroutine(result):
                await result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "symbol",
        help="Injective market symbol, e.g. INJ, TIA, SUI"
    )
    args = parser.parse_args()

    symbol = args.symbol.strip().upper()
    market_id = resolve_market_id(symbol)

    asyncio.run(snapshot(symbol, market_id))


if __name__ == "__main__":
    main()
