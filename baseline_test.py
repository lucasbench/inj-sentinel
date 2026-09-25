import asyncio
from datetime import datetime, timezone
from collections import defaultdict

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.core.network import Network


INJ_MARKET_ID = (
    "0x790aee464fbbd02cf4476444554c71d1"
    "225f7edfe15e6dc7f874c455fd883d31"
)


async def main():

    network = Network.mainnet()
    client = AsyncClient(network)

    print("Fetching INJ historical trades...\n")

    response = await client.fetch_historical_trade_records(
        market_id=INJ_MARKET_ID
    )

    trade_records = response.get("tradeRecords", [])

    if not trade_records:
        print("No historical trade records returned.")
        return

    records = trade_records[0].get(
        "latestTradeRecords",
        []
    )

    if not records:
        print("No trades returned.")
        return

    # ------------------------------------------
    # CONVERT RAW DATA
    # ------------------------------------------

    trades = []

    for record in records:

        try:
            timestamp = int(record["timestamp"])

            price = (
                int(record["price"])
                / 10**18
            )

            quantity = (
                int(record["quantity"])
                / 10**18
            )

        except (
            KeyError,
            ValueError,
            TypeError
        ):
            continue

        trades.append({
            "timestamp": timestamp,
            "price": price,
            "quantity": quantity,
        })

    trades.sort(
        key=lambda x: x["timestamp"]
    )

    if not trades:
        print("No valid trades found.")
        return

    # ------------------------------------------
    # BASIC HISTORY INFORMATION
    # ------------------------------------------

    first_time = datetime.fromtimestamp(
        trades[0]["timestamp"],
        tz=timezone.utc
    )

    last_time = datetime.fromtimestamp(
        trades[-1]["timestamp"],
        tz=timezone.utc
    )

    history_seconds = (
        trades[-1]["timestamp"]
        - trades[0]["timestamp"]
    )

    print("===== HISTORY INFORMATION =====")

    print(
        f"Records:       {len(trades)}"
    )

    print(
        f"First trade:   {first_time}"
    )

    print(
        f"Last trade:    {last_time}"
    )

    print(
        f"History span:  "
        f"{history_seconds / 60:.2f} minutes"
    )

    # ------------------------------------------
    # CREATE 5-MINUTE BUCKETS
    # ------------------------------------------

    buckets = defaultdict(list)

    bucket_size = 300

    for trade in trades:

        bucket_timestamp = (
            trade["timestamp"]
            // bucket_size
            * bucket_size
        )

        buckets[bucket_timestamp].append(
            trade
        )

    print("\n===== 5-MINUTE WINDOWS =====")

    bucket_results = []

    for bucket_timestamp in sorted(buckets):

        bucket = buckets[bucket_timestamp]

        prices = [
            trade["price"]
            for trade in bucket
        ]

        quantities = [
            trade["quantity"]
            for trade in bucket
        ]

        trade_count = len(bucket)

        total_quantity = sum(quantities)

        first_price = prices[0]
        last_price = prices[-1]

        high = max(prices)
        low = min(prices)

        price_change = (
            ((last_price - first_price)
             / first_price)
            * 100
            if first_price
            else 0
        )

        price_range = (
            ((high - low) / low)
            * 100
            if low
            else 0
        )

        bucket_results.append({
            "timestamp": bucket_timestamp,
            "trades": trade_count,
            "quantity": total_quantity,
            "change": price_change,
            "range": price_range,
        })

        bucket_time = datetime.fromtimestamp(
            bucket_timestamp,
            tz=timezone.utc
        )

        print(
            f"\n{bucket_time}"
        )

        print(
            f"Trades:       {trade_count}"
        )

        print(
            f"Quantity:     {total_quantity:.4f} INJ"
        )

        print(
            f"Price change: {price_change:+.2f}%"
        )

        print(
            f"Price range:  {price_range:.2f}%"
        )

    # ------------------------------------------
    # BASELINE
    # ------------------------------------------

    if bucket_results:

        average_trades = sum(
            bucket["trades"]
            for bucket in bucket_results
        ) / len(bucket_results)

        average_quantity = sum(
            bucket["quantity"]
            for bucket in bucket_results
        ) / len(bucket_results)

        average_range = sum(
            bucket["range"]
            for bucket in bucket_results
        ) / len(bucket_results)

        print("\n")
        print("=" * 50)
        print("INJ BASELINE")
        print("=" * 50)

        print(
            f"5m Avg Trades:       "
            f"{average_trades:.2f}"
        )

        print(
            f"5m Avg Quantity:     "
            f"{average_quantity:.4f} INJ"
        )

        print(
            f"5m Avg Price Range:  "
            f"{average_range:.2f}%"
        )


if __name__ == "__main__":
    asyncio.run(main())