import csv
from collections import Counter
from pathlib import Path

SNAPSHOT = Path(
    "strategy_lab/research_snapshots/"
    "trades_full_history_20261010T183233Z.csv"
)

def summarize(label, trades):
    wins = [t for t in trades if float(t["pnl_amount"]) > 0]
    profit = sum(
        float(t["pnl_amount"]) for t in trades
        if float(t["pnl_amount"]) > 0
    )
    loss = abs(sum(
        float(t["pnl_amount"]) for t in trades
        if float(t["pnl_amount"]) < 0
    ))

    print(f"\n{label}")
    print("-" * 48)
    print("Trades:", len(trades))
    if not trades:
        print("No closed trades")
        return

    print("Win rate:", f"{100 * len(wins) / len(trades):.1f}%")
    print("Gross P&L:", f"${profit - loss:+.2f}")
    print("Profit factor:", f"{profit / loss:.3f}" if loss else "N/A")

with SNAPSHOT.open(newline="", encoding="utf-8-sig") as file:
    rows = list(csv.DictReader(file))

closed = sorted(
    [
        row for row in rows
        if row["status"] == "CLOSED"
        and row["pnl_amount"].strip()
    ],
    key=lambda row: (int(row["opened_at"]), int(row["id"]))
)

mid = len(closed) // 2

print("SENTINEL — STRATEGY LAB V1 BASELINE")
print("=" * 55)
print("Snapshot:", SNAPSHOT.name)
print("Total trades:", len(rows))
print("Closed trades:", len(closed))
print("Open trades:", len(rows) - len(closed))

print("\nFEATURE COMPLETENESS")
for field in (
    "alert_anomaly_score",
    "alert_trade_ratio",
    "alert_notional_ratio",
    "alert_range_ratio",
    "alert_buy_pct",
    "alert_price_change_pct"
):
    missing = sum(not row[field].strip() for row in rows)
    print(f"{field}: {missing} missing")

print("\nEXECUTION EVIDENCE")
print(dict(Counter(row["execution_evidence_status"] for row in rows)))

summarize("ALL CLOSED TRADES", closed)

for period, group in (
    ("EARLIER", closed[:mid]),
    ("LATER", closed[mid:])
):
    summarize(f"{period} — ALL", group)

    for direction in ("LONG", "SHORT"):
        summarize(
            f"{period} — {direction}",
            [t for t in group if t["direction"] == direction]
        )

print("\nRESEARCH ONLY")
print("Frozen snapshot | No strategy or database changes")
