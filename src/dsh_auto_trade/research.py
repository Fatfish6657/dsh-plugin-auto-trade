"""Build bounded, timestamped evidence for owner simulation research."""

from datetime import datetime, time, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from . import market, schedule
from .feed import Feed
from .guardrails import check_stock_code

GROUPS = ("technical", "breadth", "disclosures", "macro", "news")
WEIGHTS = {
    "watch": dict(zip(GROUPS, (35, 25, 25, 10, 5))),
    "midday": dict(zip(GROUPS, (35, 25, 25, 10, 5))),
    "close": dict(zip(GROUPS, (30, 20, 25, 20, 5))),
    "weekly": dict(zip(GROUPS, (20, 20, 15, 40, 5))),
}
OFFICIAL_HOSTS = {
    "macro": {"www.stats.gov.cn", "data.stats.gov.cn", "www.pbc.gov.cn",
              "www.federalreserve.gov", "www.bls.gov", "www.bea.gov", "www.safe.gov.cn"},
    "disclosures": {"www.sse.com.cn", "www.szse.cn", "www.cninfo.com.cn", "www.bse.cn",
                    "static.cninfo.com.cn"},
}
OTHER_HOSTS = {"news": {"www.cls.cn", "finance.sina.com.cn", "www.eastmoney.com"},
               "breadth": {"www.sse.com.cn", "www.szse.cn", "finance.sina.com.cn",
                           "www.eastmoney.com", "data.10jqka.com.cn"}}
MIN_COVERAGE = 75
MAX_AGE = {"breadth": 24 * 3600, "disclosures": 7 * 86400, "macro": 35 * 86400, "news": 24 * 3600}
WEIGHT_CONTRACT = {"revision": 1, "weights": WEIGHTS, "minimum_coverage": MIN_COVERAGE,
                   "max_age_seconds": MAX_AGE, "missing": "keep_unallocated"}
WEIGHT_REVIEW_HASH = sha256(json.dumps(WEIGHT_CONTRACT, sort_keys=True).encode()).hexdigest()


def last_complete_day(now):
    local = schedule.local_time(now)
    at = now
    if (local.hour, local.minute) < (15, 0):
        at -= 86400
    for _ in range(21):
        if schedule.is_trading_day(at):
            return schedule.local_time(at).date().isoformat()
        at -= 86400
    return None


def _safe_source(url, allowed):
    try:
        if not isinstance(url, str) or len(url) > 320:
            return False
        parsed = urlsplit(url)
        return parsed.scheme == "https" and parsed.hostname in allowed and parsed.username is None
    except (TypeError, ValueError):
        return False


def evidence_rows(rows, group, now):
    allowed = (OFFICIAL_HOSTS | OTHER_HOSTS)[group]
    result, seen = [], set()
    for row in rows[:100] if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        stamp, source = row.get("published_at"), row.get("url")
        event, text = row.get("event_id"), row.get("summary")
        if (
            type(stamp) not in (int, float) or not math.isfinite(stamp)
            or not 0 <= now - stamp <= MAX_AGE[group] or not _safe_source(source, allowed)
            or not isinstance(event, str) or not 1 <= len(event) <= 120
            or not isinstance(text, str) or not 1 <= len(text.strip()) <= 240
            or event in seen or source in seen
        ):
            continue
        entry = {"id": event, "url": source, "published_at": stamp, "summary": text.strip()}
        scheduled = row.get("event_at")
        if type(scheduled) in (int, float) and math.isfinite(scheduled) and scheduled <= now + 35 * 86400:
            entry["event_at"] = scheduled
        result.append(entry)
        seen.update((event, source))
    return sorted(result, key=lambda item: item["published_at"], reverse=True)[:8]


def _technical(feed, code, cutoff):
    try:
        bars = feed.history(code, end=cutoff.replace("-", ""))
        dates = {}
        duplicates = set()
        for row in bars:
            if not isinstance(row, dict):
                continue
            day = str(row.get("date", ""))[:10]
            if len(day) == 10 and day <= cutoff:
                if day in dates:
                    duplicates.add(day)
                dates[day] = row
        clean, dropped = market.sanitize_bars([dates[day] for day in sorted(dates) if day not in duplicates])
        indicators = market.ohlcv_indicators(clean)
        through = str(clean[-1]["date"])[:10] if clean else None
        return {"code": code, "as_of": through, "source": feed.last_provider,
                "adjustment": "qfq", "status": "ok" if through == cutoff and indicators["ready"] else "stale_or_short",
                "indicators": indicators, "closes": [bar["close"] for bar in clean[-60:]],
                "excluded_bars": len(dropped) + len(duplicates)}
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError):
        return {"code": code, "status": "unavailable"}


def _intraday(feed, code, now):
    try:
        bars = feed.intraday(code, now)
        clean, dropped = market.sanitize_bars(bars)
        if not clean or not str(clean[-1]["date"]).startswith(schedule.local_time(now).date().isoformat()):
            raise ValueError("intraday_empty")
        return {"code": code, "as_of": clean[-1]["date"], "source": clean[-1].get("source"),
                "status": "observed", "indicators": market.ohlcv_indicators(clean),
                "last_bar": clean[-1], "volume_unit": "lots",
                "excluded_bars": len(dropped)}
    except Exception:
        return {"code": code, "status": "intraday_unavailable"}


def _order_book(feed, code):
    try:
        return {"code": code, **feed.order_book(code)}
    except Exception:
        return {"code": code, "status": "order_book_unavailable"}


def _read_local(path):
    try:
        if path.stat().st_size > 128 * 1024:
            return {}
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def next_week(now, macro):
    day = schedule.local_time(now).date()
    monday = day + timedelta(days=7 - day.weekday())
    start = datetime.combine(monday, time(), schedule.EXCHANGE).timestamp()
    days = []
    for offset in range(5):
        stamp = start + offset * 86400
        local = schedule.local_time(stamp)
        days.append({"date": local.date().isoformat(),
                     "exchange_open": schedule.is_trading_day(stamp) if local.year == 2026 else None})
    events = [row for row in macro if start <= row.get("event_at", 0) < start + 7 * 86400]
    return {"exchange_days": days, "announced_events": sorted(events, key=lambda row: row["event_at"])}


def collect(runtime, symbols, *, kind, now, feed=None):
    """Use full daily bars plus bounded, independently sourced optional facts."""
    runtime = Path(runtime)
    cutoff = last_complete_day(now)
    feed = feed if feed is not None else Feed(runtime / "market-cache", clock=lambda: now)
    codes = sorted({check_stock_code(code) for code in symbols})
    technical = [_technical(feed, code, cutoff) for code in codes] if cutoff else []
    supplied = _read_local(runtime / "research-evidence.local.json")
    groups = {group: evidence_rows(supplied.get(group), group, now) for group in GROUPS[1:]}
    groups["technical"] = technical
    intraday = [_intraday(feed, code, now) for code in codes] if kind != "weekly" else []
    good = sum(row["status"] == "ok" for row in technical)
    coverage = {group: WEIGHTS[kind][group] if groups[group] else 0 for group in GROUPS[1:]}
    coverage["technical"] = WEIGHTS[kind]["technical"] * good // len(codes) if codes else 0
    total = sum(coverage.values())
    packet = {"kind": kind, "at": schedule.local_time(now).isoformat(), "daily_data_through": cutoff,
              "weights": WEIGHTS[kind], "groups": groups, "intraday_5min": intraday,
              "coverage": coverage, "coverage_total": total,
              "analysis_mode": "scenario" if total >= MIN_COVERAGE else "conditional"}
    if kind == "watch":
        packet["order_book"] = [_order_book(feed, code) for code in codes]
    if kind == "weekly":
        packet["next_week"] = next_week(now, groups["macro"])
    return packet
