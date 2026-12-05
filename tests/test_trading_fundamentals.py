"""Fundamentals and news parsing (fixtures only, no network)."""

import pandas as pd
import unittest

from dsh_auto_trade import fundamentals, news


class FundamentalsTests(unittest.TestCase):
    def _df(self):
        return pd.DataFrame({
            "选项": ["盈利", "盈利", "财务风险"],
            "指标": ["营业总收入", "净利润", "资产负债率"],
            "20260930": ["1,234.5", "88.8", "45.6"],
            "20260630": ["600.1", "40.2", "44.0"],
        })

    def test_latest_period_and_values(self):
        value = fundamentals.parse(self._df())
        self.assertEqual(value["period"], "20260930")
        self.assertEqual(value["values"]["revenue"]["series"][0]["value"], 1234.5)
        self.assertEqual(value["values"]["net_profit"]["series"][0]["value"], 88.8)

    def test_missing_indicator_is_absent_not_zero(self):
        value = fundamentals.parse(self._df())
        self.assertNotIn("roe", value["values"])

    def test_summary_line_marks_missing(self):
        line = fundamentals.summary_line(fundamentals.parse(self._df()))
        self.assertIn("20260930", line)
        self.assertIn("ROE —", line)

    def test_empty_dataframe(self):
        self.assertEqual(fundamentals.parse(pd.DataFrame({"指标": []})), {"period": None, "values": {}})


class NewsTests(unittest.TestCase):
    def _df(self):
        return pd.DataFrame({
            "标题": ["某公司业绩预增 50%", "今日天气晴", "688500 获大额订单"],
            "内容": ["", "", ""],
            "发布日期": ["2026-10-30"] * 3,
            "发布时间": ["15:00"] * 3,
        })

    def test_parse_bounds_and_hits(self):
        items = news.parse(self._df())
        self.assertEqual(len(items), 3)
        self.assertTrue(items[0]["hits"])

    def test_filter_for_holdings(self):
        items = news.parse(self._df())
        picked = news.filter_for(items, ["688500"], ["完美世界"])
        self.assertEqual(len(picked), 1)
        self.assertIn("688500", picked[0]["title"])

    def test_empty_news_is_empty_not_error(self):
        self.assertEqual(news.parse(pd.DataFrame({"标题": []})), [])
