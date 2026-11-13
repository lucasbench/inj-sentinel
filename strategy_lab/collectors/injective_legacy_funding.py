"""
Backfill funding history from Injective's legacy USDT-quoted perps (paused
since May 2026, when trading moved to the USDC perps) into the research DB
(strategy_lab/data/market_history.db, table funding, venue 'INJECTIVE_USDT').

The USDC perps only have ~6 months of funding. The USDT perps cover
2021-2026 and are the only record of how Injective funding behaved across
earlier regimes. They are a separate venue label because they were different
markets (different collateral, possibly different traders).

Public indexer data only; no keys, no orders, never touches
sentinel_history.db. Idempotent: pages backwards in time from the oldest row
already stored (or from now), so it can be stopped and rerun.

    .venv\\Scripts\\python.exe strategy_lab\\collectors\\injective_legacy_funding.py
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from market_history import DB_PATH, connect  # noqa: E402

VENUE = "INJECTIVE_USDT"
PAGE = 500   # indexer maximum
LEGACY_MARKETS = {   # paused '<SYM>/USDT PERP' markets on Injective mainnet
    "INJ": "0x9b9980167ecc3645ff1a5517886652d94a0825e54a77d2057cbbe3ebee015963",
    "BTC": "0x4ca0f92fc28be0c9761326016b5a1a2177dd6375558365116b5bdda9abc229ce",
    "ETH": "0x54d4505adef6a5cef26bc403a33d595620ded4e15b9e2bc3dd489b714813366a",
    "BNB": "0x1c79dac019f73e4060494ab1b4fcba734350656d6fc4d474f6a238c13c6f9ced",
    "SOL": "0x06c5a306492ddc2b8dc56969766959163287ed68a6b59baa2f42330dda0aebe0",
    "XRP": "0x63bafbeee644b6606afb8476dd378fba35d516c7081d6045145790af963545aa",
    "TIA": "0x9066bfa1bd97685e0df4e22a104f510fb867fde7f74a52f3341c7f5f56eb889c",
    "SUI": "0x18b2ca44b3d20a3b87c87d3765669b09b73b5e900693896c08394c70e79ab1e7",
}


def parse_rates(response):
    return [(int(row["timestamp"]), float(row["rate"]))
            for row in response.get("fundingRates", [])]


async def backfill_symbol(conn, fetch, symbol, market_id):
    """Page backwards (newest first) from the oldest stored row."""
    oldest = conn.execute(
        "SELECT MIN(funding_time) FROM funding WHERE venue=? AND symbol=?",
        (VENUE, symbol)).fetchone()[0]
    end_time, added = (oldest - 1 if oldest else None), 0
    while True:
        rows = parse_rates(await fetch(market_id, end_time))
        if not rows:
            break
        conn.executemany(
            "INSERT OR IGNORE INTO funding VALUES (?, ?, ?, ?, NULL)",
            [(VENUE, symbol, t, rate) for t, rate in rows])
        conn.commit()
        added += len(rows)
        new_end = min(t for t, _ in rows) - 1
        if len(rows) < PAGE or (end_time is not None and new_end >= end_time):
            break
        end_time = new_end
    return added


async def run(symbols, db_path):
    from pyinjective.client.model.pagination import PaginationOption
    from pyinjective.core.network import Network
    from pyinjective.indexer_client import IndexerClient

    indexer = IndexerClient(Network.mainnet())

    async def fetch(market_id, end_time):
        await asyncio.sleep(0.1)
        return await indexer.fetch_funding_rates(
            market_id=market_id,
            pagination=PaginationOption(limit=PAGE, end_time=end_time))

    conn = connect(Path(db_path))
    for symbol in symbols:
        try:
            added = await backfill_symbol(conn, fetch, symbol, LEGACY_MARKETS[symbol])
            first, last, n = conn.execute(
                "SELECT date(MIN(funding_time)/1000,'unixepoch'), "
                "date(MAX(funding_time)/1000,'unixepoch'), COUNT(*) "
                "FROM funding WHERE venue=? AND symbol=?", (VENUE, symbol)).fetchone()
            print(f"{symbol}: +{added} rows, {n} total, {first} -> {last}", flush=True)
        except Exception as error:
            print(f"{symbol}: FAILED {error}", flush=True)
    conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=list(LEGACY_MARKETS))
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()
    asyncio.run(run(args.symbols, args.db))


if __name__ == "__main__":
    main()
