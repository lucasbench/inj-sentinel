import asyncio

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


async def main():

    network = Network.mainnet()
    client = AsyncClient(network)

    print("Discovering active Injective perpetual markets...\n")

    response = await client.fetch_chain_derivative_markets()

    active_markets = []

    for item in response["markets"]:

        market = item["market"]

        # Only active perpetual markets
        if (
            market["isPerpetual"]
            and market["status"] == "Active"
        ):

            ticker = market["ticker"]
            market_id = market["marketId"]

            # Mark price is scaled by 10^18
            mark_price_raw = item.get("markPrice", "0")

            try:
                mark_price = int(mark_price_raw) / 10**18
            except (ValueError, TypeError):
                mark_price = 0

            active_markets.append({
                "ticker": ticker,
                "market_id": market_id,
                "mark_price": mark_price
            })

    # Sort alphabetically
    active_markets.sort(
        key=lambda market: market["ticker"]
    )

    print(
        f"Active perpetual markets discovered: "
        f"{len(active_markets)}"
    )

    print("=" * 85)

    for number, market in enumerate(
        active_markets,
        start=1
    ):

        print(
            f"{number:>3}. "
            f"{market['ticker']:<25} "
            f"${market['mark_price']:>12,.4f}"
        )

        print(
            f"     {market['market_id']}"
        )


if __name__ == "__main__":
    asyncio.run(main())