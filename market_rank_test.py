import asyncio

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


async def main():

    network = Network.mainnet()
    client = AsyncClient(network)

    print("Discovering markets...")

    response = await client.fetch_chain_derivative_markets()

    markets = {}

    for item in response["markets"]:

        market = item["market"]

        if (
            market.get("isPerpetual")
            and market.get("status") == "Active"
        ):

            market_id = market["marketId"]
            ticker = market["ticker"]

            markets[market_id] = ticker

    print(
        f"Active perpetual markets found: "
        f"{len(markets)}"
    )

    print("\nFetching aggregate market volumes...")

    volume_response = await client.fetch_aggregate_market_volumes(
        market_ids=list(markets.keys())
    )

    ranked = []

    for item in volume_response["volumes"]:

        market_id = item["marketId"]

        if market_id not in markets:
            continue

        volume = item["volume"]

        try:
            maker = int(volume.get("makerVolume", "0"))
            taker = int(volume.get("takerVolume", "0"))
        except (ValueError, TypeError):
            continue

        # For now this is an ACTIVITY VALUE,
        # not displayed as USD volume.
        total_activity = maker + taker

        ranked.append({
            "ticker": markets[market_id],
            "market_id": market_id,
            "maker": maker,
            "taker": taker,
            "activity": total_activity,
        })

    ranked.sort(
        key=lambda x: x["activity"],
        reverse=True
    )

    print(
        f"Markets with volume data: "
        f"{len(ranked)}"
    )

    print("\n========== TOP 30 BY RAW ACTIVITY ==========\n")

    for number, market in enumerate(
        ranked[:30],
        start=1
    ):

        print(
            f"{number:>2}. "
            f"{market['ticker']:<25} "
            f"Activity: {market['activity']}"
        )


if __name__ == "__main__":
    asyncio.run(main())