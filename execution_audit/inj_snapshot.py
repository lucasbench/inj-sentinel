import asyncio
import json
import time
from datetime import datetime, timezone

from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient

MARKET_ID = "0x790aee464fbbd02cf4476444554c71d1225f7edfe15e6dc7f874c455fd883d31"


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def decode(value):
    return None if value is None else int(value) / 10**18


async def main():
    client = AsyncClient(Network.mainnet())

    try:
        market_started = time.time()

        market_response = await client.fetch_chain_derivative_market(
            market_id=MARKET_ID
        )

        market_received = time.time()
        book_started = time.time()

        book_response = await client.fetch_derivative_mid_price_and_tob(
            market_id=MARKET_ID
        )

        book_received = time.time()

        market = market_response.get("market") or {}

        mark = decode(market.get("markPrice"))
        bid = decode(book_response.get("bestBuyPrice"))
        ask = decode(book_response.get("bestSellPrice"))

        spread_pct = None
        mark_mid_divergence_pct = None
        quote_integrity = "UNKNOWN"

        if (
            mark is not None and mark > 0
            and bid is not None and ask is not None
        ):
            if bid > 0 and ask >= bid:
                mid = (bid + ask) / 2
                spread_pct = (ask - bid) / mid * 100
                mark_mid_divergence_pct = (
                    abs(mark - mid) / mid * 100
                )
                quote_integrity = "VALID_QUOTE"
            else:
                quote_integrity = "INVALID_BOOK"

        report = {
            "mode": "READ_ONLY_ONE_SHOT",
            "symbol": "INJ",
            "market_id": MARKET_ID,
            "market_request_started_utc": utc(market_started),
            "market_response_received_utc": utc(market_received),
            "book_request_started_utc": utc(book_started),
            "book_response_received_utc": utc(book_received),
            "mark_price": mark,
            "best_bid": bid,
            "best_ask": ask,
            "spread_pct": spread_pct,
            "mark_mid_divergence_pct": mark_mid_divergence_pct,
            "quote_integrity": quote_integrity,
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


if __name__ == "__main__":
    asyncio.run(main())
