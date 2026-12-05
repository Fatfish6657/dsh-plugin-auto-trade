"""给 DSH / LLM Agent 调用的高层交易工具封装。

所有只读查询免费放行；任何真实写入都必须经过：
- 仅限 owner 授权调用
- trade-mandate.local.json 启停与每日下单上限
- TRADE_STOP 急停文件
- A 股交易时段、100 股整数倍与合法板块代码护栏
- SQLite 单意图单次派发账本（unknown 永不自动重放）
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import brokers, execution, runtime_dir
from .reconcile import snapshot as normalize_snapshot


def _trade_dir(base: Path | None = None) -> Path:
    return Path(base) if base is not None else runtime_dir()


def _mandate(base: Path | None = None) -> dict:
    path = _trade_dir(base) / execution.DEFAULT_MANDATE
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def status(*, base: Path | None = None) -> dict:
    """查看当前交易模块是否已启用、是否处于急停状态以及每日下单上限。"""
    trade = _trade_dir(base)
    mandate = _mandate(trade)
    kill = trade / execution.KILL_SWITCH
    return {
        "enabled": bool(mandate.get("enabled")),
        "kill_switch": kill.exists(),
        "daily_limit": mandate.get("daily_order_limit") or mandate.get("max_orders_per_day"),
        "strategy_profile": mandate.get("strategy_profile"),
        "owner_only": True,
    }


def account_snapshot(payload: dict) -> dict:
    """将原始账户回包清洗为紧凑、脱敏的持仓与可用资金摘要。"""
    return normalize_snapshot(payload)


def place(
    side: str,
    code: str,
    quantity: int,
    *,
    caller: str,
    dry_run: bool = True,
    rationale: str = "",
    base: Path | None = None,
) -> dict:
    """提交一笔模拟盘委托（默认 dry_run=True，仅落影子账本不发单）。"""
    if caller != "owner":
        raise PermissionError("owner_only")
    trade = _trade_dir(base)
    mandate = _mandate(trade)
    if not mandate.get("enabled"):
        raise PermissionError("mandate_disabled")
    if (trade / execution.KILL_SWITCH).exists():
        raise PermissionError("kill_switch")

    adapter = execution.ExecutionAdapter(trade)
    try:
        cfg = brokers.load_entry_config(trade)
        if cfg["mode"] == "port_http":
            snap = brokers.PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"]).account()
        else:
            snap = brokers.LocalPaperBroker(trade).account()
        account = mandate.get("account") or snap.get("account") or "sim-default"
        if isinstance(account, dict):
            account = mandate.get("account") or "sim-default"
        result = adapter.place(
            account=account,
            account_snapshot=snap,
            side=side,
            stock_code=code,
            quantity=int(quantity),
            note=str(rationale)[:120],
            dry_run=bool(dry_run),
        )
    finally:
        adapter.close()
    return {"dry_run": bool(dry_run), "result": result}


def history(limit: int = 10, *, base: Path | None = None) -> list[dict]:
    """查询最近若干条本地意图账本记录。"""
    db = _trade_dir(base) / "trade-intents.sqlite3"
    if not db.exists():
        return []
    con = sqlite3.connect("file:" + str(db.resolve()).replace("\\", "/") + "?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT created, side, stock_code, quantity, state FROM intents"
            " ORDER BY rowid DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    return [{"at": r[0], "side": r[1], "code": r[2], "quantity": r[3], "state": r[4]} for r in rows]
