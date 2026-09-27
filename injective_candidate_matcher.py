import asyncio

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network

from universe_candidates import generate_candidates


def normalize_symbol(value):

    if not value:
        return None

    return str(value).strip().upper()


async def fetch_active_injective_perpetuals():

    network = Network.mainnet()
    client = AsyncClient(network)

    response = await client.fetch_chain_derivative_markets()

    markets = []

    for item in response.get("markets", []):

        market = item.get("market", {})

        if not market.get("isPerpetual"):
            continue

        if market.get("status") != "Active":
            continue

        ticker = market.get("ticker", "")
        market_id = market.get("marketId")

        oracle_base = (
            market.get("oracleBase")
            or market.get("oracle_base")
        )

        oracle_quote = (
            market.get("oracleQuote")
            or market.get("oracle_quote")
        )

        oracle_type = (
            market.get("oracleType")
            or market.get("oracle_type")
        )

        # Ticker base is useful as a fallback,
        # but oracle metadata is preferable.
        ticker_base = None

        if "/" in ticker:
            ticker_base = ticker.split("/", 1)[0]

        markets.append({
            "ticker": ticker,
            "market_id": market_id,
            "oracle_base": normalize_symbol(
                oracle_base
            ),
            "oracle_quote": normalize_symbol(
                oracle_quote
            ),
            "oracle_type": oracle_type,
            "ticker_base": normalize_symbol(
                ticker_base
            ),
        })

    return markets


def match_candidate(candidate, markets):

    symbol = normalize_symbol(
        candidate["symbol"]
    )

    # First preference:
    # Injective oracle metadata.
    oracle_matches = [
        market
        for market in markets
        if market["oracle_base"] == symbol
    ]

    if oracle_matches:

        return {
            "matched": True,
            "method": "ORACLE_BASE",
            "markets": oracle_matches,
        }

    # Fallback:
    # base component of ticker.
    ticker_matches = [
        market
        for market in markets
        if market["ticker_base"] == symbol
    ]

    if ticker_matches:

        return {
            "matched": True,
            "method": "TICKER_BASE",
            "markets": ticker_matches,
        }

    return {
        "matched": False,
        "method": None,
        "markets": [],
    }


async def main():

    print()
    print("=" * 120)
    print(
        "SENTINEL INJECTIVE CANDIDATE MATCHER"
    )
    print("=" * 120)

    print()
    print("Loading universe candidates...")

    all_results = generate_candidates()

    candidates = [
        result
        for result in all_results
        if result["candidate_state"]
        in ("WATCH", "CANDIDATE")
    ]

    candidates.sort(
        key=lambda result:
            result["candidate_score"],
        reverse=True
    )

    print(
        f"Universe candidates: "
        f"{len(candidates)}"
    )

    print()
    print(
        "Fetching active Injective "
        "perpetual markets..."
    )

    markets = (
        await fetch_active_injective_perpetuals()
    )

    print(
        f"Active Injective perpetuals: "
        f"{len(markets)}"
    )

    matched_results = []

    for candidate in candidates:

        result = match_candidate(
            candidate,
            markets
        )

        if result["matched"]:

            matched_results.append(
                (candidate, result)
            )

    print(
        f"Candidates available on Injective: "
        f"{len(matched_results)}"
    )

    print()
    print("-" * 120)

    print(
        f"{'SYM':<10}"
        f"{'STATE':<14}"
        f"{'SCORE':>10}  "
        f"{'MATCH':<14}"
        f"{'COINGECKO ASSET':<32}"
        f"{'INJECTIVE MARKET'}"
    )

    print("-" * 120)

    for candidate in candidates:

        match = match_candidate(
            candidate,
            markets
        )

        if match["matched"]:

            first_market = match["markets"][0]

            market_display = (
                f"{first_market['ticker']} | "
                f"oracle={first_market['oracle_base']}/"
                f"{first_market['oracle_quote']} | "
                f"type={first_market['oracle_type']}"
            )

            method = match["method"]

        else:

            market_display = "-"
            method = "NO MATCH"
        coin_identity = (
            f"{candidate['name']} "
            f"({candidate['coin_id']})"
        )

        print(
            f"{candidate['symbol']:<10}"
            f"{candidate['candidate_state']:<14}"
            f"{candidate['candidate_score']:>10.2f}  "
            f"{method:<14}"
            f"{coin_identity:<32}"
            f"{market_display}"
        )


    print()
    print("=" * 120)

    print(
        "Diagnostic only - no scanner, "
        "subscription, alert, or trade changes."
    )

    print("=" * 120)


if __name__ == "__main__":
    asyncio.run(main())