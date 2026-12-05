"""零依赖标准 MCP Server（JSON-RPC 2.0 over stdio）。

供 DeepSeek Harness (DSH) / Claude Code / Cursor / Antigravity 直接挂载：
    dsh-trade mcp

特性：
- 纯 Python 标准库实现，无需安装额外 mcp SDK；
- 每次工具调用自动写入 runtime/tool-audit.jsonl，供前端控制台实时观测；
- 所有写入严格遵守 TRADE_STOP、100 股整数倍与 dry_run 默认安全门禁。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from . import (
    __version__,
    brokers,
    dsh_bridge,
    execution,
    guardrails,
    research,
    runtime_dir,
    schedule,
    style_rpg,
    trade_brief,
)

PROTOCOL_VERSION = "2024-11-05"

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "trade_status",
        "description": "查看模拟盘入口配置、TRADE_STOP急停状态、A股开盘时段、待处理触发器告警数与最近意图统计。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "trade_brief_fast",
        "description": "2秒并发直连快扫观察池（腾讯前复权日线+新浪5分钟+15只行业ETF宽度代理），按当前RPG属性打分排序并自动评估条件触发器。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "codes": {"type": "array", "items": {"type": "string"}, "description": "可选6位代码列表；为空则扫描观察池"},
            },
        },
    },
    {
        "name": "trade_watchlist",
        "description": "管理观察池（action=list/add/remove），实时写入 research-policy.local.json。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "remove"]},
                "code": {"type": "string", "description": "6位A股或ETF代码（add/remove时必填）"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "trade_style_profile",
        "description": "查询或修改 RPG 六维属性加点（aggression/momentum/discipline/focus/agility/filter）或切换职业流派预设。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set"]},
                "preset": {"type": "string", "description": "可选：berserker / sniper / quant_flash / turtle / custom"},
                "stats": {"type": "object", "description": "可选：1..10 的六维属性字典"},
                "custom_note": {"type": "string", "description": "可选：附加作战备注"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "trade_account",
        "description": "按当前配置的模拟盘入口（local_paper 或 port_http）读取账户资金与持仓快照。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "trade_place_order",
        "description": "通过安全护栏提交一笔模拟盘委托。默认 dry_run=true 仅演练；显式传 dry_run=false 才真实派发到当前模拟盘入口。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "side": {"type": "string", "enum": ["buy", "sell"]},
                "code": {"type": "string"},
                "quantity": {"type": "integer", "description": "100股整数倍"},
                "note": {"type": "string", "description": "下单依据三行（依据/失效位/仓位）"},
                "dry_run": {"type": "boolean", "default": True},
            },
            "required": ["side", "code", "quantity"],
        },
    },
    {
        "name": "trade_triggers",
        "description": "管理条件告警触发器与待处理告警事件（action=list/add/remove/ack）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "add", "remove", "ack"]},
                "code": {"type": "string"},
                "kind": {"type": "string", "enum": ["price_above", "price_below", "score_above", "dist_stop_below"]},
                "threshold": {"type": "number"},
                "note": {"type": "string"},
                "id": {"type": "string", "description": "trigger_id 或 event_id（remove/ack时必填）"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "trade_audit_tail",
        "description": "读取最近的工具调用与护栏拦截审计记录（tool-audit.jsonl）。",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "default": 20}},
        },
    },
    {
        "name": "trade_emergency_stop",
        "description": "触发 TRADE_STOP 急停或查询急停状态（解除急停必须显式传 action=resume 且 confirm=true）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "stop", "resume"]},
                "reason": {"type": "string"},
                "confirm": {"type": "boolean"},
            },
            "required": ["action"],
        },
    },
]


def _load_watchlist(rt: Path) -> list[str]:
    p = rt / "research-policy.local.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        return [str(c).strip()[-6:] for c in (d.get("universe") or []) if isinstance(c, str) and len(c.strip()) >= 6]
    except (OSError, ValueError):
        return ["588000", "159915", "510300", "688981", "000823"]


def _save_watchlist(rt: Path, codes: list[str]) -> list[str]:
    clean = list(dict.fromkeys(codes))[:24]
    p = rt / "research-policy.local.json"
    try:
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict):
            doc = {}
    except (OSError, ValueError):
        doc = {"account": "sim-main", "enabled": True, "not_before": 0, "approved_weights_sha256": research.WEIGHT_REVIEW_HASH}
    doc["universe"] = clean
    doc["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return clean


def dispatch_tool(name: str, args: dict[str, Any] | None, *, runtime: Path | None = None, source: str = "mcp") -> dict[str, Any]:
    rt = Path(runtime) if runtime is not None else runtime_dir()
    rt.mkdir(parents=True, exist_ok=True)
    args = args if isinstance(args, dict) else {}
    t0 = time.monotonic()
    ok = True
    guard_verdict = "pass"
    detail = ""

    try:
        if name == "trade_status":
            now = time.time()
            stopped = (rt / execution.KILL_SWITCH).exists()
            pending = [e for e in dsh_bridge.list_trigger_events(rt, 50) if e.get("state") == "pending"]
            res = {
                "ok": True,
                "stopped": stopped,
                "entry": brokers.load_entry_config(rt),
                "session": {"open": schedule.is_open(now), "trading_day": schedule.is_trading_day(now)},
                "watchlist_count": len(_load_watchlist(rt)),
                "pending_triggers": len(pending),
            }
        elif name == "trade_brief_fast":
            codes = args.get("codes") or _load_watchlist(rt)
            prof = style_rpg.load_profile(rt)
            rep = trade_brief.build([str(c)[-6:] for c in codes], want_news=False, fast=True)
            ratio = (rep.get("gates", {}).get("G1_verdict") or {}).get("ratio")
            rescored = [style_rpg.score_candidate(c, prof["stats"], breadth_ratio=ratio) for c in rep.get("candidates") or []]
            rescored.sort(key=lambda c: (0 if c["verdict"] != "BLOCK" else 1, -c["score"], c["code"]))
            rep["candidates"] = rescored
            fired = dsh_bridge.evaluate_triggers(rt, candidates=rescored)
            res = {"ok": True, "profile": prof["name"], "fired_triggers": fired, "report": rep}
            detail = f"scanned {len(rescored)} codes, fired {len(fired)} triggers"
        elif name == "trade_watchlist":
            act = args.get("action")
            cur = _load_watchlist(rt)
            if act == "list":
                res = {"ok": True, "watchlist": cur}
            elif act == "add":
                code = guardrails.check_stock_code(str(args.get("code") or "").strip())
                nxt = _save_watchlist(rt, cur + [code])
                res = {"ok": True, "watchlist": nxt}
            elif act == "remove":
                code = str(args.get("code") or "").strip()[-6:]
                nxt = [x for x in cur if x != code]
                if not nxt:
                    raise ValueError("watchlist_cannot_be_empty")
                res = {"ok": True, "watchlist": _save_watchlist(rt, nxt)}
            else:
                raise ValueError("invalid_watchlist_action")
        elif name == "trade_style_profile":
            if args.get("action") == "set":
                prof = style_rpg.save_profile(rt, args)
                res = {"ok": True, "profile": prof}
            else:
                res = {"ok": True, "profile": style_rpg.load_profile(rt)}
        elif name == "trade_account":
            cfg = brokers.load_entry_config(rt)
            if cfg["mode"] == "port_http":
                res = brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"]).account()
            else:
                prof = style_rpg.load_profile(rt)
                res = brokers.LocalPaperBroker(rt).account(stop_params=prof["params"])
        elif name == "trade_place_order":
            if (rt / execution.KILL_SWITCH).exists():
                ok = False
                guard_verdict = "blocked_stop"
                detail = "TRADE_STOP active"
                res = {"ok": False, "error": "trade_stop_present", "not_dispatched": True}
            else:
                side = str(args.get("side") or "").lower()
                code = guardrails.check_stock_code(str(args.get("code") or "").strip())
                qty = guardrails.check_quantity(int(args.get("quantity") or 0))
                note = str(args.get("note") or "")
                dry = bool(args.get("dry_run", True))
                cfg = brokers.load_entry_config(rt)
                if cfg["mode"] == "port_http":
                    res = brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"]).place(
                        side=side, code=code, quantity=qty, note=note, dry_run=dry
                    )
                else:
                    res = brokers.LocalPaperBroker(rt).place(
                        side=side, code=code, quantity=qty, reason=note or "MCP模拟委托", dry_run=dry
                    )
                ok = bool(res.get("ok"))
                if not ok:
                    guard_verdict = "blocked_guardrail"
                    detail = str(res.get("error") or "")
                else:
                    detail = f"{'dry_run' if dry else 'live'} {side} {code} x{qty}"
        elif name == "trade_triggers":
            act = args.get("action")
            if act == "list":
                res = {
                    "ok": True,
                    "rules": dsh_bridge.list_triggers(rt),
                    "events": dsh_bridge.list_trigger_events(rt, 30),
                }
            elif act == "add":
                item = dsh_bridge.add_trigger(
                    rt,
                    code=str(args.get("code") or ""),
                    kind=str(args.get("kind") or ""),
                    threshold=float(args.get("threshold")),
                    note=str(args.get("note") or ""),
                )
                res = {"ok": True, "trigger": item}
            elif act == "remove":
                res = {"ok": True, "rules": dsh_bridge.remove_trigger(rt, str(args.get("id") or ""))}
            elif act == "ack":
                res = {"ok": dsh_bridge.ack_trigger_event(rt, str(args.get("id") or ""))}
            else:
                raise ValueError("invalid_trigger_action")
        elif name == "trade_audit_tail":
            res = {"ok": True, "audit": dsh_bridge.read_audit(rt, int(args.get("limit") or 20))}
        elif name == "trade_emergency_stop":
            act = args.get("action")
            stop_file = rt / execution.KILL_SWITCH
            if act == "stop":
                stop_file.write_text(
                    json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "reason": str(args.get("reason") or "mcp_stop")}, ensure_ascii=False),
                    encoding="utf-8",
                )
                guard_verdict = "stop_triggered"
                res = {"ok": True, "stopped": True}
            elif act == "resume":
                if args.get("confirm") is not True:
                    ok = False
                    guard_verdict = "blocked_guardrail"
                    res = {"ok": False, "error": "explicit_confirm_required"}
                else:
                    if stop_file.exists():
                        stop_file.unlink()
                    res = {"ok": True, "stopped": False}
            else:
                res = {"ok": True, "stopped": stop_file.exists()}
        else:
            ok = False
            guard_verdict = "unknown_tool"
            res = {"ok": False, "error": f"unknown_tool:{name}"}
    except Exception as exc:
        ok = False
        guard_verdict = "error"
        detail = f"{type(exc).__name__}: {exc}"
        res = {"ok": False, "error": detail}

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    dsh_bridge.record_audit(
        rt,
        source=source,
        tool=name,
        args=args,
        ok=ok,
        duration_ms=elapsed_ms,
        guard_verdict=guard_verdict,
        detail=detail,
    )
    return res


def handle_rpc(message: dict[str, Any], *, runtime: Path | None = None) -> dict[str, Any] | None:
    req_id = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "dsh-auto-trade", "version": __version__},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SPECS}}
    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        out = dispatch_tool(tname, targs, runtime=runtime, source="MCP")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                "isError": not bool(out.get("ok", False)),
            },
        }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(*, runtime: Path | None = None) -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        resp = handle_rpc(msg, runtime=runtime)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


serve = serve_stdio
