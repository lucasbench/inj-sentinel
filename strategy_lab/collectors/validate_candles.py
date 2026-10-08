import json
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "inj_trades_sample.json"
PRICE_SCALE = Decimal("1000000")
FIVE_MIN_MS = 300000


def main():
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    trades = [record["raw_trade"] for record in payload["records"]]

    groups = defaultdict(list)

    for trade in trades:
        prefix = str(trade["tradeId"]).rsplit("_", 1)[0]
        groups[prefix].append(trade)

    accepted = []
    rejected = []

    for prefix, group in groups.items():
        makers = [t for t in group if t.get("executionSide") == "maker"]
        takers = [t for t in group if t.get("executionSide") == "taker"]

        maker_qty = sum(
            (Decimal(t["positionDelta"]["executionQuantity"]) for t in makers),
            Decimal("0")
        )

        taker_qty = sum(
            (Decimal(t["positionDelta"]["executionQuantity"]) for t in takers),
            Decimal("0")
        )

        if not makers or not takers or maker_qty != taker_qty:
            rejected.append((prefix, str(maker_qty), str(taker_qty)))
            continue

        for trade in makers:
            delta = trade["positionDelta"]

            accepted.append({
                "timestamp_ms": int(trade["executedAt"]),
                "price": Decimal(delta["executionPrice"]) / PRICE_SCALE,
                "quantity": Decimal(delta["executionQuantity"]),
                "trade_id": trade["tradeId"],
            })

    accepted.sort(key=lambda x: (x["timestamp_ms"], x["trade_id"]))

    candles = defaultdict(list)

    for trade in accepted:
        bucket = (trade["timestamp_ms"] // FIVE_MIN_MS) * FIVE_MIN_MS
        candles[bucket].append(trade)

    print("=" * 75)
    print("STEP #40 - FIRST VALIDATED FIVE-MINUTE CANDLES")
    print("=" * 75)

    print("Raw records:", len(trades))
    print("Execution groups:", len(groups))
    print("Accepted maker fills:", len(accepted))
    print("Rejected groups:", len(rejected))

    print("\nPROVISIONAL CANDLES:")

    for bucket, fills in sorted(candles.items()):
        prices = [fill["price"] for fill in fills]
        volume = sum((fill["quantity"] for fill in fills), Decimal("0"))

        timestamp = datetime.fromtimestamp(
            bucket / 1000, tz=timezone.utc
        ).isoformat()

        print(
            timestamp,
            "O:", prices[0],
            "H:", max(prices),
            "L:", min(prices),
            "C:", prices[-1],
            "V:", volume,
            "Fills:", len(fills)
        )

    print("\nREJECTED GROUPS (FIRST 10):")

    for item in rejected[:10]:
        print(item)

    print("\nVALIDATION COMPLETE - NO FILES MODIFIED")


if __name__ == "__main__":
    main()
