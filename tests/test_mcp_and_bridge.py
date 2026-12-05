"""离线单测：纯端口 Broker 契约、标准 MCP Server、DSH 双向审计/触发器/复盘、外置日历与 Doctor 自检。"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from dsh_auto_trade import brokers, cli, doctor, dsh_bridge, mcp_server, schedule


class PortBrokerTests(unittest.TestCase):
    def test_loopback_host_enforcement(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                brokers.save_entry_config({"mode": "port_http", "host": "192.168.1.50", "port": 9000}, Path(td))
            with self.assertRaises(ValueError):
                brokers.save_entry_config({"mode": "port_http", "host": "127.0.0.1", "port": 80}, Path(td))
            saved = brokers.save_entry_config({"mode": "port_http", "host": "127.0.0.1", "port": 9088}, Path(td))
            self.assertEqual(saved["port"], 9088)

    def test_port_broker_http_roundtrip(self):
        class MockBrokerHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def _json(self, obj):
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/health":
                    return self._json({"ok": True, "adapter": "mock-sim"})
                if self.path == "/account":
                    return self._json({"ok": True, "simulated": True, "account": {"total_assets": 500000, "cash": 500000}, "positions": []})
                if self.path == "/orders":
                    return self._json({"ok": True, "orders": []})
                if self.path == "/deals":
                    return self._json({"ok": True, "deals": []})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                if self.path == "/order":
                    return self._json({"ok": True, "order_id": "SIM-1001", "echo": body})
                if self.path == "/cancel":
                    return self._json({"ok": True, "cancelled": body["order_id"]})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockBrokerHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            brk = brokers.PortBroker("127.0.0.1", port, 3.0)
            self.assertTrue(brk.health()["ok"])
            self.assertEqual(brk.account()["account"]["total_assets"], 500000)
            res = brk.place(side="buy", code="588000", quantity=1000, note="test", dry_run=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["order_id"], "SIM-1001")
            self.assertTrue(brk.cancel(order_id="SIM-1001", dry_run=True)["ok"])
        finally:
            srv.shutdown()
            srv.server_close()


class McpServerAndBridgeTests(unittest.TestCase):
    def test_mcp_jsonrpc_lifecycle_and_audit_trail(self):
        with tempfile.TemporaryDirectory() as td:
            rt = Path(td)
            # 1. initialize
            r_init = mcp_server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, runtime=rt)
            self.assertEqual(r_init["result"]["serverInfo"]["name"], "dsh-auto-trade")

            # 2. tools/list
            r_list = mcp_server.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, runtime=rt)
            names = {t["name"] for t in r_list["result"]["tools"]}
            self.assertIn("trade_status", names)
            self.assertIn("trade_place_order", names)
            self.assertIn("trade_triggers", names)
            self.assertIn("trade_audit_tail", names)

            # 3. tools/call -> trade_status, trade_triggers add/list
            r_st = mcp_server.handle_rpc(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "trade_status", "arguments": {}}},
                runtime=rt,
            )
            st_payload = json.loads(r_st["result"]["content"][0]["text"])
            self.assertIn("stopped", st_payload)

            r_tr = mcp_server.handle_rpc(
                {
                    "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "trade_triggers", "arguments": {"action": "add", "code": "588000", "kind": "score_above", "threshold": 70}},
                },
                runtime=rt,
            )
            tr_payload = json.loads(r_tr["result"]["content"][0]["text"])
            self.assertTrue(tr_payload["ok"])

            # 4. Evaluate trigger -> fires pending event -> ack via MCP
            fired = dsh_bridge.evaluate_triggers(rt, candidates=[{"code": "588000", "name": "科创50ETF", "score": 82}])
            self.assertEqual(len(fired), 1)
            r_ack = mcp_server.handle_rpc(
                {
                    "jsonrpc": "2.0", "id": 5, "method": "tools/call",
                    "params": {"name": "trade_triggers", "arguments": {"action": "ack", "id": fired[0]["id"]}},
                },
                runtime=rt,
            )
            self.assertTrue(json.loads(r_ack["result"]["content"][0]["text"])["ok"])

            # 5. Emergency stop via MCP blocks subsequent dry-run order
            mcp_server.handle_rpc(
                {
                    "jsonrpc": "2.0", "id": 6, "method": "tools/call",
                    "params": {"name": "trade_emergency_stop", "arguments": {"action": "stop", "reason": "mcp_test"}},
                },
                runtime=rt,
            )
            r_ord = mcp_server.handle_rpc(
                {
                    "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                    "params": {"name": "trade_place_order", "arguments": {"side": "buy", "code": "588000", "quantity": 1000, "dry_run": True}},
                },
                runtime=rt,
            )
            ord_payload = json.loads(r_ord["result"]["content"][0]["text"])
            self.assertFalse(ord_payload["ok"])
            self.assertEqual(ord_payload["error"], "trade_stop_present")

            # 6. Audit stream captured all MCP calls
            r_aud = mcp_server.handle_rpc(
                {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "trade_audit_tail", "arguments": {"limit": 20}}},
                runtime=rt,
            )
            aud_rows = json.loads(r_aud["result"]["content"][0]["text"])["audit"]
            self.assertGreaterEqual(len(aud_rows), 5)
            self.assertTrue(all(a["source"] == "MCP" for a in aud_rows))


class ExternalCalendarAndDoctorTests(unittest.TestCase):
    def test_external_holiday_calendar_override_and_doctor(self):
        with tempfile.TemporaryDirectory() as td:
            rt = Path(td)
            cal = {"holidays": ["2027-01-01", "2026-12-07"]}
            (rt / "exchange-calendar.json").write_text(json.dumps(cal), encoding="utf-8")
            loaded = schedule.load_holidays(rt)
            self.assertIn("2027-01-01", loaded)
            self.assertIn("2026-12-07", loaded)

            doc = doctor.run_doctor(rt, check_network=False)
            self.assertTrue(doc["ok"])
            self.assertGreaterEqual(len(doc["checks"]), 7)

            # CLI smoke with DSH_TRADE_RUNTIME pointed at temp dir
            with mock.patch.dict(os.environ, {"DSH_TRADE_RUNTIME": td}):
                self.assertEqual(cli.main(["doctor"]), 0)
                self.assertEqual(cli.main(["status"]), 0)
                self.assertEqual(cli.main(["stop", "--reason", "cli_test"]), 0)
                self.assertEqual(cli.main(["resume", "--confirm"]), 0)
                self.assertEqual(cli.main(["audit", "--limit", "10"]), 0)
                self.assertEqual(cli.main(["review"]), 0)


if __name__ == "__main__":
    unittest.main()
