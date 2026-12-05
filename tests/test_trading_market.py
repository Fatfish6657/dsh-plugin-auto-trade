"""Universe filtering, indicators and candidate ranking."""

import unittest

from dsh_auto_trade import market


class UniverseTests(unittest.TestCase):
    def test_st_and_etf_are_excluded(self):
        self.assertFalse(market.is_individual_stock("600000", "ST浦发"))
        self.assertFalse(market.is_individual_stock("600000", "*ST某某"))
        self.assertFalse(market.is_individual_stock("600000", "某某退"))
        self.assertFalse(market.is_individual_stock("510300", "沪深300ETF"))
        self.assertFalse(market.is_individual_stock("159915", "创业板ETF"))
        self.assertFalse(market.is_individual_stock("512880", "证券ETF"))

    def test_single_names_pass(self):
        for code, name in (("600000", "浦发银行"), ("002624", "完美世界"),
                           ("300750", "宁德时代"), ("688500", "慧辰股份"),
                           ("000001", "平安银行")):
            self.assertTrue(market.is_individual_stock(code, name), code)

    def test_bad_codes_rejected(self):
        for code in ("60000", "6000000", "abcdef", ""):
            self.assertFalse(market.is_individual_stock(code, "某某"))

    def test_filter_universe_keeps_only_single_names(self):
        rows = [{"code": "600000", "name": "浦发银行"},
                {"code": "510300", "name": "沪深300ETF"},
                {"code": "600001", "name": "ST某某"},
                {"code": "002624", "name": "完美世界"}]
        self.assertEqual([row["code"] for row in market.filter_universe(rows)],
                         ["600000", "002624"])


class IndicatorTests(unittest.TestCase):
    def setUp(self):
        self.closes = [10 + i * 0.1 for i in range(30)]
        self.volumes = [1000 + i * 10 for i in range(30)]

    def test_summary_reports_trend_and_indicators(self):
        value = market.technical_summary(self.closes, self.volumes)
        self.assertTrue(value["ready"])
        self.assertEqual(value["trend"], "up")
        self.assertIsNotNone(value["ma5"])
        self.assertIsNotNone(value["rsi14"])
        self.assertIsNotNone(value["macd"])

    def test_short_series_is_not_ready_and_never_faked(self):
        value = market.technical_summary([10, 11], [100, 120])
        self.assertFalse(value["ready"])
        self.assertIsNone(value.get("ma20"))

    def test_rsi_bounds(self):
        rising = market.rsi([10 + i for i in range(20)])
        falling = market.rsi([30 - i for i in range(20)])
        self.assertAlmostEqual(rising, 100.0, places=3)
        self.assertLess(falling, 30)

    def test_volume_ratio_uses_previous_window(self):
        self.assertIsNone(market.volume_ratio([1, 2, 3]))
        self.assertGreater(market.volume_ratio([10] * 5 + [30]), 2.0)

    def test_insufficient_data_returns_none(self):
        self.assertIsNone(market.sma([1, 2], 5))
        self.assertIsNone(market.macd([1] * 10))


class RankingTests(unittest.TestCase):
    def test_ranks_by_momentum_and_volume_thin_out_overbought(self):
        rows = [
            {"code": "600000", "technical": {"chg_1d": 3.0, "vol_ratio": 2.0, "rsi14": 55}},
            {"code": "600001", "technical": {"chg_1d": 9.0, "vol_ratio": 3.0, "rsi14": 88}},
            {"code": "600002", "technical": {"chg_1d": 1.0, "vol_ratio": 1.0, "rsi14": 50}},
        ]
        ranked = market.rank_candidates(rows)
        self.assertEqual(ranked[0]["code"], "600000")
        self.assertNotIn("600001", [row["code"] for row in ranked])

    def test_rows_without_indicators_are_skipped(self):
        self.assertEqual(market.rank_candidates([{"code": "600000"}]), [])

    def test_limit_is_respected(self):
        rows = [{"code": "60000%d" % i, "technical": {"chg_1d": i, "vol_ratio": 1.5, "rsi14": 50}}
                for i in range(20)]
        self.assertEqual(len(market.rank_candidates(rows, limit=5)), 5)


if __name__ == "__main__":
    unittest.main()

class KlineTests(unittest.TestCase):
    def _bars(self):
        return [
            {"date": "2026-10-26", "open": 10.0, "high": 10.4, "low": 9.9, "close": 10.2, "volume": 100},
            {"date": "2026-10-27", "open": 10.2, "high": 10.6, "low": 10.1, "close": 10.5, "volume": 120},
            {"date": "2026-10-28", "open": 10.5, "high": 10.7, "low": 10.0, "close": 10.1, "volume": 90},
            {"date": "2026-10-29", "open": 10.1, "high": 10.3, "low": 9.8, "close": 9.9, "volume": 130},
            {"date": "2026-10-30", "open": 9.9, "high": 10.0, "low": 9.5, "close": 9.6, "volume": 200},
        ]

    def test_week_bar_aggregates_ohlc(self):
        value = market.kline_summary(self._bars())
        week = value["week"]
        self.assertEqual(week["open"], 10.0)
        self.assertEqual(week["high"], 10.7)
        self.assertEqual(week["low"], 9.5)
        self.assertEqual(week["close"], 9.6)
        self.assertEqual(week["days"], 5)
        self.assertAlmostEqual(week["change_pct"], -4.0, places=2)

    def test_days_are_bounded_and_ordered(self):
        value = market.kline_summary(self._bars(), n=3)
        self.assertEqual(len(value["days"]), 3)
        self.assertEqual(value["days"][-1]["date"], "2026-10-30")

    def test_empty_input_stays_empty(self):
        self.assertEqual(market.kline_summary([]), {"days": [], "week": None})

class SanitizeTests(unittest.TestCase):
    def test_limit_up_range_is_kept(self):
        bars = [
            {"date": "2026-10-22", "open": 36.3, "high": 40.88, "low": 35.0, "close": 39.3},
            {"date": "2026-10-23", "open": 37.85, "high": 47.0, "low": 36.31, "close": 43.0},
        ]
        clean, dropped = market.sanitize_bars(bars)
        self.assertEqual(len(clean), 2)
        self.assertEqual(dropped, [])

    def test_impossible_close_jump_is_dropped(self):
        bars = [
            {"date": "2026-10-29", "open": 32.0, "high": 33.0, "low": 31.8, "close": 32.85},
            {"date": "2026-10-30", "open": 32.9, "high": 60.0, "low": 32.0, "close": 60.0},
        ]
        clean, dropped = market.sanitize_bars(bars)
        self.assertEqual(len(clean), 1)
        self.assertTrue(dropped[0]["reason"].startswith("move_"))
        self.assertIn("move_82", dropped[0]["reason"])

    def test_missing_ohlc_is_dropped(self):
        clean, dropped = market.sanitize_bars([{"close": 10}])
        self.assertEqual(clean, [])
        self.assertEqual(dropped[0]["reason"], "ohlc_missing")

    def test_zero_low_is_dropped(self):
        clean, dropped = market.sanitize_bars([{"high": 10, "low": 0, "close": 5}])
        self.assertEqual(dropped[0]["reason"], "ohlc_not_positive")

