"""Per-stock brief: K-line, indicators, fundamentals and related telegraph.

Each section is optional and degrades to an explicit "不可用" note instead of an
invented number. The brief is plain data; a model or a document builder decides
how to phrase it.
"""

from . import fundamentals, market, news


def _safe(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs), None
    except Exception as exc:
        return None, type(exc).__name__


def brief_for(code, name, *, bars, news_items=None):
    """Build one stock brief from already-fetched bars (no network for bars)."""
    clean, dropped = market.sanitize_bars(bars or [])
    k = market.kline_summary(clean, n=5)
    tech = market.ohlcv_indicators(clean)
    parsed, error = _safe(fundamentals.fetch, code)
    related = news.filter_for(news_items or [], [code], [name]) if news_items else []
    return {
        "code": code,
        "name": name,
        "kline": k,
        "technical": tech,
        "fundamentals": {"period": (parsed or {}).get("period"),
                         "line": fundamentals.summary_line(parsed) if parsed else None,
                         "error": error},
        "news": related[:3],
        "dropped_bars": [d["reason"] for d in dropped],
    }


def lines(brief, *, limit=8):
    """Chat-sized lines; never longer than limit entries."""
    out = []
    k = brief.get("kline") or {}
    week = k.get("week") or {}
    if week:
        out.append("%s %s 周收 %s（%s%%）" % (brief["code"], brief["name"],
                                             week.get("close"), week.get("change_pct")))
        out.append("周开 %s 高 %s 低 %s，5日量 %s" % (week.get("open"), week.get("high"),
                                                    week.get("low"), week.get("volume")))
    tech = brief.get("technical") or {}
    if tech.get("ready"):
        out.append("MA5 %s / MA20 %s，RSI %s，量比 %s" % (tech.get("ma5"), tech.get("ma20"),
                                                        tech.get("rsi14"), tech.get("vol_ratio")))
    fund = brief.get("fundamentals") or {}
    if fund.get("line"):
        out.append(fund["line"])
    else:
        out.append("基本面不可用（%s）" % (fund.get("error") or "unknown"))
    for item in (brief.get("news") or [])[:2]:
        out.append("消息：" + (item.get("title") or "")[:40])
    if brief.get("dropped_bars"):
        out.append("剔除异常K线 %d 根（%s）" % (len(brief["dropped_bars"]), brief["dropped_bars"][0]))
    return out[:limit]
