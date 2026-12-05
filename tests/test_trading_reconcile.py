"""Reconciliation against platform evidence."""

import tempfile
import unittest
from pathlib import Path

from dsh_auto_trade.reconcile import index_deals, index_orders, reconcile, snapshot
from dsh_auto_trade.store import IntentStore

ORDERS = {"orders": [
    {"委托号": "A100", "证券代码": "002583", "委托数量": "100", "买卖": "买入", "状态": "已成交"},
    {"委托号": "A200", "证券代码": "002624", "委托数量": "200", "买卖": "卖出", "状态": "已撤单"},
    {"委托号": "A300", "证券代码": "688500", "委托数量": "300", "买卖": "买入", "状态": "部分成交"},
]}
DEALS = {"deals": [
    {"委托号": "A100", "成交数量": "100", "成交编号": "D1"},
    {"委托号": "A300", "成交数量": "100", "成交编号": "D2"},
]}

ACCOUNT = {"ok": True, "data": {
    "account": {"总资产": "87", "可用余额": "13", "证券市值": "74"},
    "positions": [{"证券代码": "002583", "证券名称": "海能达", "证券余额": "100",
                   "成本价": "8", "市价": "7", "浮动盈亏": "-1", "盈亏比例(%)": "-1%"}]}}


class IndexTests(unittest.TestCase):
    def test_orders_index_by_id_and_key(self):
        by_id, by_key = index_orders(ORDERS)
        self.assertIn("A100", by_id)
        self.assertIn(("002583", "buy", 100), by_key)

    def test_deals_sum_per_order(self):
        totals = index_deals(DEALS)
        self.assertEqual(totals["A100"], 100)
        self.assertEqual(totals["A300"], 100)

    def test_malformed_payloads_are_empty_not_raising(self):
        self.assertEqual(index_orders(None), ({}, {}))
        self.assertEqual(index_deals("nope"), {})

    def test_snapshot_drops_account_numbers(self):
        value = snapshot(ACCOUNT)
        self.assertTrue(value["ok"])
        self.assertEqual(value["positions"][0]["code"], "002583")
        self.assertNotIn("股东账户", str(value))


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = IntentStore(Path(self.folder.name) / "intents.sqlite3")
        self.addCleanup(self.store.close)

    def _intent(self, intent_id, code, side, quantity, platform_id=None):
        self.store.create(intent_id=intent_id, account="sim", side=side,
                          stock_code=code, quantity=quantity)
        self.store.transition(intent_id, "validated")
        self.store.transition(intent_id, "submitted")
        if platform_id:
            self.store.transition(intent_id, "accepted", platform_order_id=platform_id)

    def test_full_fill_moves_to_filled(self):
        self._intent("i1", "002583", "buy", 100, "A100")
        report = reconcile(self.store, ORDERS, DEALS)
        self.assertEqual(report[0]["state"], "filled")

    def test_partial_fill_moves_to_partial(self):
        self._intent("i2", "688500", "buy", 300, "A300")
        reconcile(self.store, ORDERS, DEALS)
        self.assertEqual(self.store.get("i2")["state"], "partial")

    def test_cancelled_order_settles_as_cancelled(self):
        self._intent("i3", "002624", "sell", 200, "A200")
        reconcile(self.store, ORDERS, DEALS)
        self.assertEqual(self.store.get("i3")["state"], "cancelled")

    def test_unmatched_intent_stays_open_and_is_reported(self):
        self._intent("i4", "600000", "buy", 100)
        report = reconcile(self.store, ORDERS, DEALS)
        self.assertEqual(report[0]["match"], "none")
        self.assertEqual(self.store.get("i4")["state"], "submitted")

    def test_unknown_is_never_inferred_into_filled(self):
        self.store.create(intent_id="i5", account="sim", side="buy",
                          stock_code="002583", quantity=100)
        self.store.transition("i5", "validated")
        self.store.transition("i5", "submitted")
        self.store.transition("i5", "unknown")
        report = reconcile(self.store, ORDERS, DEALS)
        self.assertEqual(self.store.get("i5")["state"], "unknown")
        self.assertEqual(report[0]["match"], "none")


    def test_same_shape_is_never_a_reconciliation_key(self):
        self._intent("legacy-without-id", "002583", "buy", 100)
        self._intent("other-id", "002583", "buy", 100, "A900")
        report = reconcile(self.store, ORDERS, DEALS)
        self.assertEqual([row["match"] for row in report], ["none", "none"])

    def test_pending_cancellation_and_duplicate_fills_do_not_overstate_result(self):
        self._intent("partial", "688500", "buy", 300, "A300")
        pending = {**ORDERS["orders"][2], "状态": "待撤"}
        deal = DEALS["deals"][1]
        reconcile(self.store, {"orders": [pending]}, {"deals": [deal, deal, deal]})
        self.assertEqual(self.store.get("partial")["state"], "partial")
        self.assertEqual(index_deals({"deals": [deal, deal]})["A300"], 100)


if __name__ == "__main__":
    unittest.main()
