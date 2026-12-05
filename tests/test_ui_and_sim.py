"""离线集成测试：RPG 属性加点、技术面指标引擎（MA/BOLL/MACD/RSI/KDJ）、历史模拟与本地 UI HTTP API。"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from dsh_auto_trade import history_sim, market_live, style_rpg, ui_server


class StyleRpgTests(unittest.TestCase):
    def test_presets_and_derived_params_scale_with_stats(self):
        berserker = style_rpg.derive_params(style_rpg.PRESETS["berserker"]["stats"])
        turtle = style_rpg.derive_params(style_rpg.PRESETS["turtle"]["stats"])
        self.assertGreater(berserker["target_equity_band"][1], turtle["target_equity_band"][1])
        self.assertGreater(berserker["chase_cap_10cm"], turtle["chase_cap_10cm"])
        self.assertLess(berserker["max_holdings"], turtle["max_holdings"])
        self.assertLess(berserker["hard_stop_stock_pct"], turtle["hard_stop_stock_pct"])

    def test_dsh_prompt_contains_stats_and_watchlist(self):
        txt = style_rpg.build_dsh_prompt(
            style_rpg.PRESETS["sniper"]["stats"],
            watchlist=["588000", "688981"],
            entry_mode="builtin_history",
            preset_name="狙击手",
            custom_note="只打主线",
        )
        self.assertIn("builtin_history", txt)
        self.assertIn("588000, 688981", txt)
        self.assertIn("只打主线", txt)


class HistoryAndTechnicalsTests(unittest.TestCase):
    def test_t_plus_1_ai_stepping_full_technicals_weekly_and_ab_compare(self):
        sim = history_sim.HistorySimulator(["588000", "688981", "000823"], scenario="offline_demo", offline_only=True)
        buy_res = sim.place_order("buy", "588000", 10000, "测试建仓")
        self.assertTrue(buy_res["ok"])
        sell_same_day = sim.place_order("sell", "588000", 10000, "当日尝试卖出")
        self.assertFalse(sell_same_day["ok"])
        self.assertIn("t_plus_1", sell_same_day["error"])

        for _ in range(10):
            snap = sim.step(style_rpg.PRESETS["berserker"]["stats"], ai_trade=True)
        self.assertGreaterEqual(len(snap["equity_curve"]), 11)
        self.assertGreater(snap["account"]["total_assets"], 0)

        # Full daily technicals: OHLC + MA + BOLL + MACD + RSI + KDJ + diagnosis + B/S markers
        tech_d = sim.kline_for("588000", period="daily")
        self.assertTrue(tech_d["ok"])
        self.assertEqual(tech_d["board"], "ETF")
        self.assertGreaterEqual(len(tech_d["diagnosis"]), 2)
        self.assertGreaterEqual(len(tech_d["markers"]), 1)
        last = tech_d["bars"][-1]
        for field in ("ma5", "ma20", "boll_up", "boll_dn", "dif", "dea", "macd", "rsi14", "k", "d", "j"):
            self.assertIn(field, last)

        # Weekly aggregation
        tech_w = sim.kline_for("588000", period="weekly")
        self.assertTrue(tech_w["ok"])
        self.assertLess(tech_w["count"], tech_d["count"])

        # Board tag coverage
        self.assertEqual(market_live.board_tag("688981")["tag"], "科创")
        self.assertEqual(market_live.board_tag("300308")["tag"], "创")

        # Guba period buzz aggregation math (week / month / year)
        fake_his = [{"calcTime": f"2026-11-{d:02d}", "rank": 5 if d <= 20 else 80} for d in range(1, 31)]
        agg_w = market_live.aggregate_guba_period_score(fake_his, days=7, current_rk=80)
        agg_m = market_live.aggregate_guba_period_score(fake_his, days=30, current_rk=80)
        self.assertEqual(agg_w["window_days"], 7)
        self.assertEqual(agg_m["top50_days"], 20)
        self.assertGreater(agg_m["buzz_score"], agg_w["buzz_score"])

        # A/B Multi-archetype comparison (custom + 5 MMORPG classes = 6 builds)
        cmp = sim.compare_presets(style_rpg.PRESETS["sniper"]["stats"], custom_name="自定义测试")
        self.assertTrue(cmp["ok"])
        self.assertEqual(len(cmp["results"]), 6)
        self.assertTrue(any(r["is_custom"] for r in cmp["results"]))


class UiServerTests(unittest.TestCase):
    def test_ui_v03_endpoints_same_origin_app_and_assets_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            state = ui_server.AppState(runtime=Path(td), offline_only=True)
            server = ThreadingHTTPServer(("127.0.0.1", 0), ui_server.make_handler(state))
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                # 1. Both root / and embedded DSH /app/ serve the Pro Day/Night UI & 5 MMORPG class + chibi assets
                for route in ("/", "/app/"):
                    html = urllib.request.urlopen(base + route, timeout=5).read().decode("utf-8")
                    self.assertIn("DSH 盯盘终端", html)
                    self.assertIn('data-theme="dark"', html)
                    self.assertIn("eli5Popover", html)
                for asset in (
                    "mascot_idle.jpg", "mascot_profit.jpg", "mascot_panic.jpg", "mascot_scan.jpg", "mascot_stop.jpg",
                    "class_berserker.jpg", "class_sniper.jpg", "class_paladin.jpg", "class_guardian.jpg", "class_archmage.jpg",
                    "ind_bull.jpg", "ind_range.jpg", "ind_overheat.jpg",
                ):
                    img = urllib.request.urlopen(f"{base}/app/assets/{asset}", timeout=5).read()
                    self.assertGreater(len(img), 10000)

                def get(path):
                    return json.loads(urllib.request.urlopen(base + path, timeout=5).read().decode("utf-8"))

                def post(path, payload):
                    req = urllib.request.Request(
                        base + path,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    return json.loads(urllib.request.urlopen(req, timeout=5).read().decode("utf-8"))

                st = get("/api/state")
                self.assertEqual(st["entry"]["mode"], "builtin_history")
                self.assertEqual(len(st["presets"]), 5)
                self.assertEqual({o["id"] for o in st["entry_options"]}, {"builtin_history", "local_paper", "port_http"})

                # Full market board with rank & score + Guba day/week/month/year buzz
                mb = get("/api/market/board?sort=score&limit=10")
                self.assertTrue(mb["ok"])
                self.assertGreaterEqual(len(mb["items"]), 1)
                self.assertEqual(mb["items"][0]["rank"], 1)
                self.assertIn("score", mb["items"][0])

                for per in ("day", "week", "month", "year"):
                    bz = get(f"/api/buzz?period={per}&limit=10")
                    self.assertTrue(bz["ok"])
                    self.assertEqual(bz["period"], per)
                    self.assertGreaterEqual(len(bz["items"]), 1)
                    self.assertIn("buzz_score", bz["items"][0])

                # Tech endpoints (daily + weekly + monthly + 4 beginner visual indicator cards + V6/V7 fields)
                td_res = get("/api/tech?code=588000&period=daily&source=sim")
                self.assertTrue(td_res["ok"])
                self.assertEqual(len(td_res["visual_indicators"]), 4)
                self.assertIn("eli5_summary", td_res)
                self.assertIn("key_levels", td_res)
                self.assertIn("risk_alerts", td_res)
                tw_res = get("/api/tech?code=588000&period=weekly&source=sim")
                self.assertTrue(tw_res["ok"])
                tm_res = get("/api/tech?code=588000&period=monthly&source=sim")
                self.assertTrue(tm_res["ok"])

                # V7 endpoints: Fundamentals, Sentiment bundle, Personal Notes, Paginated Board, Resume fallback
                fn_res = get("/api/fundamentals?code=688981")
                self.assertTrue(fn_res["ok"])
                sn_res = get("/api/sentiment?kind=industry")
                self.assertTrue(sn_res["ok"])
                self.assertIn("sentiment", sn_res)
                nt_res = post("/api/notes", {"code": "688981", "note": "等回踩MA20再看"})
                self.assertEqual(nt_res["notes"]["688981"], "等回踩MA20再看")
                mb_p = get("/api/market/board?sort=amount&board=all&page=1&page_size=50")
                self.assertTrue(mb_p["ok"])
                self.assertEqual(mb_p["page"], 1)

                # V6 Performance: Gzip JSON compression + Static ETag 304 + Asset Cache-Control
                import gzip as gz_mod
                gz_req = urllib.request.Request(f"{base}/api/state", headers={"Accept-Encoding": "gzip"})
                with urllib.request.urlopen(gz_req, timeout=5) as gz_resp:
                    self.assertEqual(gz_resp.headers.get("Content-Encoding"), "gzip")
                    decoded = json.loads(gz_mod.decompress(gz_resp.read()).decode("utf-8"))
                    self.assertEqual(decoded["entry"]["mode"], "builtin_history")

                asset_req = urllib.request.Request(f"{base}/app/assets/mascot_idle.jpg")
                with urllib.request.urlopen(asset_req, timeout=5) as a_resp:
                    etag = a_resp.headers.get("ETag")
                    self.assertTrue(etag)
                    self.assertIn("max-age=86400", a_resp.headers.get("Cache-Control", ""))
                req_304 = urllib.request.Request(f"{base}/app/assets/mascot_idle.jpg", headers={"If-None-Match": etag})
                with self.assertRaises(urllib.error.HTTPError) as ctx_304:
                    urllib.request.urlopen(req_304, timeout=5)
                self.assertEqual(ctx_304.exception.code, 304)

                # Port entry switch
                r_entry = post("/api/entry", {"mode": "port_http", "host": "127.0.0.1", "port": 9123})
                self.assertTrue(r_entry["ok"])
                post("/api/entry", {"mode": "builtin_history"})

                # Watchlist & RPG Profile & Triggers & History Step (incl. BSE 92/83, STAR 688, ST)
                r_wl = post("/api/watchlist", {"action": "add", "code": "601728"})
                self.assertTrue(any(w["code"] == "601728" for w in r_wl["state"]["watchlist"]))
                r_bj = post("/api/watchlist", {"action": "add", "code": "920002"})
                self.assertTrue(r_bj["ok"])
                bj_row = next(w for w in r_bj["state"]["watchlist"] if w["code"] == "920002")
                self.assertEqual(bj_row["tag"], "北")
                self.assertEqual(bj_row["limit"], "±30%")

                from dsh_auto_trade import guardrails as gr, market_live as ml
                self.assertEqual(gr.check_stock_code("920002"), "920002")
                self.assertEqual(gr.check_stock_code("835185"), "835185")
                self.assertEqual(ml._prefixed("920002"), "bj920002")
                kc = ml.board_tag("688981", "中芯国际")
                self.assertEqual((kc["tag"], kc["limit"], kc["is_st"]), ("科创", "±20%", False))
                st_main = ml.board_tag("000004", "*ST国华")
                self.assertEqual((st_main["tag"], st_main["limit"], st_main["st_tag"]), ("深", "±5%", "*ST"))
                st_cyb = ml.board_tag("300100", "ST双林")
                self.assertEqual((st_cyb["tag"], st_cyb["limit"], st_cyb["st_tag"]), ("创", "±20%", "ST"))
                bj_tag = ml.board_tag("835185", "贝特瑞")
                self.assertEqual((bj_tag["tag"], bj_tag["limit"], bj_tag["prefix"]), ("北", "±30%", "BJ·北交所"))
                r_prof = post("/api/profile", {"preset": "turtle", "stats": style_rpg.PRESETS["turtle"]["stats"]})
                self.assertEqual(r_prof["state"]["profile"]["preset"], "turtle")
                r_trg = post("/api/triggers", {"action": "add", "code": "588000", "kind": "price_above", "threshold": 0.01, "note": "必触发"})
                self.assertTrue(r_trg["ok"])
                r_step = post("/api/history/step", {"days": 2, "ai_trade": True})
                self.assertTrue(r_step["ok"])
                self.assertGreaterEqual(len(r_step["fired_triggers"]), 1)
                ev_id = r_step["fired_triggers"][0]["id"]
                self.assertTrue(post("/api/triggers", {"action": "ack", "id": ev_id})["ok"])

                # A/B compare (6 builds), Review export, Doctor, Stop/Resume
                self.assertEqual(len(post("/api/history/compare", {})["compare"]["results"]), 6)
                r_rev = post("/api/review/export", {})
                self.assertTrue(Path(r_rev["review"]["path"]).is_file())
                self.assertTrue(get("/api/doctor?network=0")["ok"])
                self.assertTrue(post("/api/stop", {"reason": "unit_test"})["state"]["stopped"])
                self.assertFalse(post("/api/resume", {"confirm": True})["state"]["stopped"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
