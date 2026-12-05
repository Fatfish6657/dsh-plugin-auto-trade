"""Compose a bounded daily review from the analysis pieces.

Input is plain data (industry review, concept review, per-position indicators), so
the composer is testable without network. Output is chat-sized lines plus a
short markdown block; nothing here fetches or trades.
"""

MAX_LINE = 60


def _clip(text, limit=MAX_LINE):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _pct(value):
    return ("%+.2f%%" % value) if isinstance(value, (int, float)) else "—"


def overview_line(review, label):
    if not isinstance(review, dict) or not review.get("overview"):
        return _clip("%s：数据未取到" % label)
    o = review["overview"]
    return _clip("%s %d 个，涨 %d 跌 %d，平均 %s" % (
        label, o.get("boards") or 0, o.get("up") or 0, o.get("down") or 0, _pct(o.get("avg"))))


def board_lines(review, *, side, limit=3):
    rows = (review or {}).get(side) or []
    out = []
    for row in rows[:limit]:
        out.append(_clip("%s %s" % (row.get("name"), _pct(row.get("change_pct")))))
    return out or [_clip("（无）")]


def position_lines(positions):
    out = []
    for row in positions[:6]:
        tech = row.get("technical") or {}
        out.append(_clip("%s %s %s，RSI %s，量比 %s" % (
            row.get("name") or row.get("code"),
            _pct(tech.get("chg_1d")),
            "多头" if tech.get("trend") == "up" else "偏弱",
            tech.get("rsi14") if tech.get("rsi14") is not None else "—",
            tech.get("vol_ratio") if tech.get("vol_ratio") is not None else "—")))
    return out or [_clip("当前空仓")]


def compose(*, account, industry, concept, positions, at=""):
    """Return {"lines": [...], "markdown": str}; lines are <=MAX_LINE each."""
    lines = []
    if at:
        lines.append(_clip("复盘 %s" % at))
    total = (account or {}).get("total_assets")
    cash = (account or {}).get("cash")
    if total is not None:
        lines.append(_clip("总资产 %s，可用 %s" % (total, cash)))
    lines.append(overview_line(industry, "行业"))
    lines.append(overview_line(concept, "概念"))
    lines.append(_clip("强势：" + "、".join(board_lines(industry, side="strong", limit=3))))
    lines.append(_clip("弱势：" + "、".join(board_lines(concept, side="weak", limit=3))))
    lines.extend(position_lines(positions))

    markdown = "\n".join(["## 每日复盘"] + ["- " + line for line in lines])
    return {"lines": lines, "markdown": markdown}


def verdict(industry, concept):
    """One-line stance, derived from breadth only. Never a price prediction."""
    for review in (concept, industry):
        o = (review or {}).get("overview") or {}
        boards = o.get("boards") or 0
        if not boards:
            continue
        up_ratio = (o.get("up") or 0) / float(boards)
        if up_ratio <= 0.2:
            return "普跌，防御为主"
        if up_ratio >= 0.6:
            return "普涨，可跟随强势"
        return "分化，看概念不看成指"
    return "数据不足，不判断"

LESSON_SOURCE = "auto_review"
LESSON_TITLE = "复盘教训"


def save_lesson(db_path, account, conversation, text, *, now=None):
    """Persist the day's one-line lesson next to the owner's notes."""
    import sqlite3
    import time
    import uuid

    body = " ".join(str(text or "").split())[:200]
    if not body:
        return None
    stamp = time.time() if now is None else now
    con = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        con.execute(
            "INSERT OR REPLACE INTO companion_notes"
            "(id,account,conversation,title,body,source,source_event_id,revoked,created,updated)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, account, conversation, LESSON_TITLE, body,
             LESSON_SOURCE, None, 0, stamp, stamp),
        )
        con.commit()
    finally:
        con.close()
    return body


def latest_lesson(db_path, conversation):
    """Newest lesson for one conversation, or an empty string."""
    import sqlite3

    try:
        con = sqlite3.connect("file:" + str(db_path).replace(chr(92), "/") + "?mode=ro", uri=True)
    except sqlite3.Error:
        return ""
    try:
        row = con.execute(
            "SELECT body FROM companion_notes WHERE conversation=? AND source=? AND revoked=0"
            " ORDER BY created DESC LIMIT 1",
            (conversation, LESSON_SOURCE),
        ).fetchone()
    except sqlite3.Error:
        return ""
    finally:
        con.close()
    return str(row[0]) if row else ""
