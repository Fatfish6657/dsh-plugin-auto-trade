"""DSH 自动交易插件本地后端服务（零第三方 Web 框架依赖；支持独立运行与 DSH 内嵌同源反代）。"""

from __future__ import annotations

import gzip
import hashlib
import json
import mimetypes
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import (
    brokers,
    doctor,
    dsh_bridge,
    guardrails,
    history_sim,
    market_live,
    market_sentiment,
    research,
    runtime_dir,
    schedule,
    style_rpg,
    trade_brief,
    trade_tool,
)
from .execution import KILL_SWITCH

UI_ROOT = Path(__file__).resolve().parent / "ui"

MCP_SNIPPET = {
    "mcpServers": {
        "dsh-auto-trade": {
            "command": "dsh-trade",
            "args": ["mcp"],
            "env": {"DSH_TRADE_RUNTIME": "./runtime"},
        }
    }
}


class AppState:
    def __init__(self, runtime: Path | None = None, *, offline_only: bool = False):
        self.runtime = Path(runtime) if runtime is not None else runtime_dir()
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.cache_dir = self.runtime / "history-cache"
        self.offline_only = bool(offline_only)
        self.lock = threading.RLock()
        self.entry = brokers.load_entry_config(self.runtime)
        self.profile = style_rpg.load_profile(self.runtime)
        self.watchlist = self._load_watchlist()
        # Instant boot: use cached real history if already cached locally, else fast placeholder until client triggers real load
        has_cache = self.cache_dir.is_dir() and any(self.cache_dir.glob("*.json"))
        init_sc = "recent_60" if (has_cache and not self.offline_only) else "offline_demo"
        self.sim = history_sim.HistorySimulator(
            self.watchlist,
            scenario=init_sc,
            cache_dir=self.cache_dir,
            offline_only=self.offline_only or not has_cache,
        )
        self.sim.offline_only = self.offline_only
        self.last_scan: dict[str, Any] | None = None
        self.last_compare: dict[str, Any] | None = None
        self.last_review: dict[str, Any] | None = None
        self.last_overview: dict[str, Any] | None = None
        self._ttl_cache: dict[str, tuple[float, Any]] = {}
        self._static_cache: dict[str, tuple[float, bytes, str, str]] = {}

    def _cache_get(self, key: str, ttl_s: float) -> Any | None:
        with self.lock:
            hit = self._ttl_cache.get(key)
            if hit and (time.monotonic() - hit[0]) <= ttl_s:
                return hit[1]
        return None

    def _cache_set(self, key: str, val: Any) -> Any:
        with self.lock:
            self._ttl_cache[key] = (time.monotonic(), val)
        return val

    def _invalidate_market_cache(self) -> None:
        with self.lock:
            for k in list(self._ttl_cache.keys()):
                if k.startswith(("board:", "quotes:")):
                    self._ttl_cache.pop(k, None)

    def save_entry(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.entry = brokers.save_entry_config(payload, self.runtime)
            dsh_bridge.record_audit(
                self.runtime, source="UI", tool="entry_switch",
                args={"mode": self.entry["mode"], "port": self.entry["port"]},
                ok=True, detail=f"{self.entry['mode']} ({self.entry['host']}:{self.entry['port']})",
            )
            return dict(self.entry)

    def _policy_path(self) -> Path:
        return self.runtime / "research-policy.local.json"

    def _load_watchlist(self) -> list[str]:
        try:
            data = json.loads(self._policy_path().read_text(encoding="utf-8-sig"))
            codes = [str(c).strip()[-6:] for c in (data.get("universe") or []) if isinstance(c, str) and len(c.strip()) >= 6]
            if codes:
                return list(dict.fromkeys(codes))[:24]
        except (OSError, ValueError):
            pass
        return ["588000", "159915", "510300", "688981", "300308", "600410", "000823", "002583", "000100"]

    def _save_watchlist(self, codes: list[str]) -> list[str]:
        clean = list(dict.fromkeys(codes))[:24]
        p = self._policy_path()
        try:
            doc = json.loads(p.read_text(encoding="utf-8-sig"))
            if not isinstance(doc, dict):
                doc = {}
        except (OSError, ValueError):
            doc = {
                "account": "sim-main",
                "enabled": True,
                "not_before": 0,
                "approved_weights_sha256": research.WEIGHT_REVIEW_HASH,
            }
        doc["universe"] = clean
        doc["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.watchlist = clean
        return clean

    def update_watchlist(self, action: str, code: str = "") -> list[str]:
        with self.lock:
            if action == "add":
                valid = guardrails.check_stock_code(code.strip())
                if valid not in self.watchlist:
                    self._save_watchlist(self.watchlist + [valid])
                dsh_bridge.record_audit(self.runtime, source="UI", tool="watchlist.add", args={"code": valid}, ok=True)
                return list(self.watchlist)
            if action == "remove":
                c = code.strip()[-6:]
                nxt = [x for x in self.watchlist if x != c]
                if not nxt:
                    raise ValueError("watchlist_cannot_be_empty")
                out = self._save_watchlist(nxt)
                dsh_bridge.record_audit(self.runtime, source="UI", tool="watchlist.remove", args={"code": c}, ok=True)
                return out
            if action == "reset":
                out = self._save_watchlist(["588000", "159915", "510300", "688981", "300308", "600410", "000823", "002583", "000100"])
                dsh_bridge.record_audit(self.runtime, source="UI", tool="watchlist.reset", ok=True)
                return out
            raise ValueError("invalid_watchlist_action")

    def is_stopped(self) -> bool:
        return (self.runtime / KILL_SWITCH).exists()

    def _dsh_commands(self, limit: int = 20) -> list[dict[str, Any]]:
        path = self.runtime / "dsh-commands.jsonl"
        if not path.is_file():
            return []
        rows = []
        for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
            try:
                rows.append(json.loads(ln))
            except ValueError:
                continue
        return list(reversed(rows))

    def record_dsh_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.is_stopped():
                dsh_bridge.record_audit(
                    self.runtime, source="UI", tool="dsh_command",
                    ok=False, guard_verdict="blocked", detail="trade_stop_present",
                )
                raise ValueError("trade_stop_present")
            cmd_type = str(payload.get("type") or "strategy_dispatch")
            prompt = str(payload.get("prompt") or "").strip()
            if not prompt:
                prompt = style_rpg.build_dsh_prompt(
                    self.profile["stats"],
                    watchlist=self.watchlist,
                    entry_mode=self.entry["mode"],
                    preset_name=self.profile["name"],
                    custom_note=self.profile.get("custom_note", ""),
                )
            entry = {
                "id": f"cmd-{int(time.time() * 1000)}",
                "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "type": cmd_type,
                "entry_mode": self.entry["mode"],
                "preset": self.profile["name"],
                "stats": self.profile["stats"],
                "status": "queued_for_dsh",
                "prompt_preview": prompt[:240],
                "prompt": prompt,
            }
            path = self.runtime / "dsh-commands.jsonl"
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            (self.runtime / "latest-dsh-command.md").write_text(prompt + "\n", encoding="utf-8")
            dsh_bridge.record_audit(
                self.runtime, source="UI", tool="dsh_command",
                args={"type": cmd_type, "preset": self.profile["name"]},
                ok=True, detail=entry["id"],
            )
            return entry

    def market_overview(self, *, force: bool = False) -> dict[str, Any]:
        if self.offline_only:
            return {"ok": False, "offline": True, "indices": [], "sector_etfs": []}
        if not force:
            cached = self._cache_get("overview", ttl_s=10.0)
            if cached is not None:
                return cached
        ov = market_live.fetch_market_overview()
        if ov.get("ok"):
            self.last_overview = ov
            self._cache_set("overview", ov)
        return ov

    def full_market_board(
        self,
        *,
        sort_by: str = "score",
        board: str = "all",
        page: int = 1,
        page_size: int = 50,
        limit: int | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        stats = self.profile["stats"]
        psize = max(10, min(100, int(limit if limit is not None else page_size)))
        if self.offline_only:
            _, cands = self.sim.market_candidates(stats)
            items = []
            for idx, c in enumerate(cands, start=1):
                b = market_live.board_tag(c["code"], c.get("name") or "")
                items.append({
                    **c, "rank": idx, "board": b["tag"], "board_cls": b["cls"],
                    "board_limit": b["limit"], "board_prefix": b["prefix"],
                    "is_st": b["is_st"], "st_tag": b["st_tag"],
                })
            return {
                "ok": True, "source": "offline_sim", "sort_by": sort_by, "board": board,
                "page": 1, "page_size": psize, "has_more": False, "total_hint": len(items), "items": items,
            }
        ckey = f"board:{board}:{sort_by}:{page}:{psize}:{self.profile.get('preset')}:{tuple(sorted(stats.items()))}"
        if not force:
            cached = self._cache_get(ckey, ttl_s=10.0)
            if cached is not None:
                return cached
        res = market_live.fetch_full_market_board(stats, sort_by=sort_by, board=board, page=page, page_size=psize)
        if res.get("ok"):
            self._cache_set(ckey, res)
        return res

    def fundamentals_view(self, code: str, *, force: bool = False) -> dict[str, Any]:
        clean = guardrails.check_stock_code(str(code).strip())
        if self.offline_only:
            nm = history_sim.DEFAULT_CATALOG.get(clean, {}).get("name", clean)
            return {
                "ok": True, "code": clean, "name": nm, "is_etf": clean.startswith(("5", "15", "16")),
                "industry": "离线模拟标的", "province": "--",
                "profile": "当前为离线演示模式，联网后将自动拉取公司主营业务、PE/PB/ROE/毛利率/营收增速等真实公开财报指标。",
                "metrics": {"report_period": "离线模式"},
                "verdict": {"tone": "flat", "tag": "离线模式", "text": "联网后可查看真实公开财务体检。"},
            }
        ckey = f"fund:{clean}"
        if not force:
            cached = self._cache_get(ckey, ttl_s=600.0)
            if cached is not None:
                return cached
        res = market_sentiment.fetch_fundamentals(clean)
        if res.get("ok"):
            self._cache_set(ckey, res)
        return res

    def sentiment_bundle(self, *, kind: str = "industry", force: bool = False) -> dict[str, Any]:
        kind = "concept" if kind == "concept" else "industry"
        if self.offline_only:
            return {
                "ok": True, "as_of": time.strftime("%H:%M:%S"), "source": "offline_demo",
                "sentiment": {
                    "ok": True, "trade_date": time.strftime("%Y-%m-%d"), "emotion_score": 55,
                    "stage": {"id": "repair", "label": "🌱 离线演示 · 震荡修复", "tone": "flat", "sprite": "./assets/ind_range.jpg", "advice": "联网后展示真实涨停/炸板/跌停、连板天梯与情绪周期。"},
                    "stats": {"zt_count": 42, "zb_count": 14, "dt_count": 6, "zb_rate_pct": 25.0, "seal_rate_pct": 75.0, "max_boards": 4, "yz_avg_pct": 1.25, "yz_up_rate_pct": 62.0},
                    "ladder": [],
                },
                "rotation": {"ok": True, "kind": kind, "inflow": [], "outflow": []},
                "lhb": {"ok": True, "trade_date": time.strftime("%Y-%m-%d"), "count": 0, "items": []},
            }
        ckey = f"sentiment:{kind}"
        if not force:
            cached = self._cache_get(ckey, ttl_s=45.0)
            if cached is not None:
                return cached
        res = market_sentiment.fetch_sentiment_bundle(rotation_kind=kind)
        if res.get("ok"):
            self._cache_set(ckey, res)
        return res

    def lhb_seats(self, code: str, trade_date: str) -> dict[str, Any]:
        clean = guardrails.check_stock_code(str(code).strip())
        if self.offline_only:
            return {"ok": False, "code": clean, "buys": [], "sells": [], "error": "offline_only"}
        ckey = f"lhb_seats:{clean}:{trade_date}"
        cached = self._cache_get(ckey, ttl_s=600.0)
        if cached is not None:
            return cached
        res = market_sentiment.fetch_lhb_seats(clean, trade_date)
        if res.get("ok"):
            self._cache_set(ckey, res)
        return res

    def _notes_path(self) -> Path:
        return self.runtime / "watchlist-notes.local.json"

    def load_notes(self) -> dict[str, str]:
        try:
            data = json.loads(self._notes_path().read_text(encoding="utf-8-sig"))
            return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_note(self, code: str, note: str) -> dict[str, str]:
        clean = guardrails.check_stock_code(str(code).strip())
        text = str(note or "").strip()[:200]
        with self.lock:
            notes = self.load_notes()
            if text:
                notes[clean] = text
            else:
                notes.pop(clean, None)
            self._notes_path().write_text(json.dumps(notes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return notes

    def guba_buzz(self, *, period: str = "day", limit: int = 25, force: bool = False) -> dict[str, Any]:
        period = period if period in ("day", "week", "month", "year") else "day"
        if self.offline_only:
            _, cands = self.sim.market_candidates(self.profile["stats"])
            days_map = {"day": 1, "week": 7, "month": 30, "year": 120}
            d = days_map[period]
            items = []
            for idx, c in enumerate(cands[:limit], start=1):
                b = market_live.board_tag(c["code"], c.get("name") or "")
                items.append({
                    "rank": idx,
                    "code": c["code"],
                    "name": c.get("name") or c["code"],
                    "board": b["tag"],
                    "board_cls": b["cls"],
                    "board_limit": b["limit"],
                    "board_prefix": b["prefix"],
                    "is_st": b["is_st"],
                    "st_tag": b["st_tag"],
                    "price": c.get("price"),
                    "pct": c.get("pct"),
                    "today_guba_rank": idx,
                    "rank_change": 3 - idx,
                    "hot_label": f"{max(12, 120 - idx * 9)}万热度",
                    "concepts": ["离线演练", "人气聚焦"],
                    "pop_tag": "霸榜热议" if idx <= 3 else "",
                    "topic_summary": "离线演示模式：联网后自动切换真实东方财富股吧人气榜。",
                    "window_days": d,
                    "top50_days": max(1, d - idx),
                    "best_rank": idx,
                    "avg_rank": float(idx + 1),
                    "buzz_score": round(max(20.0, 98.0 - idx * 4.5), 1),
                })
            return {
                "ok": True,
                "period": period,
                "source": "offline_demo",
                "meta": {"label": f"股吧{period}榜(离线)", "days": d, "desc": "离线演示"},
                "items": items,
            }
        ckey = f"buzz:{period}:{limit}"
        if not force:
            cached = self._cache_get(ckey, ttl_s=60.0)
            if cached is not None:
                return cached
        res = market_live.fetch_guba_buzz_rankings(period=period, cache_dir=self.cache_dir, limit=limit)
        if res.get("ok"):
            self._cache_set(ckey, res)
        return res

    def live_quotes(self, codes: list[str] | None = None, *, force: bool = False) -> dict[str, Any]:
        target = [c.strip()[-6:] for c in (codes or self.watchlist) if c.strip()][:24]
        stats = self.profile["stats"]
        if self.offline_only:
            return {"ok": False, "quotes": []}
        ckey = f"quotes:{','.join(target)}:{tuple(sorted(stats.items()))}"
        if not force:
            cached = self._cache_get(ckey, ttl_s=6.0)
            if cached is not None:
                return cached
        qmap = market_live.fetch_rich_quotes(target, timeout=5.0)
        raw_rows = [qmap[c] for c in target if c in qmap]
        scored = [style_rpg.score_live_quote(r, stats) for r in raw_rows]
        ranked_order = sorted(scored, key=lambda x: (0 if x["verdict"] != "BLOCK" else 1, -x["score"], -(x.get("pct") or 0)))
        rank_map = {item["code"]: idx for idx, item in enumerate(ranked_order, start=1)}
        rows = [{**item, "rank": rank_map.get(item["code"], 99)} for item in scored]
        res = {"ok": bool(rows), "as_of": time.strftime("%H:%M:%S"), "quotes": rows}
        if rows:
            self._cache_set(ckey, res)
        return res

    def run_scan(self, codes: list[str] | None = None, *, fast: bool = True) -> dict[str, Any]:
        with self.lock:
            target_codes = [c.strip()[-6:] for c in (codes or self.watchlist) if c.strip()][:20]
            stats = self.profile["stats"]
            t0 = time.time()
            try:
                if self.offline_only:
                    raise RuntimeError("offline_only")
                rep = trade_brief.build(target_codes, want_news=False, fast=fast, top_detail=5)
                has_prices = any(c.get("price") for c in rep.get("candidates") or [])
                if not has_prices:
                    raise RuntimeError("offline_or_no_quotes")
                qmap = market_live.fetch_rich_quotes(target_codes, timeout=4.0)
                ratio = (rep.get("gates", {}).get("G1_verdict") or {}).get("ratio")
                rescored = []
                for c in rep["candidates"]:
                    sc = style_rpg.score_candidate(c, stats, breadth_ratio=ratio)
                    q = qmap.get(sc["code"]) or {}
                    nm = q.get("name") or sc.get("name") or ""
                    b = market_live.board_tag(sc["code"], nm)
                    sc["board"] = b["tag"]
                    sc["board_cls"] = b["cls"]
                    sc["board_limit"] = b["limit"]
                    sc["board_prefix"] = b["prefix"]
                    sc["is_st"] = b["is_st"]
                    sc["st_tag"] = b["st_tag"]
                    sc["change"] = q.get("change")
                    sc["turnover_pct"] = q.get("turnover_pct")
                    sc["amount_wan"] = q.get("amount_wan")
                    rescored.append(sc)
                rescored.sort(key=lambda c: (0 if c["verdict"] != "BLOCK" else 1, -c["score"], c["code"]))
                rep["candidates"] = rescored
                rep["elapsed_s"] = round(time.time() - t0, 2)
                rep["source_mode"] = "live_fast" if fast else "live_full"
                self.last_scan = rep
            except Exception as exc:
                ratio, cands = self.sim.market_candidates(stats)
                for c in cands:
                    b = market_live.board_tag(c["code"], c.get("name") or "")
                    c["board"] = b["tag"]
                    c["board_cls"] = b["cls"]
                    c["board_limit"] = b["limit"]
                    c["board_prefix"] = b["prefix"]
                    c["is_st"] = b["is_st"]
                    c["st_tag"] = b["st_tag"]
                self.last_scan = {
                    "as_of": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                    "mode": "offline_sim_fallback",
                    "source_mode": "offline_sim_fallback",
                    "fallback_reason": f"{type(exc).__name__}",
                    "elapsed_s": round(time.time() - t0, 2),
                    "gates": {
                        "G1_verdict": {
                            "ratio": ratio,
                            "mode": cands[0]["g1_mode"] if cands else "UNKNOWN",
                            "reading": f"离线切片回退（观察池 {len(cands)} 只，涨/跌={ratio}）",
                        },
                        "G2_industry": {"sector_etfs": []},
                    },
                    "candidates": cands,
                }
            active_positions = (
                self.sim.snapshot(stats)["positions"]
                if self.entry["mode"] == "builtin_history"
                else self.paper_summary()["positions"]
            )
            fired = dsh_bridge.evaluate_triggers(
                self.runtime,
                candidates=self.last_scan.get("candidates") or [],
                positions=active_positions,
            )
            self.last_scan["fired_triggers"] = fired
            dsh_bridge.record_audit(
                self.runtime, source="UI", tool="scan",
                args={"fast": fast, "count": len(target_codes)},
                ok=True, duration_ms=int((time.time() - t0) * 1000),
                detail=f"{self.last_scan['source_mode']} · fired={len(fired)}",
            )
            return self.last_scan

    def technical_view(self, code: str, *, period: str = "daily", source: str = "live") -> dict[str, Any]:
        clean = guardrails.check_stock_code(str(code).strip())
        if period == "intraday":
            if self.offline_only:
                return {"ok": False, "code": clean, "error": "offline_only", "points": []}
            intra = market_live.fetch_intraday(clean)
            q = market_live.fetch_rich_quotes([clean], timeout=4.0).get(clean)
            if q:
                intra["quote"] = q
            return intra

        # Simulation-sliced K-line (shows bars up to sim.idx + B/S markers)
        if source == "sim":
            with self.lock:
                if clean in self.sim.series:
                    return self.sim.kline_for(clean, limit=100, period=period)

        # Live real historical K-line + live 5-level quote + full indicators (MA/BOLL/MACD/RSI/KDJ)
        if not self.offline_only:
            if period == "monthly":
                bars, src = market_live.fetch_real_monthly_bars(clean, count=72, cache_dir=self.cache_dir)
                bar_limit = 72
            else:
                bars, src = market_live.fetch_real_daily_bars(clean, count=260, cache_dir=self.cache_dir)
                bar_limit = 220
            if len(bars) >= 6:
                q = market_live.fetch_rich_quotes([clean], timeout=4.0).get(clean)
                name = (q or {}).get("name") or history_sim.DEFAULT_CATALOG.get(clean, {}).get("name", clean)
                markers = self.sim.trade_markers_for(clean)
                return market_live.compute_full_technicals(
                    clean, bars, name=name, source=src, period=period, limit=bar_limit, quote=q, trade_markers=markers
                )

        with self.lock:
            if clean in self.sim.series:
                return self.sim.kline_for(clean, limit=100, period=period)

        _, series, names = history_sim._synth_series([clean], "offline_demo")
        return market_live.compute_full_technicals(
            clean, series[clean], name=names.get(clean, clean), source="offline_demo", period=period, limit=100
        )

    def paper_summary(self) -> dict[str, Any]:
        brk = brokers.LocalPaperBroker(self.runtime)
        return brk.account(stop_params=self.profile["params"])

    def paper_order(self, side: str, code: str, shares: int, price: float | None = None, reason: str = "本地纸面模拟") -> dict[str, Any]:
        t0 = time.time()
        with self.lock:
            brk = brokers.LocalPaperBroker(self.runtime)
            res = brk.place(side=side, code=code, quantity=shares, price=price, reason=reason, dry_run=False)
            dsh_bridge.record_audit(
                self.runtime, source="UI", tool="paper_order",
                args={"side": side, "code": code, "shares": shares},
                ok=bool(res.get("ok")), duration_ms=int((time.time() - t0) * 1000),
                guard_verdict="pass" if res.get("ok") else "blocked",
                detail=str(res.get("error") or reason),
            )
            return res

    def port_health(self) -> dict[str, Any]:
        with self.lock:
            cfg = self.entry
            return brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"]).health()

    def export_review(self) -> dict[str, Any]:
        with self.lock:
            stats = self.profile["stats"]
            if self.entry["mode"] == "builtin_history":
                acc_view = self.sim.snapshot(stats)
            elif self.entry["mode"] == "port_http":
                hb = brokers.PortBroker(self.entry["host"], self.entry["port"], self.entry["timeout_s"]).account()
                acc_view = hb if hb.get("ok") else self.paper_summary()
            else:
                acc_view = self.paper_summary()
            out = dsh_bridge.export_review_markdown(
                self.runtime,
                entry_mode=self.entry["mode"],
                profile=self.profile,
                account_view=acc_view,
                audit_rows=dsh_bridge.read_audit(self.runtime, 40),
                trigger_events=dsh_bridge.list_trigger_events(self.runtime, 30),
            )
            self.last_review = out
            dsh_bridge.record_audit(self.runtime, source="UI", tool="review_export", ok=True, detail=out["path"])
            return out

    def full_state(self) -> dict[str, Any]:
        with self.lock:
            now = time.time()
            stats = self.profile["stats"]
            hist = self.sim.snapshot(stats)
            scan = self.last_scan
            if scan and scan.get("candidates"):
                ratio = (scan.get("gates", {}).get("G1_verdict") or {}).get("ratio")
                rescored = []
                for c in scan["candidates"]:
                    sc = style_rpg.score_candidate(c, stats, breadth_ratio=ratio)
                    b = market_live.board_tag(sc["code"], sc.get("name") or "")
                    sc["board"] = c.get("board") or b["tag"]
                    sc["board_cls"] = c.get("board_cls") or b["cls"]
                    sc["board_limit"] = c.get("board_limit") or b["limit"]
                    sc["board_prefix"] = c.get("board_prefix") or b["prefix"]
                    sc["is_st"] = c.get("is_st") if "is_st" in c else b["is_st"]
                    sc["st_tag"] = c.get("st_tag") if "st_tag" in c else b["st_tag"]
                    rescored.append(sc)
                rescored.sort(key=lambda c: (0 if c["verdict"] != "BLOCK" else 1, -c["score"], c["code"]))
                scan = {**scan, "candidates": rescored}
            dsh_prompt = style_rpg.build_dsh_prompt(
                stats,
                watchlist=self.watchlist,
                entry_mode=self.entry["mode"],
                preset_name=self.profile["name"],
                custom_note=self.profile.get("custom_note", ""),
            )
            return {
                "as_of": time.strftime("%Y-%m-%d %H:%M:%S"),
                "stopped": self.is_stopped(),
                "session": {
                    "open": schedule.is_open(now),
                    "trading_day": schedule.is_trading_day(now),
                    "next_open_seconds": schedule.next_open(now),
                },
                "entry": self.entry,
                "entry_options": brokers.ENTRY_OPTIONS,
                "profile": self.profile,
                "presets": list(style_rpg.PRESETS.values()),
                "stat_meta": style_rpg.STAT_META,
                "watchlist": [
                    {
                        "code": c,
                        "name": history_sim.DEFAULT_CATALOG.get(c, {}).get("name", c),
                        "sector": history_sim.DEFAULT_CATALOG.get(c, {}).get("sector", "自选"),
                        **market_live.board_tag(c, history_sim.DEFAULT_CATALOG.get(c, {}).get("name", "")),
                        "board": market_live.board_tag(c)["tag"],
                        "board_cls": market_live.board_tag(c)["cls"],
                        "board_limit": market_live.board_tag(c)["limit"],
                        "board_prefix": market_live.board_tag(c)["prefix"],
                    }
                    for c in self.watchlist
                ],
                "scenarios": list(history_sim.SCENARIOS.values()),
                "overview": self.last_overview,
                "history": hist,
                "compare": self.last_compare,
                "paper": self.paper_summary(),
                "last_scan": scan,
                "intents": trade_tool.history(20, base=self.runtime),
                "dsh_commands": self._dsh_commands(15),
                "dsh_prompt": dsh_prompt,
                "audit_stream": dsh_bridge.read_audit(self.runtime, 40),
                "triggers": dsh_bridge.list_triggers(self.runtime),
                "trigger_events": dsh_bridge.list_trigger_events(self.runtime, 30),
                "trigger_kinds": dsh_bridge.TRIGGER_KINDS,
                "last_review": self.last_review,
                "notes": self.load_notes(),
                "runtime_dir": str(self.runtime),
                "mcp_snippet": json.dumps(MCP_SNIPPET, ensure_ascii=False, indent=2),
            }


def make_handler(state: AppState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _wants_gzip(self) -> bool:
            return "gzip" in (self.headers.get("Accept-Encoding") or "").lower()

        def _send_json(self, payload: Any, code: int = HTTPStatus.OK):
            raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            use_gz = self._wants_gzip() and len(raw) >= 512
            body = gzip.compress(raw, compresslevel=5) if use_gz else raw
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if use_gz:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            raw_bytes = b""
            if "chunked" in te:
                chunks = []
                total = 0
                while total < 2_000_000:
                    line = self.rfile.readline()
                    if not line:
                        break
                    size_hex = line.split(b";", 1)[0].strip()
                    try:
                        chunk_size = int(size_hex, 16)
                    except ValueError:
                        break
                    if chunk_size <= 0:
                        self.rfile.readline()
                        break
                    data = self.rfile.read(chunk_size)
                    chunks.append(data)
                    total += len(data)
                    self.rfile.read(2)  # trailing CRLF
                raw_bytes = b"".join(chunks)
            else:
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if 0 < n <= 2_000_000:
                    raw_bytes = self.rfile.read(n)
            if not raw_bytes:
                return {}
            body = raw_bytes.decode("utf-8", "replace")
            try:
                val = json.loads(body)
                return val if isinstance(val, dict) else {}
            except ValueError:
                return {}

        def _serve_static(self, rel: str):
            clean = rel.lstrip("/")
            if clean.startswith("app/"):
                clean = clean[4:]
            elif clean == "app":
                clean = ""
            clean = clean or "index.html"
            target = (UI_ROOT / clean).resolve()
            if not str(target).startswith(str(UI_ROOT.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            mtime = target.stat().st_mtime
            cached = state._static_cache.get(clean)
            if cached and cached[0] == mtime:
                _, data, ctype, etag = cached
            else:
                mime, _ = mimetypes.guess_type(str(target))
                ctype = (mime or "application/octet-stream") + (
                    "; charset=utf-8" if (mime or "").startswith("text/") or mime == "application/javascript" else ""
                )
                data = target.read_bytes()
                etag = f'"{hashlib.md5(data).hexdigest()[:16]}"'
                state._static_cache[clean] = (mtime, data, ctype, etag)

            is_asset = clean.startswith("assets/")
            cache_hdr = "public, max-age=86400" if is_asset else "no-cache"
            if (self.headers.get("If-None-Match") or "").strip() == etag:
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache_hdr)
                self.end_headers()
                return

            compressible = ctype.startswith("text/") or "javascript" in ctype or "json" in ctype or "svg" in ctype
            use_gz = compressible and self._wants_gzip() and len(data) >= 512
            body = gzip.compress(data, compresslevel=5) if use_gz else data
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache_hdr)
            if use_gz:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            if path == "/api/state":
                return self._send_json(state.full_state())
            if path == "/api/market/overview":
                return self._send_json(state.market_overview(force=force))
            if path == "/api/market/board":
                sort_by = (qs.get("sort") or ["score"])[0]
                board = (qs.get("board") or ["all"])[0]
                page = max(1, int((qs.get("page") or ["1"])[0]))
                raw_ps = (qs.get("page_size") or qs.get("limit") or ["50"])[0]
                page_size = max(10, min(100, int(raw_ps)))
                return self._send_json(state.full_market_board(sort_by=sort_by, board=board, page=page, page_size=page_size, force=force))
            if path == "/api/fundamentals":
                code = (qs.get("code") or [""])[0]
                try:
                    return self._send_json(state.fundamentals_view(code, force=force))
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            if path == "/api/sentiment":
                kind = (qs.get("kind") or ["industry"])[0]
                return self._send_json(state.sentiment_bundle(kind=kind, force=force))
            if path == "/api/lhb/seats":
                code = (qs.get("code") or [""])[0]
                td = (qs.get("date") or [""])[0]
                try:
                    return self._send_json(state.lhb_seats(code, td))
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            if path == "/api/buzz":
                period = (qs.get("period") or ["day"])[0]
                limit = max(5, min(40, int((qs.get("limit") or ["25"])[0])))
                return self._send_json(state.guba_buzz(period=period, limit=limit, force=force))
            if path == "/api/quotes":
                raw_codes = (qs.get("codes") or [""])[0]
                codes = [c for c in raw_codes.split(",") if c.strip()] if raw_codes else None
                return self._send_json(state.live_quotes(codes, force=force))
            if path == "/api/search":
                q = (qs.get("q") or [""])[0]
                items = [] if state.offline_only else market_live.search_stocks(q)
                return self._send_json({"ok": True, "query": q, "items": items})
            if path in ("/api/tech", "/api/kline"):
                code = (qs.get("code") or [""])[0]
                period = (qs.get("period") or ["daily"])[0]
                src = (qs.get("source") or ["live"])[0]
                try:
                    return self._send_json(state.technical_view(code, period=period, source=src))
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            if path == "/api/port/health":
                return self._send_json(state.port_health())
            if path == "/api/doctor":
                net = (qs.get("network") or ["0"])[0] in ("1", "true", "yes")
                return self._send_json(doctor.run_doctor(state.runtime, check_network=net))
            return self._serve_static(path)

        def do_POST(self):
            path = urlparse(self.path).path
            body = self._read_json()
            try:
                if path == "/api/entry":
                    state.save_entry(body)
                    return self._send_json({"ok": True, "state": state.full_state()})
                if path == "/api/profile":
                    with state.lock:
                        state.profile = style_rpg.save_profile(state.runtime, body)
                        state._invalidate_market_cache()
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="profile_save",
                            args={"preset": state.profile["name"]},
                            ok=True, detail=str(state.profile["stats"]),
                        )
                    return self._send_json({"ok": True, "state": state.full_state()})
                if path == "/api/watchlist":
                    state.update_watchlist(str(body.get("action") or ""), str(body.get("code") or ""))
                    state._invalidate_market_cache()
                    return self._send_json({"ok": True, "state": state.full_state()})
                if path == "/api/notes":
                    notes = state.save_note(str(body.get("code") or ""), str(body.get("note") or ""))
                    return self._send_json({"ok": True, "notes": notes, "state": state.full_state()})
                if path == "/api/scan":
                    codes = body.get("codes") if isinstance(body.get("codes"), list) else None
                    rep = state.run_scan(codes, fast=bool(body.get("fast", True)))
                    return self._send_json({"ok": True, "scan": rep, "state": state.full_state()})
                if path == "/api/history/reset":
                    with state.lock:
                        sc = str(body.get("scenario") or "recent_60")
                        start_d = str(body.get("start_date") or "")
                        end_d = str(body.get("end_date") or "")
                        state.sim.reset(state.watchlist, scenario=sc, start_date=start_d, end_date=end_d)
                        state.last_compare = None
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="history_reset",
                            args={"scenario": sc, "source": state.sim.data_source},
                            ok=True,
                        )
                    return self._send_json({"ok": True, "state": state.full_state()})
                if path == "/api/history/step":
                    t0 = time.time()
                    with state.lock:
                        if state.is_stopped():
                            dsh_bridge.record_audit(
                                state.runtime, source="UI", tool="history_step",
                                ok=False, guard_verdict="blocked", detail="trade_stop_present",
                            )
                            return self._send_json({"ok": False, "error": "trade_stop_present"}, HTTPStatus.CONFLICT)
                        steps = max(1, min(260, int(body.get("days") or 1)))
                        ai = bool(body.get("ai_trade", False))
                        for _ in range(steps):
                            if state.sim.idx >= len(state.sim.dates) - 1:
                                break
                            state.sim.step(state.profile["stats"], ai_trade=ai)
                        snap = state.sim.snapshot(state.profile["stats"])
                        fired = dsh_bridge.evaluate_triggers(
                            state.runtime,
                            candidates=snap["candidates"],
                            positions=snap["positions"],
                            cooldown_s=0,
                        )
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="history_step",
                            args={"days": steps, "ai_trade": ai},
                            ok=True, duration_ms=int((time.time() - t0) * 1000),
                            detail=f"day={snap['date']} pnl={snap['account']['pnl_pct']}% fired={len(fired)}",
                        )
                    return self._send_json({"ok": True, "fired_triggers": fired, "state": state.full_state()})
                if path == "/api/history/compare":
                    t0 = time.time()
                    with state.lock:
                        cmp = state.sim.compare_presets(
                            state.profile["stats"],
                            custom_name=f"当前配置（{state.profile['name']}）",
                        )
                        state.last_compare = cmp
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="history_compare",
                            args={"scenario": state.sim.scenario, "source": state.sim.data_source},
                            ok=True, duration_ms=int((time.time() - t0) * 1000),
                            detail=f"compared {len(cmp['results'])} builds",
                        )
                    return self._send_json({"ok": True, "compare": cmp, "state": state.full_state()})
                if path == "/api/history/order":
                    with state.lock:
                        if state.is_stopped():
                            dsh_bridge.record_audit(
                                state.runtime, source="UI", tool="history_order",
                                ok=False, guard_verdict="blocked", detail="trade_stop_present",
                            )
                            return self._send_json({"ok": False, "error": "trade_stop_present"}, HTTPStatus.CONFLICT)
                        res = state.sim.place_order(
                            str(body.get("side") or ""),
                            str(body.get("code") or ""),
                            int(body.get("shares") or 0),
                            str(body.get("reason") or "手动历史模拟"),
                        )
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="history_order",
                            args={"side": body.get("side"), "code": body.get("code"), "shares": body.get("shares")},
                            ok=bool(res.get("ok")),
                            guard_verdict="pass" if res.get("ok") else "blocked",
                            detail=str(res.get("error") or "ok"),
                        )
                    return self._send_json({**res, "state": state.full_state()})
                if path == "/api/paper/order":
                    res = state.paper_order(
                        str(body.get("side") or ""),
                        str(body.get("code") or ""),
                        int(body.get("shares") or 0),
                        body.get("price"),
                        str(body.get("reason") or "本地纸面模拟"),
                    )
                    return self._send_json({**res, "state": state.full_state()})
                if path == "/api/triggers":
                    act = str(body.get("action") or "")
                    if act == "add":
                        item = dsh_bridge.add_trigger(
                            state.runtime,
                            code=str(body.get("code") or ""),
                            kind=str(body.get("kind") or ""),
                            threshold=float(body.get("threshold")),
                            note=str(body.get("note") or ""),
                        )
                        dsh_bridge.record_audit(
                            state.runtime, source="UI", tool="trigger_add",
                            args={"code": item["code"], "kind": item["kind"], "th": item["threshold"]},
                            ok=True,
                        )
                        return self._send_json({"ok": True, "rule": item, "state": state.full_state()})
                    if act == "remove":
                        dsh_bridge.remove_trigger(state.runtime, str(body.get("id") or ""))
                        dsh_bridge.record_audit(state.runtime, source="UI", tool="trigger_remove", args={"id": body.get("id")}, ok=True)
                        return self._send_json({"ok": True, "state": state.full_state()})
                    if act == "ack":
                        changed = dsh_bridge.ack_trigger_event(state.runtime, str(body.get("id") or ""))
                        dsh_bridge.record_audit(state.runtime, source="UI", tool="trigger_ack", args={"id": body.get("id")}, ok=changed)
                        return self._send_json({"ok": changed, "state": state.full_state()})
                    return self._send_json({"ok": False, "error": "invalid_trigger_action"}, HTTPStatus.BAD_REQUEST)
                if path == "/api/review/export":
                    out = state.export_review()
                    return self._send_json({"ok": True, "review": out, "state": state.full_state()})
                if path == "/api/dsh/command":
                    cmd = state.record_dsh_command(body)
                    return self._send_json({"ok": True, "command": cmd, "state": state.full_state()})
                if path == "/api/stop":
                    stop_f = state.runtime / KILL_SWITCH
                    stop_f.write_text(
                        json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "reason": str(body.get("reason") or "ui_emergency_stop")}, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    dsh_bridge.record_audit(
                        state.runtime, source="UI", tool="emergency_stop",
                        ok=True, guard_verdict="stop_engaged", detail="UI TRADE_STOP",
                    )
                    return self._send_json({"ok": True, "state": state.full_state()})
                if path == "/api/resume":
                    qs_p = parse_qs(urlparse(self.path).query)
                    qs_confirm = (qs_p.get("confirm") or [""])[0].lower() in ("1", "true", "yes")
                    if body.get("confirm") is not True and not qs_confirm:
                        return self._send_json({"ok": False, "error": "explicit_confirm_required"}, HTTPStatus.BAD_REQUEST)
                    stop_f = state.runtime / KILL_SWITCH
                    if stop_f.exists():
                        stop_f.unlink()
                    dsh_bridge.record_audit(
                        state.runtime, source="UI", tool="emergency_resume",
                        ok=True, detail="UI TRADE_STOP cleared",
                    )
                    return self._send_json({"ok": True, "state": state.full_state()})
                return self._send_json({"ok": False, "error": "not_found"}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                return self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)

    return Handler


def serve(*, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True, runtime: Path | None = None) -> None:
    state = AppState(runtime=runtime)
    server = ThreadingHTTPServer((host, int(port)), make_handler(state))
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"READY_PORT:{actual_port}", flush=True)
    print(f"DSH 专业盯盘与技术分析工作台已启动：{url}", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
