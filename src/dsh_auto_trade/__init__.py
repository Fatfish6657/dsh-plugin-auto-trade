"""DSH 自动交易插件（A 股模拟盘 · 策略控制面 / 多入口端口抽象 / MCP 服务）。"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

__version__ = "0.7.0"


def project_root() -> Path:
    env = os.environ.get("DSH_TRADE_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def _default_data_dir() -> Path:
    """代码与用户数据物理隔离：默认持久化在 ~/.dsh/auto-trade-data，升级插件代码永不丢数据。"""
    dsh_home = os.environ.get("DSH_HOME")
    base = Path(dsh_home).expanduser() if dsh_home else (Path.home() / ".dsh")
    return (base / "auto-trade-data").resolve()


def _migrate_legacy_runtime(target: Path) -> None:
    """首次切换到隔离数据目录时，自动无损迁移旧 PLUGIN_ROOT/runtime 中的用户配置与账本。"""
    legacy = (project_root() / "runtime").resolve()
    if legacy == target or not legacy.is_dir():
        return
    marker = target / ".migrated-from-legacy"
    if marker.exists():
        return
    keep_names = (
        "research-policy.local.json",
        "style-profile.local.json",
        "broker-entry.local.json",
        "watchlist-notes.local.json",
        "triggers.json",
        "trigger-events.jsonl",
        "tool-audit.jsonl",
        "dsh-commands.jsonl",
        "paper-account.json",
        "TRADE_STOP",
    )
    target.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in keep_names:
        src = legacy / name
        dst = target / name
        if src.is_file() and not dst.exists():
            try:
                shutil.copy2(src, dst)
                copied.append(name)
            except OSError:
                pass
    try:
        marker.write_text(f"migrated:{','.join(copied)}\n", encoding="utf-8")
    except OSError:
        pass


def runtime_dir() -> Path:
    env = os.environ.get("DSH_TRADE_RUNTIME")
    if env:
        return Path(env).expanduser().resolve()
    target = _default_data_dir()
    _migrate_legacy_runtime(target)
    return target
