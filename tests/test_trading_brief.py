"""Per-stock brief composition."""

import unittest

from dsh_auto_trade import brief, market

BARS = [
    {"date": "2026-10-26", "open": 10.0, "high": 10.4, "low": 9.9, "close": 10.2, "volume": 100},
    {"date": "2026-10-27", "open": 10.2, "high": 10.6, "low": 10.1, "close": 10.5, "volume": 120},
    {"date": "2026-10-28", "open": 10.5, "high": 10.7, "low": 10.0, "close": 10.1, "volume": 90},
    {"date": "2026-10-29", "open": 10.1, "high": 10.3, "low": 9.8, "close": 9.9, "volume": 130},
    {"date": "2026-10-30", "open": 9.9, "high": 10.0, "low": 9.5, "close": 9.6, "volume": 200},
]
NEWS = [{"title": "002624 获大额订单", "date": "2026-10-30", "time": "15:00"},
        {"title": "无关新闻", "date": "2026-10-30", "time": "15:01"}]


class BriefTests(unittest.TestCase):
    def setUp(self):
        self._orig = brief.fundamentals.fetch
        brief.fundamentals.fetch = lambda code: {
            "period": "20260930",
            "values": {"revenue": {"series": [{"period": "20260930", "value": 1.0}]}},
        }

    def tearDown(self):
        brief.fundamentals.fetch = self._orig

    def test_brief_collects_all_sections(self):
        value = brief.brief_for("002624", "完美世界", bars=BARS, news_items=NEWS)
        self.assertEqual(value["code"], "002624")
        self.assertIn("20260930", value["fundamentals"]["line"])
        self.assertEqual(len(value["news"]), 1)
        self.assertTrue(value["kline"]["week"])

    def test_lines_are_bounded_and_factual(self):
        value = brief.brief_for("002624", "完美世界", bars=BARS, news_items=NEWS)
        out = brief.lines(value)
        self.assertLessEqual(len(out), 8)
        self.assertTrue(any("周收" in line for line in out))
        self.assertTrue(any("20260930" in line for line in out))

    def test_missing_fundamentals_is_reported_not_invented(self):
        brief.fundamentals.fetch = lambda code: (_ for _ in ()).throw(RuntimeError("down"))
        value = brief.brief_for("002624", "完美世界", bars=BARS)
        self.assertIsNone(value["fundamentals"]["line"])
        self.assertTrue(any("基本面不可用" in line for line in brief.lines(value)))

    def test_bad_bar_is_dropped_and_reported(self):
        bars = BARS + [{"date": "2026-10-31", "open": 9.6, "high": 14.0, "low": 9.5, "close": 13.9, "volume": 1}]
        value = brief.brief_for("002624", "完美世界", bars=bars)
        self.assertEqual(len(value["dropped_bars"]), 1)
        self.assertTrue(any("剔除异常K线" in line for line in brief.lines(value)))
