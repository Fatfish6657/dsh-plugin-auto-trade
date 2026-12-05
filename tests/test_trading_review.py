"""Daily review composition."""

import unittest

from dsh_auto_trade import review

INDUSTRY = {"overview": {"boards": 83, "up": 11, "down": 72, "avg": -2.72},
            "strong": [{"name": "半导体", "change_pct": 3.2}],
            "weak": [{"name": "地产", "change_pct": -2.8}]}
CONCEPT = {"overview": {"boards": 175, "up": 17, "down": 158, "avg": -2.4},
           "strong": [{"name": "白酒概念", "change_pct": 3.64}],
           "weak": [{"name": "HIT电池", "change_pct": -7.72}]}
POSITIONS = [{"code": "002624", "name": "完美世界",
              "technical": {"chg_1d": -2.36, "trend": "up", "rsi14": 48.3, "vol_ratio": 1.45}}]
ACCOUNT = {"total_assets": "871740.84", "cash": "1337.18"}


class OverviewTests(unittest.TestCase):
    def test_missing_review_is_explicit(self):
        self.assertIn("未取到", review.overview_line(None, "行业"))

    def test_overview_line_has_counts(self):
        line = review.overview_line(INDUSTRY, "行业")
        self.assertIn("83", line)
        self.assertIn("-2.72", line)


class ComposeTests(unittest.TestCase):
    def test_every_line_is_bounded(self):
        value = review.compose(account=ACCOUNT, industry=INDUSTRY, concept=CONCEPT,
                               positions=POSITIONS, at="2026-10-30")
        self.assertTrue(value["lines"])
        for line in value["lines"]:
            self.assertLessEqual(len(line), review.MAX_LINE)

    def test_positions_and_boards_appear(self):
        text = review.compose(account=ACCOUNT, industry=INDUSTRY, concept=CONCEPT,
                              positions=POSITIONS)["markdown"]
        self.assertIn("完美世界", text)
        self.assertIn("半导体", text)
        self.assertIn("HIT电池", text)
        self.assertIn("871740.84", text)

    def test_empty_positions_says_so(self):
        text = review.compose(account=ACCOUNT, industry=INDUSTRY, concept=CONCEPT,
                              positions=[])["markdown"]
        self.assertIn("空仓", text)


class VerdictTests(unittest.TestCase):
    def test_breadth_drives_stance(self):
        self.assertEqual(review.verdict(INDUSTRY, CONCEPT), "普跌，防御为主")
        broad = {"overview": {"boards": 100, "up": 70, "down": 30, "avg": 1.2}}
        self.assertEqual(review.verdict(broad, broad), "普涨，可跟随强势")
        mixed = {"overview": {"boards": 100, "up": 45, "down": 55, "avg": 0.1}}
        self.assertEqual(review.verdict(mixed, None), "分化，看概念不看成指")

    def test_no_data_is_not_a_prediction(self):
        self.assertEqual(review.verdict(None, None), "数据不足，不判断")


if __name__ == "__main__":
    unittest.main()
