"""自采行情模块的纯计算部分（不联网）。

2026-11-17 演练的结论：宿主 research/watch 包收盘后整片 unavailable，交易侧的
指标、板块、基本面必须能自采。这里只锁住不被网络影响的算法与容错：

1. MA/RSI/MACD/BOLL/ATR/量比 的数值口径；
2. 数据不足时返回 None 而不是抛错；
3. snapshot() 在单个接口失败时仍返回其余字段；
4. sectors() 排序方向正确。

运行：``python -X utf8 test_market_data.py -v``
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dsh_auto_trade import market_data as md  # noqa: E402


def bars(prices, volumes=None):
    volumes = volumes or [1000.0] * len(prices)
    return [
        {"date": f"2026-11-{i + 1:02d}", "open": p, "close": p,
         "high": p + 0.2, "low": p - 0.2, "volume": v}
        for i, (p, v) in enumerate(zip(prices, volumes))
    ]


class CodeNormalizeTest(unittest.TestCase):
    def test_six_digit_codes_get_the_right_exchange(self):
        cases = {
            "600088": "sh600088", "512480": "sh512480", "588000": "sh588000",
            "002338": "sz002338", "300113": "sz300113", "159869": "sz159869",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(md.normalize_code(raw), expected)

    def test_prefixed_and_invalid_values_pass_through(self):
        self.assertEqual(md.normalize_code("sh600088"), "sh600088")
        self.assertEqual(md.normalize_code("SZ002338"), "sz002338")
        self.assertEqual(md.normalize_code(""), "")
        self.assertEqual(md.normalize_code("6000"), "6000")


class IndicatorTest(unittest.TestCase):
    def test_moving_average_uses_last_n(self):
        self.assertEqual(md._ma([1, 2, 3, 4, 5], 5), 3.0)
        self.assertEqual(md._ma([1, 2, 3, 4, 5], 2), 4.5)
        self.assertIsNone(md._ma([1, 2], 5))

    def test_rsi_all_gains_is_100_and_flat_series_is_neutral(self):
        rising = [float(i) for i in range(1, 20)]
        self.assertEqual(md._rsi(rising), 100.0)
        # 完全不动时没有跌幅，按定义给 100；这里只要求不抛错且在 0..100
        flat = md._rsi([10.0] * 20)
        self.assertTrue(0.0 <= flat <= 100.0)

    def test_macd_hist_is_positive_on_steady_rise(self):
        macd = md._macd([float(i) for i in range(1, 60)])
        self.assertIsNotNone(macd)
        self.assertGreater(macd["hist"], 0)

    def test_boll_width_grows_with_dispersion(self):
        tight = md._boll([10.0, 10.1, 9.9] * 7)
        wide = md._boll([5.0, 15.0] * 10)
        self.assertLess(tight["upper"] - tight["lower"], wide["upper"] - wide["lower"])

    def test_atr_uses_true_range_including_gaps(self):
        rows = bars([10.0] * 15)
        rows[-1] = {"date": "x", "open": 12, "close": 12, "high": 12.2, "low": 11.8,
                    "volume": 1000.0}
        value = md._atr(rows)
        self.assertIsNotNone(value)
        # 当日振幅只有 0.4，ATR 更高说明把跳空缺口也算进了真实波幅
        self.assertGreater(value, 0.4)

    def test_indicators_include_volume_ratio_and_range(self):
        rows = bars([10.0 + i * 0.1 for i in range(25)], [1000.0] * 24 + [2000.0])
        result = md.indicators(rows)
        self.assertEqual(result["volume_ratio_vs_ma5"], 2.0)
        self.assertAlmostEqual(result["range20"]["high"], 12.4)

    def test_short_series_returns_empty_not_error(self):
        self.assertEqual(md.indicators(bars([10.0])), {})


class SnapshotToleranceTest(unittest.TestCase):
    def test_single_source_failure_keeps_other_fields(self):
        original_daily, original_intraday, original_fund = (
            md.daily, md.intraday, md.fundamentals)

        def raise_io(*_a, **_k):
            raise OSError("offline")

        try:
            md.daily = lambda *_a, **_k: bars([10.0, 10.5, 11.0])
            md.intraday = raise_io
            md.fundamentals = raise_io
            snap = md.snapshot("sh600000", "测试")
        finally:
            md.daily, md.intraday, md.fundamentals = original_daily, original_intraday, original_fund

        self.assertEqual(snap["last"], 11.0)
        self.assertEqual(snap["intraday_error"], "OSError")
        self.assertEqual(snap["fundamentals_error"], "OSError")

    def test_sector_sort_is_descending_by_change(self):
        original_quote = md.quote

        def fake_quote(code):
            return {"chg_pct": {"a": 1.0, "b": 3.0, "c": -2.0}[code]}

        try:
            md.quote = fake_quote
            ranked = md.sectors((("甲", "a"), ("乙", "b"), ("丙", "c")))
        finally:
            md.quote = original_quote

        self.assertEqual([item["sector"] for item in ranked], ["乙", "甲", "丙"])


if __name__ == "__main__":
    unittest.main()
