"""
Collect Injective perpetual funding-rate history into the research DB
(strategy_lab/data/market_history.db, table funding, venue 'INJECTIVE').

Public indexer data only; no keys, no orders, never touches
sentinel_history.db. Idempotent: pages newest-first and stops once it
reaches rows already stored.

    .venv\\Scripts\\python.exe strategy_lab\\collectors\\injective_funding.py
"""

import argparse
import asyncio
from pathlib import Path

from market_history import DB_PATH, DEFAULT_SYMBOLS, connect

PAGE = 100


def perp_markets(markets, symbols):
    """Map symbol -> market id for '<SYM>/USDC PERP' or '<SYM>/USDT PERP'
    (USDC preferred)."""
    found = {}
    for market_id, market in markets.items():
        ticker = getattr(market, "ticker", "")
        for quote in ("USDT", "USDC"):
            for symbol in symbols:
                if ticker == f"{symbol}/{quote} PERP":
                    if symbol not in found or quote == "USDC":
                        found[symbol] = market_id
    return found


def parse_rates(response):
    return [(int(row["timestamp"]), float(row["rate"]))
            for row in response.get("fundingRates", [])]


async def collect_symbol(conn, fetch, symbol, market_id):
    newest = conn.execute(
        "SELECT MAX(funding_time) FROM funding WHERE venue='INJECTIVE' AND symbol=?",
        (symbol,)).fetchone()[0]
    skip, added = 0, 0
    while True:
        rows = parse_rates(await fetch(market_id, skip, PAGE))
        if not rows:
            break
        fresh = [r for r in rows if newest is None or r[0] > newest]
        conn.executemany(
            "INSERT OR IGNORE INTO funding VALUES ('INJECTIVE', ?, ?, ?, NULL)",
            [(symbol, t, rate) for t, rate in fresh])
        conn.commit()
        added += len(fresh)
        if len(fresh) < len(rows) or len(rows) < PAGE:
            break
        skip += PAGE
    return added


async def run(symbols, db_path):
    from pyinjective.async_client_v2 import AsyncClient
    from pyinjective.client.model.pagination import PaginationOption
    from pyinjective.core.network import Network
    from pyinjective.indexer_client import IndexerClient

    network = Network.mainnet()
    markets = perp_markets(await AsyncClient(network).all_derivative_markets(),
                           symbols)
    indexer = IndexerClient(network)

    async def fetch(market_id, skip, limit):
        await asyncio.sleep(0.1)
        return await indexer.fetch_funding_rates(
            market_id=market_id,
            pagination=PaginationOption(skip=skip, limit=limit))

    conn = connect(Path(db_path))
    for symbol in symbols:
        if symbol not in markets:
            print(f"{symbol}: no Injective perp market")
            continue
        try:
            added = await collect_symbol(conn, fetch, symbol, markets[symbol])
            print(f"{symbol}: +{added} Injective funding rows", flush=True)
        except Exception as error:
            print(f"{symbol}: FAILED {error}", flush=True)
    conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=list(DEFAULT_SYMBOLS))
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()
    asyncio.run(run(args.symbols, args.db))


if __name__ == "__main__":
    main()
