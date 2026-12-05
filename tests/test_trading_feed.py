"""Feed: provider fallback, caching, symbol mapping."""

import json
import sys
import tempfile
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dsh_auto_trade import feed, research, schedule
from dsh_auto_trade.feed import Feed, provider_symbol

BARS = [{"date": "2026-10-29", "open": 10.1, "close": 10.15, "high": 10.3, "low": 10.1, "volume": 100},
        {"date": "2026-10-30", "open": 10.0, "close": 9.91, "high": 10.3, "low": 9.9, "volume": 200}]


class SymbolTests(unittest.TestCase):
    def test_prefixes(self):
        self.assertEqual(provider_symbol("600000"), "sh600000")
        self.assertEqual(provider_symbol("688981"), "sh688981")
        self.assertEqual(provider_symbol("002624"), "sz002624")
        self.assertEqual(provider_symbol("300750"), "sz300750")
        self.assertEqual(provider_symbol("835185"), "bj835185")
        self.assertEqual(provider_symbol("430047"), "bj430047")
        self.assertEqual(provider_symbol("920002"), "bj920002")
        self.assertEqual(provider_symbol("900901"), "sh900901")

    def test_invalid_codes(self):
        for code in ("", "60000", "abcdef", "700000"):
            with self.assertRaises(ValueError):
                provider_symbol(code)


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.cache = Path(self.folder.name) / "cache"

    def _feed(self, providers, now=1793400000):
        return Feed(self.cache, clock=lambda: now, providers=providers)

    def test_falls_back_to_second_provider(self):
        calls = []

        def broken(code, start, end):
            calls.append("broken")
            raise RuntimeError("throttled")

        def good(code, start, end):
            calls.append("good")
            return BARS

        feed = self._feed((("broken", broken), ("good", good)))
        bars = feed.history("002624")
        self.assertEqual(len(bars), 2)
        self.assertEqual(calls, ["broken", "good"])
        self.assertEqual(feed.last_provider, "good")

    def test_cache_prevents_second_call(self):
        calls = []

        def good(code, start, end):
            calls.append(1)
            return BARS

        feed = self._feed((("good", good),))
        feed.history("002624")
        feed.history("002624")
        self.assertEqual(len(calls), 1)
        self.assertEqual(feed.last_provider, "cache")

    def test_refresh_bypasses_cache(self):
        calls = []

        def good(code, start, end):
            calls.append(1)
            return BARS

        feed = self._feed((("good", good),))
        feed.history("002624")
        feed.history("002624", refresh=True)
        self.assertEqual(len(calls), 2)

    def test_all_providers_failing_is_explicit(self):
        def broken(code, start, end):
            raise RuntimeError("down")

        feed = self._feed((("a", broken), ("b", broken)))
        with self.assertRaises(ValueError) as ctx:
            feed.history("002624")
        self.assertIn("market_data_unavailable", str(ctx.exception))

    def test_broken_cache_file_is_ignored(self):
        self.cache.mkdir(parents=True, exist_ok=True)
        (self.cache / "002624.json").write_text("{not json", encoding="utf-8")

        def good(code, start, end):
            return BARS

        self.assertEqual(len(self._feed((("good", good),)).history("002624")), 2)

        def empty(code, start, end):
            return []

        with self.assertRaises(ValueError):
            self._feed((("empty", empty),)).history("002624", refresh=True)

    def test_sina_minute_volume_uses_lots_and_ignores_unfinished_candles(self):
        now = datetime(2026, 10, 30, 9, 46, tzinfo=schedule.EXCHANGE).timestamp()
        bar = {"open": "10", "high": "11", "low": "9", "close": "10", "volume": "123450"}
        sina = Mock(return_value=SimpleNamespace(to_dict=lambda _: [
            {**bar, "day": "2026-10-29 15:00:00"},
            {**bar, "day": "2026-10-30 09:45:00"},
            {**bar, "day": "2026-10-30 09:50:00"},
        ]))
        eastmoney = Mock()
        module = SimpleNamespace(stock_zh_a_minute=sina, stock_zh_a_hist_min_em=eastmoney)
        with patch.dict(sys.modules, akshare=module):
            result = research._intraday(Feed(self.cache), "600000", now)
        self.assertEqual(result["source"], "sina_5min_unadjusted")
        self.assertEqual(result["as_of"], "2026-10-30 09:45:00")
        self.assertEqual(result["last_bar"]["volume"], 1234.5)
        sina.assert_called_once_with(symbol="sh600000", period="5", adjust="")
        eastmoney.assert_not_called()

    def test_independent_minute_source_is_used_when_primary_is_behind(self):
        now = datetime(2026, 10, 30, 12, 0, tzinfo=schedule.EXCHANGE).timestamp()
        old = {"open": 10, "high": 11, "low": 9, "close": 10, "volume": 123400, "day": "2026-10-30 11:25:00"}
        complete = {"开盘": 10, "最高": 11, "最低": 9, "收盘": 10, "成交量": 1234, "时间": "2026-10-30 11:30:00"}
        module = SimpleNamespace(
            stock_zh_a_minute=lambda **_: SimpleNamespace(to_dict=lambda _: [old]),
            stock_zh_a_hist_min_em=lambda **_: SimpleNamespace(to_dict=lambda _: [complete]),
        )
        with patch.dict(sys.modules, akshare=module):
            result = research._intraday(Feed(self.cache), "600000", now)
        self.assertEqual(result["source"], "eastmoney_5min_unadjusted")
        self.assertEqual(result["as_of"], "2026-10-30 11:30:00")
        self.assertEqual(result["last_bar"]["volume"], 1234)

    def test_five_levels_include_source_time_and_share_units(self):
        now = datetime(2026, 10, 30, 9, 46, tzinfo=schedule.EXCHANGE).timestamp()
        fields = ["example", "0", "0", "0", "0", "0", "9.9", "10.1", "0", "0"]
        for prices in ((9.9, 9.8, 9.7, 9.6, 9.5), (10.1, 10.2, 10.3, 10.4, 10.5)):
            for index, price in enumerate(prices):
                fields.extend((str(100 + index), str(price)))
        fields.extend(("2026-10-30", "09:45:50", "00"))
        body = ('var hq_str_sh600000="' + ",".join(fields) + '";\n').encode()
        with patch.object(feed, "urlopen", return_value=BytesIO(body)), patch.object(feed.time, "time", return_value=now):
            book = Feed(self.cache).order_book("600000")
        self.assertEqual(book["source"], "sina_5level")
        self.assertEqual(book["as_of"], "2026-10-30T09:45:50+08:00")
        self.assertEqual(book["volume_unit"], "shares")
        self.assertEqual(book["buy"][-1], {"level": 5, "price": 9.5, "volume": 104})
        self.assertEqual(book["sell"][-1]["price"], 10.5)
        with patch.object(feed, "urlopen", return_value=BytesIO(body)), patch.object(feed.time, "time", return_value=now + 180):
            with self.assertRaisesRegex(ValueError, "order_book_stale_source"):
                feed._sina_depth("sh600000")

    def test_wrong_symbol_in_depth_response_uses_fallback(self):
        bad = BytesIO(b'var hq_str_sh600001="mismatched";')
        prices = SimpleNamespace(to_dict=lambda: {"buy_1": 10.0, "buy_1_vol": 200})
        load = Mock(return_value=SimpleNamespace(set_index=lambda _: {"value": prices}))
        with patch.object(feed, "urlopen", return_value=bad), patch.dict(sys.modules, akshare=SimpleNamespace(stock_bid_ask_em=load)):
            book = Feed(self.cache).order_book("600000")
        self.assertEqual(book["source"], "eastmoney_5level")
        self.assertEqual(book["buy"], [{"level": 1, "price": 10.0, "volume": 200}])
        load.assert_called_once_with(symbol="600000")


if __name__ == "__main__":
    unittest.main()
