import unittest
from decimal import Decimal


class TestOrderEncoding(unittest.TestCase):
    def test_simulated_order_accounting(self):
        intended_quantity = Decimal("1.1")
        price = Decimal("1")
        fee_rate = Decimal("0.0005")
        encoded_quantity = Decimal("1100000000000000000")
        simulated_debit = Decimal("1.10055")

        self.assertEqual(
            encoded_quantity,
            intended_quantity * Decimal("1e18"),
        )
        self.assertEqual(
            intended_quantity * price * (1 + fee_rate),
            simulated_debit,
        )


if __name__ == "__main__":
    unittest.main()
