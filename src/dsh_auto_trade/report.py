"""Turn an account snapshot into short, chat-sized lines.

Bounded on purpose: each line is capped, the list is capped, and no account or
shareholder numbers ever appear.
"""

MAX_LINE = 60
MAX_LINES = 6


def _clip(text, limit=MAX_LINE):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summary_lines(snapshot_value):
    """Return a list of <=MAX_LINES short lines, or one line when unreadable."""
    if not isinstance(snapshot_value, dict) or not snapshot_value.get("ok"):
        return ["账户暂时读不到，先不下判断"]
    lines = []
    total = snapshot_value.get("total_assets")
    cash = snapshot_value.get("cash")
    if total is not None:
        lines.append(_clip("总资产 %s，可用 %s" % (total, cash)))
    positions = snapshot_value.get("positions") or []
    if not positions:
        lines.append("现在是空仓")
    else:
        lines.append(_clip("持有 %d 只" % len(positions)))
        for row in positions[: MAX_LINES - 2]:
            pnl = row.get("pnl_pct")
            lines.append(_clip("%s %s 股，浮动 %s%%" % (
                row.get("name") or row.get("code"),
                row.get("quantity"),
                pnl if pnl not in (None, "") else "未知",
            )))
    return lines[:MAX_LINES]
