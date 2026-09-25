import asyncio

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


INJ_USDC_PERP = (
    "0x790aee464fbbd02cf4476444554c71d1"
    "225f7edfe15e6dc7f874c455fd883d31"
)


async def main():
    network = Network.mainnet()
    client = AsyncClient(network)

    print("===== INJ PERPETUAL FUNDING =====")

    funding = await client.fetch_chain_perpetual_market_funding(
        market_id=INJ_USDC_PERP
    )

    print("\n===== FUNDING METHODS =====")

    for method in dir(client):
        if "fund" in method.lower():
            print(method)

    print(funding)

    print("\n===== INJ PERPETUAL MARKET INFO =====")

    market_info = await client.fetch_chain_perpetual_market_info(
        market_id=INJ_USDC_PERP
    )

    print(market_info)


if __name__ == "__main__":
    asyncio.run(main())