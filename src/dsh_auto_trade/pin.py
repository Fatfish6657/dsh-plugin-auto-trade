"""模拟账户 Pin 校验：确保本次会话只对已绑定的单个模拟账户生效。

配置文件（account-target.local.json）保存一个稳定的股东账户标记（marker），
以及可选的备用标记列表（markers）、脱敏前缀（masked_prefix）与参考持仓。
绝不在源码中硬编码任何真实股东账号。
"""

from __future__ import annotations

import json
from pathlib import Path


def load(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict) or value.get("pinned") is not True:
        return None
    if not isinstance(value.get("marker"), str) or not value["marker"].strip():
        return None
    return value


def _configured_markers(pin) -> list[str]:
    if not isinstance(pin, dict):
        return []
    out = []
    primary = pin.get("marker")
    if isinstance(primary, str) and primary.strip():
        out.append(primary.strip())
    for item in pin.get("markers") or ():
        if isinstance(item, str) and item.strip() and item.strip() not in out:
            out.append(item.strip())
    return out


def marker_of(snapshot, markers=None):
    """从券商回包或页面文本中提取命中的已配置股东号标记。"""
    text = json.dumps(snapshot, ensure_ascii=False) if not isinstance(snapshot, str) else snapshot
    candidates = list(markers or ())
    return [marker for marker in candidates if marker and marker in text]


def verify(pin, snapshot):
    """返回 {"ok": bool, "reason": str}。缺少 pin 配置时一律拒绝。"""
    if pin is None:
        return {"ok": False, "reason": "account_pin_missing"}
    configured = _configured_markers(pin)
    markers = marker_of(snapshot, configured)
    if not markers:
        return {"ok": False, "reason": "account_marker_absent"}
    if pin["marker"] not in markers:
        return {"ok": False, "reason": "account_marker_mismatch",
                "expected": pin["marker"], "found": markers}
    return {"ok": True, "reason": "ok", "markers": markers}


def check_positions(pin, codes):
    """参考性持仓比对：持仓随交易变化，仅报告漂移，不作为硬阻断。"""
    expected = set(pin.get("expected_positions") or [])
    actual = set(codes or [])
    return {"expected": sorted(expected), "actual": sorted(actual),
            "intersection": sorted(expected & actual),
            "drifted": bool(expected and not (expected & actual))}


def verify_fast(pin, payload, codes=None):
    """日常只读快速核对（支持脱敏前缀或参考持仓命中）。"""
    if pin is None:
        return {"ok": False, "reason": "account_pin_missing"}
    text = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
    prefix = str(pin.get("masked_prefix") or pin["marker"][:4]).strip()
    masked = bool(prefix) and (prefix + "***") in text
    found = [code for code in (codes or []) if code and code in text]
    expected = [code for code in (pin.get("expected_positions") or []) if code in text]
    if masked or expected or pin["marker"] in text:
        return {"ok": True, "reason": "ok", "masked": masked, "codes": expected or found}
    return {"ok": False, "reason": "account_marker_absent"}


def verify_strict(pin, dom):
    """写入前严格核对：精确股东号标记 + 至少一个已知持仓命中。"""
    if pin is None:
        return {"ok": False, "reason": "account_pin_missing"}
    text = json.dumps(dom, ensure_ascii=False) if not isinstance(dom, str) else dom
    if pin["marker"] not in text:
        return {"ok": False, "reason": "account_marker_mismatch"}
    expected = [code for code in (pin.get("expected_positions") or []) if code in text]
    if not expected:
        return {"ok": False, "reason": "account_positions_absent"}
    return {"ok": True, "reason": "ok", "codes": expected}
