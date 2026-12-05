"""统一模拟盘端口抽象（BrokerAdapter）。

设计原则：
- 本项目不内置、不绑定、也不提供任何第三方券商客户端或网页爬虫；
- 所有模拟盘接入统一收敛为三类标准适配器：
  1. builtin_history : 内置历史模拟回测盘（支持真实前复权日线与离线剧本）
  2. local_paper     : 本地实时纸面模拟仓（腾讯实时报价 + 本地虚拟账本，遵循 T+1 / 100股）
  3. port_http       : 标准本地 HTTP 端口适配器（例如 127.0.0.1:9000），供用户对接任意外部模拟盘桥接服务
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import guardrails, history_sim, runtime_dir, trade_brief
from .execution import KILL_SWITCH

ENTRY_OPTIONS: list[dict[str, Any]] = [
    {
        "id": "builtin_history",
        "name": "历史模拟回测盘（内置）",
        "badge": "零配置回测",
        "desc": "基于真实 A 股前复权日线或内置剧本逐日推进，支持多流派 A/B 同场回测对比。",
    },
    {
        "id": "local_paper",
        "name": "本地实时纸面模拟仓（内置）",
        "badge": "实时报价·免接入",
        "desc": "直连腾讯实时快照 + 本地 100 万虚拟账本，严格执行 A 股 100 股整数倍与 T+1。",
    },
    {
        "id": "port_http",
        "name": "标准模拟盘端口接入（HTTP Port）",
        "badge": "仅留端口契约",
        "desc": "填写任意本地模拟盘适配服务的监听端口（如 127.0.0.1:9000），本项目不内置第三方客户端。",
    },
]

_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_entry_config(runtime: Path | None = None) -> dict[str, Any]:
    rt = Path(runtime) if runtime is not None else runtime_dir()
    path = rt / "entry-config.local.json"
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(d, dict) and d.get("mode") in {o["id"] for o in ENTRY_OPTIONS}:
            return {
                "mode": d["mode"],
                "host": str(d.get("host") or "127.0.0.1"),
                "port": int(d.get("port") or 9000),
                "timeout_s": float(d.get("timeout_s") or 8.0),
            }
    except (OSError, ValueError, TypeError):
        pass
    return {"mode": "builtin_history", "host": "127.0.0.1", "port": 9000, "timeout_s": 8.0}


def save_entry_config(payload: dict[str, Any], runtime: Path | None = None) -> dict[str, Any]:
    rt = Path(runtime) if runtime is not None else runtime_dir()
    rt.mkdir(parents=True, exist_ok=True)
    cur = load_entry_config(rt)
    mode = str(payload.get("mode") or cur["mode"])
    if mode not in {o["id"] for o in ENTRY_OPTIONS}:
        raise ValueError("invalid_entry_mode")
    host = str(payload.get("host", cur["host"])).strip() or "127.0.0.1"
    if host not in ("127.0.0.1", "localhost") and not host.startswith("127."):
        raise ValueError("port_broker_host_must_be_loopback")
    port = int(payload.get("port", cur["port"]))
    if not 1024 <= port <= 65535:
        raise ValueError("port_out_of_range_1024_65535")
    timeout_s = max(1.0, min(30.0, float(payload.get("timeout_s", cur["timeout_s"]))))
    cfg = {"mode": mode, "host": host, "port": port, "timeout_s": timeout_s}
    (rt / "entry-config.local.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return cfg


class PortBroker:
    """标准环回 HTTP 端口模拟盘客户端（仅遵循 docs/BROKER_PORT_SPEC.md 契约）。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 9000, timeout_s: float = 8.0):
        self.base_url = f"http://{host}:{int(port)}"
        self.timeout_s = float(timeout_s)

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = self.base_url + path
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with _DIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8", "replace")
                val = json.loads(raw)
                return val if isinstance(val, dict) else {"ok": False, "error": "invalid_json_object"}
        except urllib.error.URLError as exc:
            return {"ok": False, "error": f"port_unreachable: {exc.reason}"}
        except Exception as exc:
            return {"ok": False, "error": f"port_error: {type(exc).__name__}"}

    def health(self) -> dict[str, Any]:
        res = self._req("GET", "/health")
        return {"endpoint": self.base_url, **res}

    def account(self) -> dict[str, Any]:
        return self._req("GET", "/account")

    def orders(self) -> dict[str, Any]:
        return self._req("GET", "/orders")

    def deals(self) -> dict[str, Any]:
        return self._req("GET", "/deals")

    def place(self, *, side: str, code: str, quantity: int, note: str = "", dry_run: bool = True) -> dict[str, Any]:
        guardrails.check_stock_code(code)
        guardrails.check_quantity(quantity)
        return self._req("POST", "/order", {
            "side": side, "code": code, "quantity": int(quantity), "note": str(note)[:120], "dry_run": bool(dry_run)
        })

    def cancel(self, *, order_id: str, dry_run: bool = True) -> dict[str, Any]:
        return self._req("POST", "/cancel", {"order_id": str(order_id), "dry_run": bool(dry_run)})


class LocalPaperBroker:
    """本地实时纸面模拟仓：直连腾讯报价 + 本地 100 万虚拟账本（T+1 / 100股）。"""

    def __init__(self, runtime: Path | None = None):
        self.runtime = Path(runtime) if runtime is not None else runtime_dir()
        self.runtime.mkdir(parents=True, exist_ok=True)

    def _stopped(self) -> bool:
        return (self.runtime / KILL_SWITCH).exists()

    def health(self) -> dict[str, Any]:
        return {"ok": True, "mode": "local_paper", "stopped": self._stopped()}

    def account(self, *, stop_params: dict[str, Any] | None = None) -> dict[str, Any]:
        acc = history_sim.load_paper_account(self.runtime)
        pos_map = acc.get("positions") or {}
        codes = list(pos_map.keys())
        quotes = trade_brief.tencent_quotes(codes) if codes else {}
        mv = 0.0
        rows = []
        p = stop_params or {"hard_stop_stock_pct": -7.0, "hard_stop_20cm_pct": -10.0, "hard_stop_etf_pct": -6.0}
        for code, pos in pos_map.items():
            px = float((quotes.get(code) or {}).get("price") or pos.get("last_price") or pos.get("avg_cost") or 0.0)
            val = px * pos["shares"]
            mv += val
            pnl_pct = round((px / pos["avg_cost"] - 1) * 100, 2) if pos.get("avg_cost") else 0.0
            is_etf = code.startswith(("5", "15", "16"))
            is_20cm = code.startswith(("30", "688"))
            stop_line = p["hard_stop_etf_pct"] if is_etf else (p["hard_stop_20cm_pct"] if is_20cm else p["hard_stop_stock_pct"])
            rows.append({
                "code": code,
                "name": (quotes.get(code) or {}).get("name") or pos.get("name") or code,
                "shares": pos["shares"],
                "avg_cost": pos["avg_cost"],
                "price": px,
                "market_value": round(val, 2),
                "pnl_pct": pnl_pct,
                "stop_line_pct": stop_line,
                "dist_to_stop_pp": round(pnl_pct - stop_line, 2),
            })
        total = round(float(acc["cash"]) + mv, 2)
        for r in rows:
            r["weight_pct"] = round(r["market_value"] / total * 100, 1) if total > 0 else 0.0
        init_c = float(acc.get("initial_cash") or 1_000_000.0)
        return {
            "ok": True,
            "simulated": True,
            "account": {
                "total_assets": total,
                "cash": round(float(acc["cash"]), 2),
                "market_value": round(mv, 2),
                "equity_pct": round(mv / total * 100, 1) if total > 0 else 0.0,
                "pnl_amount": round(total - init_c, 2),
                "pnl_pct": round((total / init_c - 1) * 100, 2),
            },
            "positions": rows,
            "trades": list(reversed((acc.get("trades") or [])[-30:])),
        }

    def place(self, *, side: str, code: str, quantity: int, price: float | None = None, reason: str = "本地纸面模拟", dry_run: bool = False) -> dict[str, Any]:
        if self._stopped():
            return {"ok": False, "error": "trade_stop_present", "not_dispatched": True}
        code = guardrails.check_stock_code(code.strip())
        quantity = guardrails.check_quantity(quantity)
        q = trade_brief.tencent_quotes([code]).get(code) or {}
        px = float(price) if (price and price > 0) else float(q.get("price") or 0.0)
        if px <= 0:
            return {"ok": False, "error": "price_unavailable", "not_dispatched": True}
        if dry_run:
            return {"ok": True, "dry_run": True, "simulated": True,
                    "preview": {"side": side, "code": code, "quantity": quantity, "price": px, "reason": reason}}
        name = q.get("name") or history_sim.DEFAULT_CATALOG.get(code, {}).get("name") or code
        acc = history_sim.load_paper_account(self.runtime)
        today = time.strftime("%Y-%m-%d")
        pos_map = acc.setdefault("positions", {})
        if side == "buy":
            gross = px * quantity
            fee = max(5.0, gross * history_sim.COMMISSION_RATE)
            if gross + fee > acc["cash"]:
                return {"ok": False, "error": "insufficient_cash", "not_dispatched": True}
            acc["cash"] = round(acc["cash"] - gross - fee, 2)
            if code in pos_map:
                pos = pos_map[code]
                tot_cost = pos["avg_cost"] * pos["shares"] + gross + fee
                pos["shares"] += quantity
                pos["avg_cost"] = round(tot_cost / pos["shares"], 4)
                pos["last_price"] = px
                pos["locked_today"] = (pos.get("locked_today", 0) if pos.get("last_buy_day") == today else 0) + quantity
                pos["last_buy_day"] = today
            else:
                pos_map[code] = {
                    "name": name, "shares": quantity, "avg_cost": round((gross + fee) / quantity, 4),
                    "last_price": px, "locked_today": quantity, "last_buy_day": today,
                }
            rec = {"date": time.strftime("%Y-%m-%d %H:%M"), "side": "buy", "code": code, "name": name,
                   "price": px, "shares": quantity, "amount": round(gross, 2), "reason": reason[:100]}
            acc.setdefault("trades", []).append(rec)
            history_sim.save_paper_account(self.runtime, acc)
            return {"ok": True, "trade": rec}
        if side == "sell":
            pos = pos_map.get(code)
            if not pos:
                return {"ok": False, "error": "no_position", "not_dispatched": True}
            locked = pos.get("locked_today", 0) if pos.get("last_buy_day") == today else 0
            sellable = pos["shares"] - locked
            if quantity > sellable:
                return {"ok": False, "error": f"t_plus_1_locked_sellable_{sellable}", "not_dispatched": True}
            gross = px * quantity
            fee = max(5.0, gross * history_sim.COMMISSION_RATE) + gross * history_sim.STAMP_TAX_SELL
            pnl = round((px - pos["avg_cost"]) * quantity - fee, 2)
            acc["cash"] = round(acc["cash"] + gross - fee, 2)
            pos["shares"] -= quantity
            if pos["shares"] <= 0:
                pos_map.pop(code, None)
            rec = {"date": time.strftime("%Y-%m-%d %H:%M"), "side": "sell", "code": code, "name": name,
                   "price": px, "shares": quantity, "amount": round(gross, 2), "pnl": pnl, "reason": reason[:100]}
            acc.setdefault("trades", []).append(rec)
            history_sim.save_paper_account(self.runtime, acc)
            return {"ok": True, "trade": rec}
        return {"ok": False, "error": "invalid_side", "not_dispatched": True}
