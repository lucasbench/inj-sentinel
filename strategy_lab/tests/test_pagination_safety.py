import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "strategy_lab" / "collectors"))

from normalize_executions import normalize

SAMPLE = ROOT / "strategy_lab" / "data" / "inj_trades_sample.json"


@unittest.skipUnless(
    SAMPLE.exists(),
    "needs strategy_lab/data/inj_trades_sample.json (local data, not in git)")
class PaginationSafetyTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        payload = json.loads(SAMPLE.read_text(encoding="utf-8"))
        cls.trades = [r["raw_trade"] for r in payload["records"]]

    def test_baseline_reconciliation(self):
        executions, summary, volumes = normalize(self.trades)

        self.assertEqual(summary["REGULAR_MATCHED"], 26)
        self.assertEqual(summary["PAIRED_TAKER"], 20)
        self.assertEqual(summary["SYNTHETIC"], 1)
        self.assertEqual(summary["UNRESOLVED"], 0)
        self.assertEqual(volumes["REGULAR_MATCHED"], Decimal("10.12"))

    def test_duplicate_page_overlap(self):
        baseline, base_summary, base_volumes = normalize(self.trades)

        # Simulate overlapping API pages containing identical trade IDs.
        overlapping = deepcopy(self.trades) + deepcopy(self.trades[:25])

        actual, summary, volumes = normalize(overlapping)

        self.assertEqual(summary, base_summary)
        self.assertEqual(dict(volumes), dict(base_volumes))
        self.assertEqual(len(actual), len(baseline))

    def test_split_group_reassembles(self):
        # Select one complete regular maker/taker group.
        groups = {}

        for trade in self.trades:
            prefix = trade["tradeId"].rsplit("_", 1)[0]
            groups.setdefault(prefix, []).append(trade)

        group = next(
            records for records in groups.values()
            if len(records) == 2
            and {r["executionSide"] for r in records} == {"maker", "taker"}
            and all(r["tradeExecutionType"] != "synthetic" for r in records)
        )

        # Simulate two pages that split the group.
        page_one = [deepcopy(group[0])]
        page_two = [deepcopy(group[1])]

        _, partial_summary, _ = normalize(page_one)
        self.assertEqual(partial_summary["UNRESOLVED"], 1)

        _, combined_summary, combined_volumes = normalize(page_one + page_two)

        self.assertEqual(combined_summary["REGULAR_MATCHED"], 1)
        self.assertEqual(combined_summary["UNRESOLVED"], 0)

        expected = Decimal(group[0]["positionDelta"]["executionQuantity"])
        self.assertEqual(combined_volumes["REGULAR_MATCHED"], expected)

    def test_incomplete_group_quarantined(self):
        maker = next(
            deepcopy(t) for t in self.trades
            if t["executionSide"] == "maker"
            and t["tradeExecutionType"] != "synthetic"
        )

        executions, summary, volumes = normalize([maker])

        self.assertEqual(summary["UNRESOLVED"], 1)
        self.assertEqual(len(executions), 0)
        self.assertEqual(volumes["REGULAR_MATCHED"], Decimal("0"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
