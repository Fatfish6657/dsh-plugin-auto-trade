"""环境、配置、交易日历、直连行情与模拟盘端口一键自检（dsh-trade doctor）。"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from . import __version__, brokers, dsh_bridge, research, runtime_dir, schedule, trade_brief
from .execution import KILL_SWITCH

_CN_TZ = timezone(timedelta(hours=8))


def _check_entry(id_: str, name: str, status: str, detail: str, hint: str = "") -> dict[str, Any]:
    return {"id": id_, "name": name, "status": status, "detail": detail, "hint": hint}


def run_doctor(runtime: Path | None = None, *, check_network: bool = False) -> dict[str, Any]:
    rt = Path(runtime) if runtime is not None else runtime_dir()
    checks: list[dict[str, Any]] = []

    # 1. Python runtime
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 10)
    checks.append(_check_entry(
        "python", "Python 运行环境",
        "ok" if py_ok else "fail",
        f"Python {py_ver}",
        "" if py_ok else "请使用 Python 3.10 及以上版本",
    ))

    # 2. Runtime directory writability
    try:
        rt.mkdir(parents=True, exist_ok=True)
        probe = rt / ".doctor_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(_check_entry("runtime_dir", "运行态目录可写", "ok", str(rt)))
    except OSError as exc:
        checks.append(_check_entry("runtime_dir", "运行态目录可写", "fail", str(exc), "检查 DSH_TRADE_RUNTIME 权限"))

    # 3. TRADE_STOP kill switch
    stop_path = rt / KILL_SWITCH
    if stop_path.exists():
        checks.append(_check_entry(
            "kill_switch", "TRADE_STOP 急停开关",
            "warn", f"当前处于急停锁定状态（{stop_path.name} 存在）",
            "确认安全后可执行 dsh-trade resume --confirm 解除",
        ))
    else:
        checks.append(_check_entry("kill_switch", "TRADE_STOP 急停开关", "ok", "未触发急停（正常待命）"))

    # 4. Entry mode & port contract
    entry = brokers.load_entry_config(rt)
    if entry["mode"] == "port_http":
        hb = brokers.PortBroker(entry["host"], entry["port"], entry["timeout_s"]).health()
        if hb.get("ok"):
            checks.append(_check_entry(
                "broker_entry", "模拟盘入口端口",
                "ok", f"port_http 连通正常（{hb.get('endpoint')}）",
            ))
        else:
            checks.append(_check_entry(
                "broker_entry", "模拟盘入口端口",
                "warn", f"port_http 未连通（{entry['host']}:{entry['port']} -> {hb.get('error')}）",
                "按 docs/BROKER_PORT_SPEC.md 启动你的本地模拟盘适配服务，或切回 builtin_history / local_paper",
            ))
    else:
        checks.append(_check_entry(
            "broker_entry", "模拟盘入口模式",
            "ok", f"当前使用内置模式 `{entry['mode']}`（零外部券商依赖）",
        ))

    # 5. Research policy & weights SHA-256
    pol_path = rt / "research-policy.local.json"
    if pol_path.is_file():
        try:
            pol = json.loads(pol_path.read_text(encoding="utf-8-sig"))
            uni = pol.get("universe") or []
            sha_ok = pol.get("approved_weights_sha256") == research.WEIGHT_REVIEW_HASH
            checks.append(_check_entry(
                "research_policy", "研究观察池与权重签名",
                "ok" if sha_ok and uni else "warn",
                f"观察池 {len(uni)} 只，权重哈希{'匹配' if sha_ok else '未匹配/需更新'}",
                "" if sha_ok else f"更新 approved_weights_sha256 为 {research.WEIGHT_REVIEW_HASH}",
            ))
        except (OSError, ValueError) as exc:
            checks.append(_check_entry("research_policy", "研究观察池配置", "fail", f"JSON 损坏: {exc}"))
    else:
        checks.append(_check_entry(
            "research_policy", "研究观察池配置",
            "ok", "尚未生成本地 policy（首次添加自选或复制 configs/research-policy.example.json 后自动生成）",
        ))

    # 6. Trade mandate
    mandate_path = rt / "trade-mandate.local.json"
    if mandate_path.is_file():
        try:
            m = json.loads(mandate_path.read_text(encoding="utf-8-sig"))
            checks.append(_check_entry(
                "trade_mandate", "交易授权书（Mandate）",
                "ok" if m.get("enabled") else "warn",
                f"account={m.get('account')} enabled={m.get('enabled')} max_orders/day={m.get('max_orders_per_day')}",
                "" if m.get("enabled") else "当前授权未启用，仅允许 dry-run 演练",
            ))
        except (OSError, ValueError) as exc:
            checks.append(_check_entry("trade_mandate", "交易授权书", "fail", f"JSON 损坏: {exc}"))
    else:
        checks.append(_check_entry(
            "trade_mandate", "交易授权书（Mandate）",
            "ok", "未配置本地 trade-mandate.local.json（默认 fail-closed 仅演练模式，安全）",
            "如需真实派单到 port_http，请参考 configs/trade-mandate.example.json 创建",
        ))

    # 7. Exchange holiday calendar coverage
    cal_path = rt / "exchange-calendar.json"
    cur_year = datetime.now(_CN_TZ).year
    holidays = schedule.load_holidays(rt)
    has_year = any(d.startswith(f"{cur_year}-") for d in holidays)
    checks.append(_check_entry(
        "calendar", "交易所休市日历",
        "ok" if has_year else "warn",
        f"已加载 {len(holidays)} 个休市日（{'外部文件' if cal_path.is_file() else '内置默认'}），{cur_year} 年覆盖：{'是' if has_year else '否'}",
        "" if has_year else "复制 configs/exchange-calendar.example.json 到 runtime/exchange-calendar.json 并补充当年休市日",
    ))

    # 8. Audit & Triggers health
    pending_ev = [e for e in dsh_bridge.list_trigger_events(rt, 50) if e.get("state") == "pending"]
    rules = dsh_bridge.list_triggers(rt)
    checks.append(_check_entry(
        "dsh_bridge", "DSH 审计流与条件触发器",
        "ok",
        f"已配置触发规则 {len(rules)} 条，待 DSH 处理告警 {len(pending_ev)} 条",
    ))

    # 9. Optional direct market quote connectivity
    if check_network:
        t0 = time.time()
        try:
            q = trade_brief.tencent_quotes(["588000"])
            px = (q.get("588000") or {}).get("price")
            ms = int((time.time() - t0) * 1000)
            if px:
                checks.append(_check_entry("market_feed", "直连行情通道（腾讯）", "ok", f"588000 现价 {px}（{ms}ms）"))
            else:
                checks.append(_check_entry("market_feed", "直连行情通道（腾讯）", "warn", f"未返回报价（{ms}ms），将自动回退离线剧本"))
        except Exception as exc:
            checks.append(_check_entry("market_feed", "直连行情通道（腾讯）", "warn", f"直连失败: {type(exc).__name__}"))

    fail_n = sum(1 for c in checks if c["status"] == "fail")
    warn_n = sum(1 for c in checks if c["status"] == "warn")
    return {
        "ok": fail_n == 0,
        "version": __version__,
        "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {"total": len(checks), "ok": len(checks) - fail_n - warn_n, "warn": warn_n, "fail": fail_n},
        "checks": checks,
    }
