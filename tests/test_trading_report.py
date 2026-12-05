"""Chat-sized account lines for the owner."""

import unittest

from dsh_auto_trade.report import MAX_LINE, MAX_LINES, summary_lines

FULL = {"ok": True, "total_assets": "871740.84", "cash": "1337.18",
        "positions": [
            {"code": "002583", "name": "海能达", "quantity": "30400", "pnl_pct": "-6.490"},
            {"code": "002624", "name": "完美世界", "quantity": "25700", "pnl_pct": "2.130"},
            {"code": "688500", "name": "慧辰股份", "quantity": "12733", "pnl_pct": "-23.490"},
        ]}


class SummaryTests(unittest.TestCase):
    def test_all_lines_are_bounded(self):
        lines = summary_lines(FULL)
        self.assertLessEqual(len(lines), MAX_LINES)
        for line in lines:
            self.assertLessEqual(len(line), MAX_LINE)

    def test_positions_are_named_with_quantity_and_pnl(self):
        lines = summary_lines(FULL)
        joined = " / ".join(lines)
        self.assertIn("海能达", joined)
        self.assertIn("30400", joined)
        self.assertIn("-6.490", joined)

    def test_empty_position_says_so(self):
        lines = summary_lines({"ok": True, "total_assets": "100", "cash": "100", "positions": []})
        self.assertIn("空仓", " / ".join(lines))

    def test_unreadable_account_never_invents_numbers(self):
        lines = summary_lines({"ok": False})
        self.assertEqual(len(lines), 1)
        self.assertIn("读不到", lines[0])
        self.assertNotIn("总资产", lines[0])

    def test_many_positions_are_truncated_not_dumped(self):
        many = {"ok": True, "total_assets": "1", "cash": "1",
                "positions": [{"code": str(i), "name": "票%d" % i, "quantity": "100",
                               "pnl_pct": "0"} for i in range(20)]}
        self.assertLessEqual(len(summary_lines(many)), MAX_LINES)


if __name__ == "__main__":
    unittest.main()
