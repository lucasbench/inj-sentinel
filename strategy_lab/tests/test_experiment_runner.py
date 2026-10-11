import sys
import unittest
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "strategy_lab" / "research"))

from experiment_runner import evaluate


class ExperimentRunnerTests(unittest.TestCase):

    def test_net_pnl_with_costs(self):
        trades = [
            {"pnl_amount": "10", "position_notional": "1000"},
            {"pnl_amount": "-5", "position_notional": "1000"}
        ]

        result = evaluate(trades, cost_bps=5)

        self.assertEqual(result["trades"], 2)
        self.assertEqual(result["win_rate_pct"], 50.0)
        self.assertEqual(result["gross_pnl"], 5.0)
        self.assertAlmostEqual(result["estimated_net_pnl"], 3.0)
        self.assertAlmostEqual(result["estimated_net_per_trade"], 1.5)

    def test_empty_trades(self):
        result = evaluate([], cost_bps=5)

        self.assertEqual(result["trades"], 0)
        self.assertIsNone(result["win_rate_pct"])
        self.assertEqual(result["estimated_net_pnl"], 0.0)

    def test_zero_costs(self):
        trades = [
            {"pnl_amount": "7.5", "position_notional": "500"}
        ]

        result = evaluate(trades, cost_bps=0)

        self.assertAlmostEqual(result["gross_pnl"], 7.5)
        self.assertAlmostEqual(result["estimated_net_pnl"], 7.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
