"""离线单测：脱敏后的账户 Pin 校验、v2 盯盘简报与快扫模式。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dsh_auto_trade import pin, trade_brief


class SanitizedPinTests(unittest.TestCase):
    def test_verify_reads_markers_from_config_only(self):
        cfg = {
            "pinned": True,
            "marker": "10000000001",
            "markers": ["10000000001", "A100000001"],
            "masked_prefix": "1000",
            "expected_positions": ["588000"],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "account-target.local.json"
            p.write_text(json.dumps(cfg), encoding="utf-8")
            loaded = pin.load(p)
        self.assertIsNotNone(loaded)
        self.assertTrue(pin.verify(loaded, "股东账户 10000000001")["ok"])
        self.assertFalse(pin.verify(loaded, "无关账户 99999999999")["ok"])
        self.assertTrue(pin.verify_fast(loaded, "账号 1000***")["ok"])
        self.assertTrue(pin.verify_strict(loaded, "10000000001 持仓 588000")["ok"])
        self.assertFalse(pin.verify_strict(loaded, "10000000001 空仓")["ok"])


class TradeBriefTests(unittest.TestCase):
    def test_fast_scan_etf_precision_and_chase_caps(self):
        fake_tech = {
            "daily": {
                "588000": {"ma": {"ma5": 1.432, "ma20": 1.385}, "hi20": 1.505, "rsi14": 62.0, "macd": {"cross": "golden", "hist": 0.015}, "last_bar": "2026-12-01"},
                "688981": {"ma": {"ma5": 120.0, "ma20": 112.0}, "hi20": 130.0, "rsi14": 68.0, "macd": {"cross": "golden", "hist": 1.2}, "last_bar": "2026-12-01"},
                "601728": {"ma": {"ma5": 7.0, "ma20": 6.8}, "hi20": 7.5, "rsi14": 60.0, "macd": {"cross": "golden", "hist": 0.05}, "last_bar": "2026-12-01"},
            },
            "intraday_5min": {
                "588000": {"last_bar": "14:55", "last_12_up_bars": 8, "last_12_bars": 11},
                "688981": {"last_bar": "14:55", "last_12_up_bars": 8, "last_12_bars": 11},
                "601728": {"last_bar": "14:55", "last_12_up_bars": 7, "last_12_bars": 11},
            },
        }
        fake_q = {
            "588000": {"name": "科创50ETF", "price": 1.456, "prev": 1.420, "pct": 2.54, "high": 1.470, "low": 1.418, "vr": 1.9},
            "688981": {"name": "中芯国际", "price": 131.0, "prev": 120.0, "pct": 9.17, "high": 132.0, "low": 121.0, "vr": 2.0},
            "601728": {"name": "示例主板", "price": 7.56, "prev": 7.00, "pct": 8.00, "high": 7.60, "low": 7.05, "vr": 2.0},
        }
        with (
            mock.patch.object(trade_brief, "_cached_breadth", return_value=None),
            mock.patch.object(trade_brief, "fast_sector_proxy", return_value=([{"name": "半导体", "code": "512480", "pct": 2.1}], 11, 4)),
            mock.patch.object(trade_brief, "fast_technical", return_value=fake_tech),
            mock.patch.object(trade_brief, "tencent_quotes", return_value=fake_q),
        ):
            rep = trade_brief.build(["588000", "688981", "601728"], fast=True)
        self.assertEqual(rep["mode"], "fast")
        self.assertEqual(rep["gates"]["G1_verdict"]["mode"], "FULL_ATTACK")
        by_code = {c["code"]: c for c in rep["candidates"]}
        self.assertEqual(by_code["588000"]["ma5"], 1.432)
        self.assertEqual(by_code["688981"]["verdict"], "STRONG_BUY")
        self.assertEqual(by_code["601728"]["verdict"], "BLOCK")
        text = trade_brief.render(rep)
        self.assertIn("FAST 快扫", text)
        self.assertIn("MA5 1.432", text)


if __name__ == "__main__":
    unittest.main()
