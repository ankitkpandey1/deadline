import unittest

from receipts import screen


class TestLegacyReceipt(unittest.TestCase):
    def test_total(self):
        self.assertEqual(screen([{"sku": "A", "quantity": 2}], {"A": 500}), "Paid: 1000 cents")
