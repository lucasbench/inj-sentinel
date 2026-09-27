import asyncio
from collections import Counter

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


async def main():

    network = Network.mainnet()
    client = AsyncClient(network)

    print("=" * 90)
    print("SENTINEL DYNAMIC MARKET DISCOVERY AUDIT")
    print("=" * 90)

    print("\nFetching Injective derivative markets...")

    response = await client.fetch_chain_derivative_markets()

    raw_markets = response.get("markets", [])

    print(f"Raw derivative markets returned: {len(raw_markets)}")

    active_perpetuals = []

    for item in raw_markets:

        market = item.get("market", {})

        if not market.get("isPerpetual"):
            continue

        if market.get("status") != "Active":
            continue

        active_perpetuals.append(market)

    print(
        f"Active perpetual markets: "
        f"{len(active_perpetuals)}"
    )

    # --------------------------------------------------
    # Show all metadata keys returned by Injective
    # --------------------------------------------------

    all_keys = set()

    for market in active_perpetuals:
        all_keys.update(market.keys())

    print("\n" + "=" * 90)
    print("AVAILABLE MARKET METADATA FIELDS")
    print("=" * 90)

    for key in sorted(all_keys):
        print(key)

    # --------------------------------------------------
    # Oracle metadata distribution
    # --------------------------------------------------

    oracle_types = Counter()

    for market in active_perpetuals:

        oracle_type = (
            market.get("oracleType")
            or market.get("oracle_type")
            or "UNKNOWN"
        )

        oracle_types[str(oracle_type)] += 1

    print("\n" + "=" * 90)
    print("ORACLE TYPE DISTRIBUTION")
    print("=" * 90)

    for oracle_type, count in oracle_types.most_common():
        print(f"{oracle_type:<40} {count}")

    # --------------------------------------------------
    # List every active perpetual
    # --------------------------------------------------

    print("\n" + "=" * 90)
    print("ALL ACTIVE PERPETUAL MARKETS")
    print("=" * 90)

    for number, market in enumerate(
        active_perpetuals,
        start=1
    ):

        ticker = market.get("ticker")
        market_id = market.get("marketId")

        oracle_type = (
            market.get("oracleType")
            or market.get("oracle_type")
        )

        oracle_base = (
            market.get("oracleBase")
            or market.get("oracle_base")
        )

        oracle_quote = (
            market.get("oracleQuote")
            or market.get("oracle_quote")
        )

        print(
            f"{number:>3}. "
            f"{str(ticker):<32} "
            f"oracle={str(oracle_type):<20} "
            f"base={str(oracle_base):<15} "
            f"quote={str(oracle_quote):<15}"
        )

        print(
            f"     market_id={market_id}"
        )

    # --------------------------------------------------
    # Explicit QNT test
    # --------------------------------------------------

    print("\n" + "=" * 90)
    print("QNT DISCOVERY TEST")
    print("=" * 90)

    qnt_markets = [
        market
        for market in active_perpetuals
        if "QNT" in str(
            market.get("ticker", "")
        ).upper()
    ]

    if not qnt_markets:

        print("QNT NOT FOUND")

    else:

        print(
            f"QNT markets discovered: "
            f"{len(qnt_markets)}"
        )

        for market in qnt_markets:

            print("\nQNT MARKET METADATA")

            for key in sorted(market.keys()):

                print(
                    f"{key:<30}: "
                    f"{market.get(key)}"
                )

    # --------------------------------------------------
    # Metadata examples
    # --------------------------------------------------

    print("\n" + "=" * 90)
    print("FULL METADATA SAMPLE - FIRST 5 MARKETS")
    print("=" * 90)

    for market in active_perpetuals[:5]:

        print(
            f"\n--- {market.get('ticker')} ---"
        )

        for key in sorted(market.keys()):

            print(
                f"{key:<30}: "
                f"{market.get(key)}"
            )

    print("\n" + "=" * 90)
    print("AUDIT COMPLETE")
    print("=" * 90)


if __name__ == "__main__":
    asyncio.run(main())