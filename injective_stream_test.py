import asyncio
import time

from injective_quants import ChainStreamClient, chain_stream_pb
from pyinjective.core.network import Network


INJ_USDC_PERP = (
    "0x790aee464fbbd02cf4476444554c71d1"
    "225f7edfe15e6dc7f874c455fd883d31"
)

# How long Sentinel remembers trades
WINDOW_SECONDS = 300

# This list stores recent trades
trades = []


def clean_old_trades():
    """Remove trades older than 5 minutes."""

    cutoff = time.time() - WINDOW_SECONDS

    trades[:] = [
        trade
        for trade in trades
        if trade["timestamp"] >= cutoff
    ]

def calculate_risk(price_change, price_range,
                   long_liquidations, short_liquidations):

    score = 0
    reasons = []

    # ---------------------------------
    # PRICE MOVEMENT RISK
    # ---------------------------------

    abs_change = abs(price_change)

    if abs_change >= 5:
        score += 30
        reasons.append("Extreme short-term price movement")

    elif abs_change >= 3:
        score += 20
        reasons.append("Large short-term price movement")

    elif abs_change >= 1:
        score += 10
        reasons.append("Elevated short-term price movement")


    # ---------------------------------
    # VOLATILITY RISK
    # ---------------------------------

    if price_range >= 5:
        score += 30
        reasons.append("Extreme price range")

    elif price_range >= 3:
        score += 20
        reasons.append("High price volatility")

    elif price_range >= 1:
        score += 10
        reasons.append("Elevated price volatility")


    # ---------------------------------
    # LIQUIDATION RISK
    # ---------------------------------

    liquidations = long_liquidations + short_liquidations

    if liquidations >= 10:
        score += 30
        reasons.append("Heavy liquidation activity")

    elif liquidations >= 5:
        score += 20
        reasons.append("Elevated liquidation activity")

    elif liquidations > 0:
        score += 10
        reasons.append("Liquidations detected")


    # ---------------------------------
    # RISK LEVEL
    # ---------------------------------

    if score >= 60:
        level = "CRITICAL"

    elif score >= 40:
        level = "HIGH"

    elif score >= 20:
        level = "MEDIUM"

    else:
        level = "LOW"


    return score, level, reasons

def display_market_stats():
    """Calculate statistics from our recent trades."""

    clean_old_trades()

    if not trades:
        return

    prices = [trade["price"] for trade in trades]
    quantities = [trade["quantity"] for trade in trades]

    first_price = prices[0]
    last_price = prices[-1]

    price_change = (
        (last_price - first_price)
        / first_price
    ) * 100

    highest_price = max(prices)
    lowest_price = min(prices)

    price_range = (
        (highest_price - lowest_price)
        / lowest_price
    ) * 100

    total_volume = sum(quantities)
    average_trade = total_volume / len(trades)
    largest_trade = max(quantities)

    long_liquidations = sum(
        1
        for trade in trades
        if trade["liquidation"]
        and trade["direction"] == "LONG"
    )

    short_liquidations = sum(
        1
        for trade in trades
        if trade["liquidation"]
        and trade["direction"] == "SHORT"
    )

    risk_score, risk_level, risk_reasons = calculate_risk(
    price_change,
    price_range,
    long_liquidations,
    short_liquidations
    )

    print("\n========== INJ SENTINEL LIVE ==========")

    print(f"\nPrice:                 ${last_price:,.4f}")

    print("\nLAST 5 MINUTES")
    print(f"Trade events:           {len(trades)}")
    print(f"Volume:                 {total_volume:,.4f} INJ")
    print(f"Average trade:          {average_trade:,.4f} INJ")
    print(f"Largest trade:          {largest_trade:,.4f} INJ")

    print("\nPRICE ACTIVITY")
    print(f"Price change:           {price_change:+.2f}%")
    print(f"High:                   ${highest_price:,.4f}")
    print(f"Low:                    ${lowest_price:,.4f}")
    print(f"Range:                  {price_range:.2f}%")

    print("\nLIQUIDATIONS")
    print(f"Long:                    {long_liquidations}")
    print(f"Short:                   {short_liquidations}")

    print("\n========================================")
    print("\nSENTINEL RISK")
    print(f"Score:                   {risk_score}/100")
    print(f"Level:                   {risk_level}")

    if risk_reasons:
        print("Triggers:")

        for reason in risk_reasons:
            print(f"  - {reason}")
    else:
        print("Triggers:                None")
        print("Listening for Injective events...")


async def process_event(event):

    for trade in event["derivativeTrades"]:

        if trade["marketId"] != INJ_USDC_PERP:
            continue

        position = trade["positionDelta"]

        price = int(position["executionPrice"]) / 10**18
        quantity = int(position["executionQuantity"]) / 10**18

        direction = (
            "LONG"
            if position["isLong"]
            else "SHORT"
        )

        trade_id = trade["tradeId"]

        # The two sides of a matched trade usually share
        # the same base trade ID:
        # 184298244_0
        # 184298244_1
        base_trade_id = trade_id.rsplit("_", 1)[0]

        # Don't count the same matched trade twice
        already_seen = any(
            existing_trade["base_trade_id"] == base_trade_id
            for existing_trade in trades
        )

        if already_seen:
            continue

        trades.append({
            "timestamp": time.time(),
            "base_trade_id": base_trade_id,
            "price": price,
            "quantity": quantity,
            "direction": direction,
            "liquidation": trade["isLiquidation"]
        })

    # Display statistics after receiving events
    if event["derivativeTrades"]:
        display_market_stats()

    for funding in event["marketFundingUpdates"]:
        print("\n===== FUNDING UPDATE =====")
        print(funding)


async def main():

    network = Network.mainnet()
    client = ChainStreamClient(network)

    print("INJ Sentinel Live Monitor")
    print("Building rolling 5-minute market statistics...")
    print("Press CTRL+C to stop.\n")

    try:

        await client.listen(

            callback=process_event,

            derivative_trades_filter=chain_stream_pb.TradesFilter(
                market_ids=[INJ_USDC_PERP]
            ),

            market_funding_filter=chain_stream_pb.MarketFundingFilter(
                market_ids=[INJ_USDC_PERP]
            ),
        )

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())