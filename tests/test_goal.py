import unittest
from examples.goal import goal, savings


class SavingsTest(unittest.TestCase):
    def test_recorded_month_is_not_counted_twice(self):
        g = goal()
        self.assertEqual(g["end"], "2027-02-28")
        self.assertEqual(savings.need(g, "2026-12"), (60000, 2, 30000))

    def test_rounds_up_to_fen(self):
        g = goal()
        g["target"] += 1
        self.assertEqual(savings.need(g, "2027-01"), (60001, 2, 30001))

    def test_withdrawal_cannot_overdraw(self):
        g = goal()
        g["savings_plan"]["values"]["2026-12"] = -46000
        g["saved"] = -1000
        with self.assertRaises(ValueError):
            savings.validate(g)
