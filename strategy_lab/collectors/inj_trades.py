import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from pyinjective.core.network import Network
from pyinjective.indexer_client import IndexerClient
from pyinjective.client.model.pagination import PaginationOption

MARKET_ID = "0x790aee464fbbd02cf4476444554c71d1225f7edfe15e6dc7f874c455fd883d31"

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
OUTPUT = DATA_DIR / "inj_trades_sample.json"


async def main():
    print("=" * 70)
    print("SENTINEL STRATEGY LAB - HISTORICAL TRADE SAMPLE")
    print("=" * 70)

    if OUTPUT.exists():
        raise SystemExit("STOP: Sample file already exists.")

    client = IndexerClient(Network.mainnet())

    result = await asyncio.wait_for(
        client.fetch_derivative_trades(
            market_ids=[MARKET_ID],
            pagination=PaginationOption(skip=0, limit=100),
        ),
        timeout=30,
    )

    trades = result.get("trades", [])

    print("Records received:", len(trades))

    if not trades:
        raise SystemExit("STOP: No trades returned.")

    records = []

    for trade in trades:
        executed_at = trade.get("executedAt")

        timestamp = None
        if executed_at:
            timestamp = datetime.fromtimestamp(
                int(executed_at) / 1000,
                tz=timezone.utc,
            ).isoformat()

        records.append({
            "trade_id": trade.get("tradeId"),
            "executed_at_ms": executed_at,
            "executed_at_utc": timestamp,
            "raw_trade": trade,
        })

    payload = {
        "source": "injective_indexer",
        "market_id": MARKET_ID,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "record_count": len(records),
        "records": records,
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, default=str)

    print("Saved:", OUTPUT)
    print("Unique trade IDs:", len({
        item["trade_id"] for item in records
    }))
    print("Earliest timestamp:", min(
        item["executed_at_utc"] for item in records
        if item["executed_at_utc"]
    ))
    print("Latest timestamp:", max(
        item["executed_at_utc"] for item in records
        if item["executed_at_utc"]
    ))

    print("\nSAMPLE COMPLETE - NO TRADES PLACED")


if __name__ == "__main__":
    asyncio.run(main())
