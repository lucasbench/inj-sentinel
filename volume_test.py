import asyncio

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


BTC_MARKET_ID = (
    "0x0ee7ca44147bab6ec81ac293b5fe7915"
    "488e612af59964b2d663d6008d861dee"
)

INJ_MARKET_ID = (
    "0x790aee464fbbd02cf4476444554c71d1"
    "225f7edfe15e6dc7f874c455fd883d31"
)


async def main():

    network = Network.mainnet()
    client = AsyncClient(network)

    print("Fetching BTC + INJ market volumes...\n")

    response = await client.fetch_aggregate_market_volumes(
        market_ids=[
            BTC_MARKET_ID,
            INJ_MARKET_ID
        ]
    )

    print("===== RESPONSE KEYS =====")
    print(response.keys())

    print("\n===== RAW VOLUME RESPONSE =====")
    print(response)


if __name__ == "__main__":
    asyncio.run(main())