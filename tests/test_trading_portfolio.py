"""Allocation plans and the unattended shadow entry point, using synthetic quotes."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dsh_auto_trade import autopilot, brokers, portfolio
from dsh_auto_trade.schedule import is_open
from datetime import datetime, timezone, timedelta

NOW = 1793325600


def book():
    return {
        "cash": 45000, "cost_bps": 10, "universe": ["600000"],
        "positions": [{"code": "600000", "quantity": 5500, "sellable": 5500}],
        "quotes": [{"code": "600000", "bid": 10, "ask": 10, "at": NOW, "tradable": True}],
    }


class PortfolioTests(unittest.TestCase):
    def test_same_snapshot_yields_three_policy_outcomes(self):
        results = {name: portfolio.plan(book(), name, now=NOW) for name in portfolio.PROFILES}
        self.assertEqual([r["action"] for r in results.values()], ["sell", "hold", "buy"])
        self.assertEqual(results["defensive"]["quantity"], 500)
        self.assertEqual(results["growth"]["quantity"], 400)
        self.assertEqual(results["growth"]["estimated_cost"], "4.00")

    def test_locked_position_and_wide_spread_hold(self):
        fixture = book()
        fixture["positions"][0]["sellable"] = 0
        self.assertEqual(portfolio.plan(fixture, "defensive", now=NOW)["action"], "hold")
        fixture["quotes"][0]["ask"] = "10.10"
        self.assertEqual(portfolio.plan(fixture, "growth", now=NOW)["action"], "hold")

    def test_missing_future_and_duplicate_quotes_are_rejected(self):
        for changes in ({"quotes": []}, {"quotes": book()["quotes"] * 2},
                        {"quotes": [{**book()["quotes"][0], "at": NOW + 1}]},
                        {"quotes": [{**book()["quotes"][0], "at": NOW - 121}]},
                        {"cash": "NaN"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                portfolio.plan({**book(), **changes}, "balanced", now=NOW)

    def test_venue_time_is_fixed_and_missing_year_is_closed(self):
        cst = timezone(timedelta(hours=8))
        for stamp in (datetime(2026, 10, 5, 10, tzinfo=cst),
                      datetime(2026, 10, 30, 14, 57, tzinfo=cst),
                      datetime(2027, 1, 5, 10, tzinfo=cst)):
            self.assertFalse(is_open(stamp.timestamp()))


class HostShadowTests(unittest.TestCase):
    def test_opt_in_host_cycle_is_local_and_requires_same_account_and_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            settings = {"enabled": True, "strategy": "growth", "universe": ["600000"], "account": "sim-fixture"}
            mandate = {"enabled": True, "autonomous": True, "allow_write": True, "account": "sim-fixture"}
            (runtime / "trade-mandate.local.json").write_text(json.dumps(mandate), encoding="utf-8")
            (runtime / autopilot.SNAPSHOT_FILE).write_text(json.dumps(book()), encoding="utf-8")
            self.assertIsNone(autopilot.run_shadow(runtime, clock=lambda: NOW))
            (runtime / autopilot.POLICY_FILE).write_text(json.dumps({**settings, "enabled": False, "universe": []}), encoding="utf-8")
            self.assertIsNone(autopilot.run_shadow(runtime, clock=lambda: NOW))
            (runtime / autopilot.POLICY_FILE).write_text(json.dumps({**settings, "account": "other"}), encoding="utf-8")
            self.assertEqual(autopilot.run_shadow(runtime, clock=lambda: NOW)["reason"], "shadow_policy_account_mismatch")
            (runtime / autopilot.POLICY_FILE).write_text(json.dumps(settings), encoding="utf-8")
            with patch.object(brokers.PortBroker, "_req", side_effect=AssertionError("no live port call")) as sender:
                result = autopilot.run_shadow(runtime, clock=lambda: NOW)
                again = autopilot.run_shadow(runtime, clock=lambda: NOW)
            self.assertEqual(result["state"], "shadowed")
            self.assertEqual(again["reason"], "slot_already_claimed")
            sender.assert_not_called()
