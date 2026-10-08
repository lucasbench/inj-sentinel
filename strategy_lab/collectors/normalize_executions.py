import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "inj_trades_sample.json"
PRICE_SCALE = Decimal("1000000")


def normalize(trades):
    groups = defaultdict(list)
    seen = {}

    for trade in trades:
        trade_id = str(trade["tradeId"])

        if trade_id in seen:
            if seen[trade_id] != trade:
                raise ValueError(
                    f"Conflicting records for trade ID: {trade_id}"
                )
            continue

        seen[trade_id] = trade
        prefix = trade_id.rsplit("_", 1)[0]
        groups[prefix].append(trade)

    executions = []
    summary = Counter()
    volumes = defaultdict(lambda: Decimal("0"))

    for prefix, group in groups.items():
        makers = [t for t in group if t.get("executionSide") == "maker"]
        takers = [t for t in group if t.get("executionSide") == "taker"]
        types = {t.get("tradeExecutionType") for t in group}

        def qty(t):
            return Decimal(t["positionDelta"]["executionQuantity"])

        maker_qty = sum((qty(t) for t in makers), Decimal("0"))
        taker_qty = sum((qty(t) for t in takers), Decimal("0"))

        if (
            types == {"synthetic"}
            and makers and takers
            and maker_qty == taker_qty
        ):
            category = "SYNTHETIC"
            representative = makers

        elif (
            makers and takers
            and maker_qty == taker_qty
            and "synthetic" not in types
        ):
            category = "REGULAR_MATCHED"
            representative = makers

        elif len(group) == 2 and all(
            t.get("executionSide") == "taker" for t in group
        ):
            a, b = group
            da, db = a["positionDelta"], b["positionDelta"]

            valid = (
                a.get("executedAt") == b.get("executedAt")
                and da.get("executionPrice") == db.get("executionPrice")
                and qty(a) == qty(b)
                and {da.get("tradeDirection"), db.get("tradeDirection")}
                == {"buy", "sell"}
                and a.get("subaccountId") == b.get("subaccountId")
                and a.get("orderHash") != b.get("orderHash")
                and types == {"limitMatchNewOrder"}
            )

            category = "PAIRED_TAKER" if valid else "UNRESOLVED"
            representative = [a] if valid else []

        else:
            category = "UNRESOLVED"
            representative = []

        summary[category] += 1

        for trade in representative:
            delta = trade["positionDelta"]
            quantity = qty(trade)

            executions.append({
                "group_id": prefix,
                "trade_id": trade["tradeId"],
                "timestamp_ms": int(trade["executedAt"]),
                "price": Decimal(delta["executionPrice"]) / PRICE_SCALE,
                "quantity": quantity,
                "category": category,
            })

            volumes[category] += quantity

    executions.sort(
        key=lambda e: (e["timestamp_ms"], e["trade_id"])
    )

    return executions, summary, volumes


def main():
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    trades = [record["raw_trade"] for record in payload["records"]]

    executions, summary, volumes = normalize(trades)

    print("=" * 75)
    print("STEP #47 - EXECUTION NORMALIZER")
    print("=" * 75)

    for category in (
        "REGULAR_MATCHED",
        "PAIRED_TAKER",
        "SYNTHETIC",
        "UNRESOLVED",
    ):
        print(
            f"{category:18}",
            f"Groups: {summary[category]:3}",
            f"Candidate volume: {volumes[category]} INJ"
        )

    print("\nNormalized execution records:", len(executions))
    print("Total groups:", sum(summary.values()))

    print("\nSTANDARD CANDLE ELIGIBILITY:")
    print("REGULAR_MATCHED: eligible")
    print("PAIRED_TAKER: quarantined")
    print("SYNTHETIC: quarantined")
    print("UNRESOLVED: excluded")

    print("\nNORMALIZATION COMPLETE - READ ONLY")


if __name__ == "__main__":
    main()
