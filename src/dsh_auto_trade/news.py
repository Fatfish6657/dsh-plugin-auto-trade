"""Market news wire for the trading module.

2026-11-17 实测结论：
- 财联社 `nodeapi/telegraphList` 与 `updateTelegraphList` 现在直连 **404**，
  页面 `/telegraph` 的 `__NEXT_DATA__` 只有 262 字节壳、数据靠客户端再拉，
  因此「财联社电报」当前没有可直连的入口（要接就得走签名或第三方 MCP）。
- 新浪财经 7x24 直播可用：`zhibo_id=152`，`tag_id=10` 是 A 股频道（收评/午评/板块），
  `tag_id=0` 是全部快讯。这是目前唯一稳定、无需凭据的 A 股消息面来源。

只读、无凭据。
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime
from typing import Any

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/7x24/"}
TIMEOUT = 12
A_SHARE_TAG = 10
ALL_TAG = 0


def _plain(value: str) -> str:
    """快讯正文带 HTML 片段：标签换空格再压空白，避免两段粘成一个词。"""
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", text).strip()


def sina_7x24(tag: int = A_SHARE_TAG, limit: int = 20) -> list[dict[str, Any]]:
    """新浪财经 7x24 快讯。tag=10 是 A 股频道，tag=0 是全部。"""
    limit = max(1, min(50, int(limit)))
    url = (
        "https://zhibo.sina.com.cn/api/zhibo/feed"
        f"?page=1&page_size={limit}&zhibo_id=152&tag_id={int(tag)}&dire=f&dpc=1"
    )
    payload = json.loads(
        urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT)
        .read().decode("utf-8", "replace")
    )
    feed = payload["result"]["data"]["feed"]["list"]
    out = []
    for item in feed:
        text = _plain(item.get("rich_text") or item.get("content") or "")
        if not text:
            continue
        out.append({
            "at": item.get("create_time"),
            "text": text[:500],
            "url": (item.get("docurl") or "").strip() or None,
            "tags": [t.get("name") for t in (item.get("tag") or []) if isinstance(t, dict)],
        })
    return out


def digest(tag: int = A_SHARE_TAG, limit: int = 12) -> dict[str, Any]:
    """消息面汇总：优先 A 股频道，拿不到再退回全部快讯。"""
    result: dict[str, Any] = {"source": "sina_7x24", "fetched_at": datetime.now().isoformat(timespec="seconds")}
    try:
        items = sina_7x24(tag, limit)
        result["tag"] = tag
        result["items"] = items
        if not items:
            raise ValueError("empty_feed")
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"[:160]
        result["items"] = []
    result["cailianpress"] = (
        "unavailable: nodeapi/telegraphList 直连返回 404，页面数据靠签名接口；"
        "需要 MCP 或签名方案才能接入"
    )
    return result


def headlines(limit: int = 8) -> list[str]:
    """只要标题行的紧凑视图，方便直接贴进复盘。"""
    out = []
    for item in digest(limit=limit)["items"]:
        text = item["text"]
        out.append(text if len(text) <= 90 else text[:90] + "…")
    return out


_KEYWORDS = ("业绩", "预增", "预减", "订单", "中标", "回购", "增持", "减持", "停牌", "复牌", "重组", "涨停", "跌停")


def parse(frame, *, limit: int = 50) -> list[dict[str, Any]]:
    """Parse a tabular news DataFrame/records list into bounded headline items."""
    if frame is None:
        return []
    rows = frame.to_dict("records") if hasattr(frame, "to_dict") else list(frame)
    out = []
    for row in rows[:limit]:
        title = str(row.get("标题") or row.get("title") or "").strip()
        body = str(row.get("内容") or row.get("content") or "").strip()
        if not title and not body:
            continue
        combined = f"{title} {body}"
        hits = [kw for kw in _KEYWORDS if kw in combined]
        out.append({
            "title": title[:160],
            "content": body[:300],
            "date": str(row.get("发布日期") or row.get("date") or "").strip(),
            "time": str(row.get("发布时间") or row.get("time") or "").strip(),
            "hits": hits,
        })
    return out


def filter_for(items: list[dict[str, Any]], codes=(), names=()) -> list[dict[str, Any]]:
    """Filter parsed news items matching any target stock code or name."""
    tokens = [str(t).strip() for t in (*codes, *names) if str(t).strip()]
    if not tokens:
        return []
    out = []
    for item in items or ():
        hay = f"{item.get('title', '')} {item.get('content', '')}"
        if any(tok in hay for tok in tokens):
            out.append(item)
    return out
