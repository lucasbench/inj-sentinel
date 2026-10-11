import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SNAPSHOT = Path(
    "strategy_lab/research_snapshots/"
    "trades_full_history_20261010T183233Z.csv"
)

THRESHOLDS = (0, 60, 70, 80, 90, 100)
COST_BPS_PER_SIDE = 5


def load_snapshot():
    with SNAPSHOT.open("rb") as file:
        checksum = hashlib.sha256(file.read()).hexdigest()

    with SNAPSHOT.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))

    closed = sorted(
        [
            row for row in rows
            if row["status"] == "CLOSED"
            and row["pnl_amount"].strip()
        ],
        key=lambda row: (
            int(row["opened_at"]),
            int(row["id"])
        )
    )

    return rows, closed, checksum


def evaluate(trades, cost_bps):
    count = len(trades)

    if not count:
        return {
            "trades": 0,
            "win_rate_pct": None,
            "gross_pnl": 0.0,
            "estimated_net_pnl": 0.0,
            "estimated_net_per_trade": None
        }

    wins = sum(float(t["pnl_amount"]) > 0 for t in trades)
    gross = sum(float(t["pnl_amount"]) for t in trades)
    notional = sum(float(t["position_notional"]) for t in trades)

    cost = notional * 2 * cost_bps / 10000
    net = gross - cost

    return {
        "trades": count,
        "win_rate_pct": round(100 * wins / count, 2),
        "gross_pnl": round(gross, 4),
        "estimated_net_pnl": round(net, 4),
        "estimated_net_per_trade": round(net / count, 4)
    }


def main():
    rows, closed, checksum = load_snapshot()

    midpoint = len(closed) // 2
    training = closed[:midpoint]

    results = []

    for direction in ("LONG", "SHORT"):
        for threshold in THRESHOLDS:
            selected = [
                trade for trade in training
                if trade["direction"] == direction
                and float(trade["alert_anomaly_score"]) >= threshold
            ]

            results.append({
                "direction": direction,
                "min_anomaly_score": threshold,
                **evaluate(selected, COST_BPS_PER_SIDE)
            })

    report = {
        "experiment": "anomaly_score_filter_v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot": str(SNAPSHOT),
        "snapshot_sha256": checksum,
        "total_snapshot_trades": len(rows),
        "closed_snapshot_trades": len(closed),
        "training_trades": len(training),
        "evaluation_trades_not_used": len(closed) - len(training),
        "cost_bps_per_side": COST_BPS_PER_SIDE,
        "cost_model": "equal entry and exit notional",
        "validation_status": "EXPLORATORY_ONLY",
        "results": results
    }

    print("SENTINEL STRATEGY LAB — EXPERIMENT RUNNER V1")
    print("=" * 60)
    print("Snapshot SHA256:", checksum)
    print("Training trades:", len(training))
    print("Cost per side:", COST_BPS_PER_SIDE, "bps")
    print()

    for result in results:
        print(
            f"{result['direction']:<6} "
            f"score>={result['min_anomaly_score']:<3} "
            f"trades={result['trades']:<4} "
            f"net=${result['estimated_net_pnl']:+.2f}"
        )

    print()
    print("Research only — no production changes")
    print("No threshold selected or deployed")


if __name__ == "__main__":
    main()
