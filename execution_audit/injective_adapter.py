import asyncio
import math
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient

from market_data_model import MarketQuote


DB = Path(__file__).resolve().parents[1] / "sentinel_history.db"


def resolve_market_id(symbol):
    with closing(sqlite3.connect(
        f"{DB.as_uri()}?mode=ro", uri=True
    )) as conn:
        rows = conn.execute("""
            SELECT market_id
            FROM live_watchlist
            WHERE symbol = ?
            UNION
            SELECT market_id
            FROM market_promotions
            WHERE symbol = ?
        """, (symbol, symbol)).fetchall()

    market_ids = {
        row[0] for row in rows
        if row[0] and str(row[0]).strip()
    }

    if len(market_ids) != 1:
        raise ValueError(
            f"Market mapping must be unique for {symbol}: "
            f"found {len(market_ids)}"
        )

    return market_ids.pop()


def decode_price(value):
    if value is None:
        return None

    result = int(value) / 10**18

    if not math.isfinite(result):
        return None

    return result


async def fetch_quote(symbol):
    market_id = resolve_market_id(symbol)
    client = AsyncClient(Network.mainnet())

    try:
        response = await asyncio.wait_for(
            client.fetch_derivative_mid_price_and_tob(
                market_id=market_id
            ),
            timeout=15
        )

        observed_at = datetime.now(timezone.utc).isoformat()

        bid = decode_price(response.get("bestBuyPrice"))
        ask = decode_price(response.get("bestSellPrice"))

        valid = (
            bid is not None
            and ask is not None
            and bid > 0
            and ask >= bid
        )

        return MarketQuote(
            provider="injective",
            asset_class="crypto",
            instrument_type="perpetual",
            symbol=symbol,
            market_id=market_id,
            observed_at_utc=observed_at,
            bid=bid,
            ask=ask,
            quote_integrity=(
                "VALID_QUOTE" if valid else "INVALID_BOOK"
            ),
        )

    finally:
        close = getattr(client, "close", None)
        if callable(close):
            result = close()
            if asyncio.iscoroutine(result):
                await result


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: python injective_adapter.py SYMBOL"
        )

    quote = asyncio.run(fetch_quote(sys.argv[1]))
    print(json.dumps(quote.to_dict(), indent=2))
