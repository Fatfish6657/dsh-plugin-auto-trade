"""DSH 自动交易插件统一命令行入口（dsh-trade / python -m dsh_auto_trade.cli）。

纯端口契约架构：不内置、不绑定任何第三方券商客户端或网页爬虫，
所有指令统一记录到 runtime/tool-audit.jsonl 供 DSH 与前端控制台共享观测。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import (
    brokers,
    doctor,
    dsh_bridge,
    mcp_server,
    research,
    research_worker,
    runtime_dir,
    schedule,
    style_rpg,
    trade_brief,
)
from .execution import ExecutionAdapter, KILL_SWITCH


def _dump(payload) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


def _active_broker(rt: Path):
    cfg = brokers.load_entry_config(rt)
    if cfg["mode"] == "port_http":
        return cfg["mode"], brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"])
    return cfg["mode"], brokers.LocalPaperBroker(rt)


def _cmd_brief(args) -> int:
    t0 = time.time()
    rt = runtime_dir()
    codes = [c.strip()[-6:] for c in (args.codes or "").replace("；", ",").split(",") if c.strip()]
    if args.universe or not codes:
        codes = trade_brief.universe_codes()
    if not codes:
        print("没有候选代码：请传 --codes 588000,688981 或在 research-policy.local.json 中配置 universe", file=sys.stderr)
        return 2
    rep = trade_brief.build(codes, want_news=not args.no_news, fast=args.fast, top_detail=args.top_detail)
    dsh_bridge.record_audit(
        rt, source="CLI", tool="brief",
        args={"count": len(codes), "fast": args.fast},
        ok=True, duration_ms=int((time.time() - t0) * 1000),
        detail=f"scanned {len(rep.get('candidates') or [])} candidates",
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else trade_brief.render(rep))
    return 0


def _cmd_status(_args) -> int:
    trade = runtime_dir()
    trade.mkdir(parents=True, exist_ok=True)
    adapter = ExecutionAdapter(trade)
    try:
        value = adapter.status()
    finally:
        adapter.close()
    now = time.time()
    value["runtime_dir"] = str(trade)
    value["entry"] = brokers.load_entry_config(trade)
    value["pending_triggers"] = sum(
        1 for e in dsh_bridge.list_trigger_events(trade, 50) if e.get("state") == "pending"
    )
    value["session"] = {
        "open": schedule.is_open(now),
        "next_open_seconds": schedule.next_open(now),
        "trading_day": schedule.is_trading_day(now),
    }
    return _dump(value)


def _cmd_stop(args) -> int:
    trade = runtime_dir()
    trade.mkdir(parents=True, exist_ok=True)
    stop_file = trade / KILL_SWITCH
    stop_file.write_text(
        json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "reason": args.reason}, ensure_ascii=False),
        encoding="utf-8",
    )
    dsh_bridge.record_audit(
        trade, source="CLI", tool="stop", args={"reason": args.reason},
        ok=True, guard_verdict="stop_engaged", detail="TRADE_STOP engaged",
    )
    return _dump({
        "stopped": True,
        "reason": args.reason,
        "paused_components": ["order_execution", "background_research_sampling"],
        "resume_hint": "dsh-trade resume --confirm",
    })


def _cmd_resume(args) -> int:
    trade = runtime_dir()
    if not args.confirm:
        dsh_bridge.record_audit(
            trade, source="CLI", tool="resume", ok=False,
            guard_verdict="blocked", detail="explicit_confirm_required",
        )
        print(json.dumps({"resumed": False, "error": "explicit_confirm_required"}, ensure_ascii=False))
        return 2
    stop_file = trade / KILL_SWITCH
    if stop_file.exists():
        stop_file.unlink()
    dsh_bridge.record_audit(
        trade, source="CLI", tool="resume", ok=True, detail="TRADE_STOP cleared",
    )
    return _dump({"resumed": True})


def _cmd_account(_args) -> int:
    rt = runtime_dir()
    mode, brk = _active_broker(rt)
    out = brk.account()
    return _dump({"entry_mode": mode, **out})


def _cmd_orders(_args) -> int:
    rt = runtime_dir()
    mode, brk = _active_broker(rt)
    if mode == "port_http":
        return _dump({"entry_mode": mode, **brk.orders()})
    return _dump({"entry_mode": mode, "ok": True, "orders": [], "note": "本地纸面模拟仓即时成交，无挂单队列"})


def _cmd_deals(_args) -> int:
    rt = runtime_dir()
    mode, brk = _active_broker(rt)
    if mode == "port_http":
        return _dump({"entry_mode": mode, **brk.deals()})
    acc = brk.account()
    return _dump({"entry_mode": mode, "ok": True, "deals": acc.get("trades") or []})


def _cmd_port_health(_args) -> int:
    rt = runtime_dir()
    cfg = brokers.load_entry_config(rt)
    res = brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"]).health()
    return _dump({"entry": cfg, "health": res})


def _cmd_place(args) -> int:
    t0 = time.time()
    trade = runtime_dir()
    adapter = ExecutionAdapter(trade)
    try:
        mandate = adapter.mandate() or {}
        account = mandate.get("account") or "sim-default"
        mode, brk = _active_broker(trade)
        snap = brk.account() if args.send else {"simulated": True, "entry_mode": mode}
        row = adapter.place(
            account=account,
            account_snapshot=snap,
            side=args.side,
            stock_code=args.code,
            quantity=args.qty,
            dry_run=not args.send,
            note=args.note or "",
        )
    finally:
        adapter.close()
    ok = row.get("state") not in ("rejected", "failed")
    dsh_bridge.record_audit(
        trade, source="CLI", tool="place",
        args={"side": args.side, "code": args.code, "qty": args.qty, "send": args.send},
        ok=ok, duration_ms=int((time.time() - t0) * 1000),
        guard_verdict="pass" if ok else "blocked",
        detail=str(row.get("reason") or row.get("state") or ""),
    )
    return _dump({"dry_run": not args.send, "intent": row})


def _cmd_cancel(args) -> int:
    t0 = time.time()
    trade = runtime_dir()
    adapter = ExecutionAdapter(trade)
    try:
        mode, brk = _active_broker(trade)
        snap = brk.account() if args.send else {"simulated": True, "entry_mode": mode}
        row = adapter.cancel(order_id=args.order_id, dry_run=not args.send, account_snapshot=snap)
    finally:
        adapter.close()
    ok = row.get("state") not in ("rejected", "failed")
    dsh_bridge.record_audit(
        trade, source="CLI", tool="cancel",
        args={"order_id": args.order_id, "send": args.send},
        ok=ok, duration_ms=int((time.time() - t0) * 1000),
        guard_verdict="pass" if ok else "blocked",
        detail=str(row.get("reason") or row.get("state") or ""),
    )
    return _dump({"dry_run": not args.send, "intent": row})


def _cmd_triggers(args) -> int:
    rt = runtime_dir()
    act = args.action
    if act == "list":
        return _dump({"rules": dsh_bridge.list_triggers(rt), "kinds": dsh_bridge.TRIGGER_KINDS})
    if act == "events":
        return _dump({"events": dsh_bridge.list_trigger_events(rt, limit=args.limit)})
    if act == "add":
        if not args.code or not args.kind or args.threshold is None:
            print("add requires --code, --kind, --threshold", file=sys.stderr)
            return 2
        item = dsh_bridge.add_trigger(rt, code=args.code, kind=args.kind, threshold=args.threshold, note=args.note or "")
        dsh_bridge.record_audit(rt, source="CLI", tool="triggers.add", args={"code": item["code"], "kind": item["kind"]}, ok=True)
        return _dump({"ok": True, "rule": item})
    if act == "remove":
        if not args.id:
            print("remove requires --id", file=sys.stderr)
            return 2
        rows = dsh_bridge.remove_trigger(rt, args.id)
        return _dump({"ok": True, "rules": rows})
    if act == "ack":
        if not args.id:
            print("ack requires --id", file=sys.stderr)
            return 2
        changed = dsh_bridge.ack_trigger_event(rt, args.id)
        return _dump({"ok": changed, "event_id": args.id})
    return 2


def _cmd_audit(args) -> int:
    return _dump({"audit": dsh_bridge.read_audit(runtime_dir(), limit=args.limit)})


def _cmd_review(_args) -> int:
    rt = runtime_dir()
    mode, brk = _active_broker(rt)
    prof = style_rpg.load_profile(rt)
    acc = brk.account(stop_params=prof["params"]) if hasattr(brk, "account") and mode != "port_http" else brk.account()
    out = dsh_bridge.export_review_markdown(
        rt,
        entry_mode=mode,
        profile=prof,
        account_view=acc,
        audit_rows=dsh_bridge.read_audit(rt, 40),
        trigger_events=dsh_bridge.list_trigger_events(rt, 30),
    )
    dsh_bridge.record_audit(rt, source="CLI", tool="review_export", ok=True, detail=out["path"])
    return _dump({"ok": True, "path": out["path"], "preview_lines": out["markdown"].splitlines()[:20]})


def _cmd_doctor(args) -> int:
    res = doctor.run_doctor(runtime_dir(), check_network=args.network)
    _dump(res)
    return 0 if res["ok"] else 1


def _cmd_collect(args) -> int:
    if args.runtime is None or args.kind is None or args.at is None or not 1 <= len(args.symbols or []) <= research_worker.MAX_UNIVERSE:
        print("collector requires --runtime, --kind, --at and 1..24 --symbols", file=sys.stderr)
        return 2
    data = research.collect(args.runtime, args.symbols, kind=args.kind, now=args.at)
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="dsh-trade", description="DSH A股模拟盘自动交易插件 CLI（纯端口契约 + MCP）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_brief = sub.add_parser("brief", help="盯盘简报与动量打分（支持 --fast 盘中秒扫）")
    p_brief.add_argument("--codes", default="")
    p_brief.add_argument("--universe", action="store_true")
    p_brief.add_argument("--fast", action="store_true")
    p_brief.add_argument("--top-detail", type=int, default=5)
    p_brief.add_argument("--json", action="store_true")
    p_brief.add_argument("--no-news", action="store_true")
    p_brief.set_defaults(fn=_cmd_brief)

    sub.add_parser("status", help="查看急停、入口端口、待处理触发器与交易时段").set_defaults(fn=_cmd_status)

    p_stop = sub.add_parser("stop", help="立即触发 TRADE_STOP 急停")
    p_stop.add_argument("--reason", default="owner_request")
    p_stop.set_defaults(fn=_cmd_stop)

    p_resume = sub.add_parser("resume", help="解除 TRADE_STOP 急停（需显式 --confirm）")
    p_resume.add_argument("--confirm", action="store_true")
    p_resume.set_defaults(fn=_cmd_resume)

    sub.add_parser("account", help="读取当前模拟盘入口的资金与持仓快照").set_defaults(fn=_cmd_account)
    sub.add_parser("orders", help="读取当前模拟盘入口的当日委托").set_defaults(fn=_cmd_orders)
    sub.add_parser("deals", help="读取当前模拟盘入口的当日成交").set_defaults(fn=_cmd_deals)
    sub.add_parser("port-health", help="探测已配置的本地 HTTP 模拟盘端口连通性").set_defaults(fn=_cmd_port_health)
    sub.add_parser("weights", help="输出当前研究权重合同与 SHA-256 摘要").set_defaults(
        fn=lambda _a: _dump({**research.WEIGHT_CONTRACT, "review_digest": research.WEIGHT_REVIEW_HASH})
    )

    p_place = sub.add_parser("place", help="提交模拟委托（默认 dry-run 演练，加 --send 才真实派发）")
    p_place.add_argument("side", choices=("buy", "sell"))
    p_place.add_argument("code")
    p_place.add_argument("qty", type=int)
    p_place.add_argument("--note", default="")
    p_place.add_argument("--send", action="store_true")
    p_place.set_defaults(fn=_cmd_place)

    p_cancel = sub.add_parser("cancel", help="撤销模拟委托（默认 dry-run，加 --send 才真实撤单）")
    p_cancel.add_argument("--order-id", required=True)
    p_cancel.add_argument("--send", action="store_true")
    p_cancel.set_defaults(fn=_cmd_cancel)

    p_trg = sub.add_parser("triggers", help="管理条件告警触发器与待处理事件流")
    p_trg.add_argument("action", choices=("list", "add", "remove", "events", "ack"))
    p_trg.add_argument("--code", default="")
    p_trg.add_argument("--kind", choices=tuple(dsh_bridge.TRIGGER_KINDS), default=None)
    p_trg.add_argument("--threshold", type=float, default=None)
    p_trg.add_argument("--note", default="")
    p_trg.add_argument("--id", default="")
    p_trg.add_argument("--limit", type=int, default=30)
    p_trg.set_defaults(fn=_cmd_triggers)

    p_aud = sub.add_parser("audit", help="查看统一工具调用审计流（CLI/MCP/UI）")
    p_aud.add_argument("--limit", type=int, default=30)
    p_aud.set_defaults(fn=_cmd_audit)

    sub.add_parser("review", help="一键导出标准化 Markdown 收盘复盘报告").set_defaults(fn=_cmd_review)

    p_doc = sub.add_parser("doctor", help="一键诊断环境、护栏、日历、端口与直连行情")
    p_doc.add_argument("--network", action="store_true", help="同时测试直连腾讯行情通道")
    p_doc.set_defaults(fn=_cmd_doctor)

    sub.add_parser("mcp", help="启动零依赖标准 MCP Server（stdio JSON-RPC 2.0）").set_defaults(
        fn=lambda _a: (mcp_server.serve() or 0)
    )

    p_col = sub.add_parser("_collect", help="内部研究采样入口")
    p_col.add_argument("--runtime", type=Path)
    p_col.add_argument("--kind", choices=tuple(research.WEIGHTS))
    p_col.add_argument("--at", type=int)
    p_col.add_argument("--symbols", nargs="+")
    p_col.set_defaults(fn=_cmd_collect)

    p_ui = sub.add_parser("ui", help="启动可视化交易工作台（默认专业视图，一键切换漫格皮肤）")
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=8765)
    p_ui.add_argument("--no-open", action="store_true")
    p_ui.set_defaults(
        fn=lambda a: (
            __import__("dsh_auto_trade.ui_server", fromlist=["serve"]).serve(
                host=a.host, port=a.port, open_browser=not a.no_open
            )
            or 0
        )
    )

    args = parser.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
