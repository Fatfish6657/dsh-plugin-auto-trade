"""DSH 双向可观测闭环：统一工具审计流 + 条件告警触发器 + 复盘导出。

设计目标：
- 让 CLI、MCP Server、可视化控制台共用同一条只读审计流 `tool-audit.jsonl`；
- 支持条件告警触发器（价格突破、跌破支撑、动量评分达标、止损悬崖余量告警），
  触发后写入 `trigger-events.jsonl` 供 DSH 拉取决策（只告警、不自动偷下单）；
- 一键导出标准化 Markdown 复盘报告，直接喂给 DSH 做次日计划。
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from . import guardrails, runtime_dir

TRIGGER_KINDS = {
    "price_above": "价格突破 ≥",
    "price_below": "价格跌破 ≤",
    "score_above": "动量评分 ≥",
    "dist_stop_below": "距硬止损余量 ≤ (pp)",
}


def _rt(runtime: Path | None) -> Path:
    p = Path(runtime) if runtime is not None else runtime_dir()
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------ Audit Stream
def record_audit(
    runtime: Path | None,
    *,
    source: str,
    tool: str,
    args: dict[str, Any] | None = None,
    ok: bool,
    duration_ms: int = 0,
    guard_verdict: str = "pass",
    detail: str = "",
) -> dict[str, Any]:
    rt = _rt(runtime)
    rec = {
        "id": "aud-" + uuid.uuid4().hex[:10],
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": str(source)[:24],
        "tool": str(tool)[:64],
        "args": {str(k): str(v)[:60] for k, v in (args or {}).items()},
        "ok": bool(ok),
        "duration_ms": int(max(0, duration_ms)),
        "guard_verdict": str(guard_verdict)[:40],
        "detail": str(detail)[:200],
    }
    with (rt / "tool-audit.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_audit(runtime: Path | None, limit: int = 40) -> list[dict[str, Any]]:
    path = _rt(runtime) / "tool-audit.jsonl"
    if not path.is_file():
        return []
    rows = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, int(limit)):]:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    return list(reversed(rows))


# ------------------------------------------------------------------ Conditional Triggers
def _triggers_path(runtime: Path | None) -> Path:
    return _rt(runtime) / "triggers.local.json"


def _events_path(runtime: Path | None) -> Path:
    return _rt(runtime) / "trigger-events.jsonl"


def list_triggers(runtime: Path | None) -> list[dict[str, Any]]:
    path = _triggers_path(runtime)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_triggers(runtime: Path | None, rows: list[dict[str, Any]]) -> None:
    _triggers_path(runtime).write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def add_trigger(
    runtime: Path | None,
    *,
    code: str,
    kind: str,
    threshold: float,
    note: str = "",
) -> dict[str, Any]:
    valid_code = guardrails.check_stock_code(str(code).strip())
    if kind not in TRIGGER_KINDS:
        raise ValueError("invalid_trigger_kind")
    val = float(threshold)
    rows = list_triggers(runtime)
    item = {
        "id": "trg-" + uuid.uuid4().hex[:8],
        "code": valid_code,
        "kind": kind,
        "kind_label": TRIGGER_KINDS[kind],
        "threshold": val,
        "note": str(note or "")[:120],
        "enabled": True,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "last_fired_at": None,
    }
    rows.append(item)
    _save_triggers(runtime, rows)
    return item


def remove_trigger(runtime: Path | None, trigger_id: str) -> list[dict[str, Any]]:
    rows = [r for r in list_triggers(runtime) if r.get("id") != trigger_id]
    _save_triggers(runtime, rows)
    return rows


def list_trigger_events(runtime: Path | None, limit: int = 30) -> list[dict[str, Any]]:
    path = _events_path(runtime)
    if not path.is_file():
        return []
    rows = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, int(limit)):]:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            continue
    return list(reversed(rows))


def ack_trigger_event(runtime: Path | None, event_id: str) -> bool:
    path = _events_path(runtime)
    if not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    changed = False
    out = []
    for ln in lines:
        try:
            obj = json.loads(ln)
            if obj.get("id") == event_id and obj.get("state") != "acked":
                obj["state"] = "acked"
                obj["acked_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                changed = True
            out.append(json.dumps(obj, ensure_ascii=False))
        except ValueError:
            continue
    if changed:
        path.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")
    return changed


def evaluate_triggers(
    runtime: Path | None,
    *,
    candidates: list[dict[str, Any]],
    positions: list[dict[str, Any]] | None = None,
    cooldown_s: int = 300,
) -> list[dict[str, Any]]:
    """根据当前快扫/模拟候选与持仓状态评估全部条件触发器，命中则写入待处理事件流。"""
    rules = list_triggers(runtime)
    if not rules:
        return []
    cand_by = {str(c.get("code")): c for c in candidates or ()}
    pos_by = {str(p.get("code")): p for p in positions or ()}
    now_ts = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    fired: list[dict[str, Any]] = []
    mutated = False

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        last_ts = rule.get("last_fired_epoch") or 0
        if now_ts - last_ts < cooldown_s:
            continue
        code = rule["code"]
        kind = rule["kind"]
        th = float(rule["threshold"])
        c = cand_by.get(code) or {}
        p = pos_by.get(code) or {}

        hit = False
        observed = None
        if kind == "price_above" and isinstance(c.get("price"), (int, float)):
            observed = float(c["price"])
            hit = observed >= th
        elif kind == "price_below" and isinstance(c.get("price"), (int, float)):
            observed = float(c["price"])
            hit = observed <= th
        elif kind == "score_above" and isinstance(c.get("score"), (int, float)):
            observed = float(c["score"])
            hit = observed >= th
        elif kind == "dist_stop_below" and isinstance(p.get("dist_to_stop_pp"), (int, float)):
            observed = float(p["dist_to_stop_pp"])
            hit = observed <= th

        if hit:
            ev = {
                "id": "tev-" + uuid.uuid4().hex[:10],
                "ts": now_str,
                "trigger_id": rule["id"],
                "code": code,
                "name": c.get("name") or p.get("name") or code,
                "kind": kind,
                "kind_label": TRIGGER_KINDS.get(kind, kind),
                "threshold": th,
                "observed": observed,
                "note": rule.get("note") or "",
                "state": "pending",
            }
            with _events_path(runtime).open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
            rule["last_fired_at"] = now_str
            rule["last_fired_epoch"] = int(now_ts)
            mutated = True
            fired.append(ev)

    if mutated:
        _save_triggers(runtime, rules)
    return fired


# ------------------------------------------------------------------ Review Export
def export_review_markdown(
    runtime: Path | None,
    *,
    entry_mode: str,
    profile: dict[str, Any],
    account_view: dict[str, Any],
    audit_rows: list[dict[str, Any]],
    trigger_events: list[dict[str, Any]],
) -> dict[str, str]:
    rt = _rt(runtime)
    acc = account_view.get("account") or {}
    positions = account_view.get("positions") or []
    trades = account_view.get("trades") or []
    stats = profile.get("stats") or {}
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        f"# 模拟盘结构化复盘报告（{ts}）",
        "",
        f"- **模拟盘入口**：`{entry_mode}`",
        f"- **当前流派**：{profile.get('name')}（`ATK={stats.get('aggression')} / SPD={stats.get('momentum')} / DEF={stats.get('discipline')} / CRIT={stats.get('focus')} / AGI={stats.get('agility')} / WIS={stats.get('filter')}`）",
        f"- **总资产**：`{acc.get('total_assets', 0):,.2f}` | **可用现金**：`{acc.get('cash', 0):,.2f}` | **权益仓位**：`{acc.get('equity_pct', 0)}%`",
        f"- **累计盈亏**：`{acc.get('pnl_pct', 0):+.2f}%`（`{acc.get('pnl_amount', 0):+,.2f}`） | **最大回撤**：`{acc.get('max_drawdown_pct', 0)}%`",
        "",
        "## 当前持仓",
    ]
    if positions:
        lines.append("| 代码 | 名称 | 股数 | 成本 | 现价 | 仓位 | 盈亏% | 距硬止损余量 |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for p in positions:
            lines.append(
                f"| {p['code']} | {p['name']} | {p['shares']} | {p['avg_cost']} | {p['price']} | {p['weight_pct']}% | {p['pnl_pct']:+.2f}% | {p['dist_to_stop_pp']:+.2f}pp |"
            )
    else:
        lines.append("- 当前空仓。")

    lines.extend(["", "## 近期模拟成交（最多 15 笔）"])
    if trades:
        for t in trades[:15]:
            pnl = f" | 盈亏 `{t['pnl']:+,.2f}`" if "pnl" in t else ""
            lines.append(f"- `{t['date']}` **[{t['side'].upper()}]** `{t['code']}` {t.get('name','')} {t['shares']}股 @ `{t['price']}` — {t.get('reason','')}{pnl}")
    else:
        lines.append("- 暂无成交记录。")

    pending_ev = [e for e in trigger_events if e.get("state") == "pending"]
    blocked_aud = [a for a in audit_rows if a.get("guard_verdict") != "pass"]
    lines.extend([
        "",
        "## 护栏审计与告警摘要",
        f"- 最近工具调用记录：`{len(audit_rows)}` 条，其中护栏拦截/异常：`{len(blocked_aud)}` 条",
        f"- 当前待处理触发器告警：`{len(pending_ev)}` 条",
    ])
    for ev in pending_ev[:8]:
        lines.append(f"  - `[PENDING]` `{ev['code']}` {ev['kind_label']} `{ev['threshold']}`（实测 `{ev['observed']}`）— {ev.get('note','')}")

    md = "\n".join(lines) + "\n"
    out_dir = rt / "reviews"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"review-{time.strftime('%Y%m%d-%H%M%S')}.md"
    out_path.write_text(md, encoding="utf-8")
    return {"path": str(out_path), "markdown": md}
