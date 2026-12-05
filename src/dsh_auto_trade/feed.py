"""Market data feed with provider fallback and an on-disk cache.

Order matters: the Tencent endpoint is tried first because Eastmoney's push2
service throttles aggressive clients (observed 2026-10-30), and a throttle can
last tens of minutes. Every fetch is cached per code for the trading day so a
restart or a second consumer does not re-hit the provider.
"""

import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from . import schedule
from .market import ETF_PREFIXES, finite

CACHE_TTL_SECONDS = 6 * 3600
BOOK_MAX_AGE = 120
PREFIX = {"6": "sh", "9": "sh", "0": "sz", "2": "sz", "3": "sz", "5": "sh", "1": "sz"}
OHLCV = ("open", "high", "low", "close", "volume")
_DIRECT_OPENER = build_opener(ProxyHandler({}))
_DEFAULT_URLOPEN = urlopen
_UA = {"User-Agent": "Mozilla/5.0"}
_AKSHARE_INTRADAY_BROKEN = False
_AKSHARE_DEPTH_BROKEN = False


def provider_symbol(code):
    code = str(code or "").strip()
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        raise ValueError("stock_code_invalid")
    if code.startswith(("8", "4", "92")):
        return "bj" + code
    prefix = PREFIX.get(code[0])
    if prefix is None:
        raise ValueError("stock_code_unsupported_board")
    return prefix + code


def _iso_ymd(value):
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10] if len(text) >= 10 else ""


def _direct_tencent_daily(code, start, end):
    """Direct Tencent qfq daily kline bypassing system proxy and akshare throttling (incl. BSE bj*)."""
    sym = provider_symbol(code)
    endpoint = (
        "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
        if sym.startswith("bj")
        else "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    )
    url = f"{endpoint}?param={sym},day,,,200,qfq"
    req = Request(url, headers=_UA)
    with _DIRECT_OPENER.open(req, timeout=12) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
    node = (payload.get("data") or {}).get(sym) or {}
    rows = node.get("qfqday") or node.get("day") or []
    lo, hi = _iso_ymd(start), _iso_ymd(end)
    out = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 6:
            continue
        day = str(row[0])[:10]
        if lo and day < lo:
            continue
        if hi and day > hi:
            continue
        out.append({
            "date": day,
            "open": float(row[1]),
            "close": float(row[2]),
            "high": float(row[3]),
            "low": float(row[4]),
            "volume": float(row[5] or 0.0),
        })
    return out


def _direct_sina_5min(symbol):
    """Direct Sina 5-minute kline bypassing system proxy when akshare fails."""
    url = (
        "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
        f"?symbol={symbol}&scale=5&ma=no&datalen=96"
    )
    req = Request(url, headers=_UA)
    with _DIRECT_OPENER.open(req, timeout=10) as resp:
        rows = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(rows, list):
        return SimpleNamespace(to_dict=lambda _: [])
    return SimpleNamespace(to_dict=lambda _: rows)


def _tencent(code, start, end):
    import akshare as ak
    df = ak.stock_zh_a_hist_tx(symbol=provider_symbol(code), start_date=start,
                               end_date=end, adjust="qfq")
    return [{"date": str(row["date"]), "open": float(row["open"]), "close": float(row["close"]),
             "high": float(row["high"]), "low": float(row["low"]),
             "volume": float(row.get("volume") or 0.0)}
            for row in df.to_dict("records")]


def _eastmoney(code, start, end):
    import akshare as ak
    load = ak.fund_etf_hist_em if code.startswith(ETF_PREFIXES) else ak.stock_zh_a_hist
    df = load(symbol=str(code), period="daily", start_date=start,
                            end_date=end, adjust="qfq")
    return [{"date": str(row["日期"]), "open": float(row["开盘"]), "close": float(row["收盘"]),
             "high": float(row["最高"]), "low": float(row["最低"]),
             "volume": float(row.get("成交量") or 0.0)}
            for row in df.to_dict("records")]


PROVIDERS = (("tencent_direct", _direct_tencent_daily), ("tencent", _tencent), ("eastmoney", _eastmoney))


def _minute_bars(frame, start, end, *, time_key, fields, volume_divisor, source):
    bars = {}
    for row in frame.to_dict("records"):
        when = str(row[time_key])[:19]
        minute = when[11:]
        if not (start < when <= end and ("09:35:00" <= minute <= "11:30:00"
                                         or "13:05:00" <= minute <= "15:00:00")):
            continue
        stamp = datetime.fromisoformat(when)
        if stamp.minute % 5 or stamp.second:
            continue
        values = {key: float(row[field]) for key, field in zip(OHLCV, fields)}
        if all(finite(value) for value in values.values()) and values["volume"] >= 0:
            values["volume"] /= volume_divisor
            bars[when] = {"date": when, "source": source, **values}
    return [bars[when] for when in sorted(bars)]


def _depth_levels(raw):
    result = {}
    for side in ("buy", "sell"):
        levels = []
        for number in range(1, 6):
            name = f"{side}_{number}"
            price, volume = raw.get(name), raw.get(name + "_vol")
            if finite(price) and price > 0 and finite(volume) and volume >= 0:
                levels.append({"level": number, "price": price, "volume": volume})
        result[side] = levels
    if not any(result.values()):
        raise ValueError("order_book_empty")
    return result


def _sina_depth(symbol):
    # This is the public five-level snapshot used on the Sina Finance quote page.
    request = Request(f"https://hq.sinajs.cn/list={symbol}", headers={"Referer": "https://finance.sina.com.cn/"})
    opener = _DIRECT_OPENER.open if urlopen is _DEFAULT_URLOPEN else urlopen
    with opener(request, timeout=5) as response:
        raw = response.read(4097)
    sampled = schedule.local_time(time.time())
    match = re.fullmatch(rb'var hq_str_' + symbol.encode("ascii") + rb'="([^"\r\n]*)";', raw.strip())
    if len(raw) > 4096 or match is None:
        raise ValueError("order_book_invalid_response")
    fields = match[1].split(b",")
    if len(fields) < 32:
        raise ValueError("order_book_invalid_fields")
    source_at = datetime.fromisoformat((fields[30] + b" " + fields[31]).decode("ascii"))
    if source_at.tzinfo is not None:
        raise ValueError("order_book_invalid_time")
    source_at = source_at.replace(tzinfo=schedule.EXCHANGE)
    age = (sampled - source_at).total_seconds()
    market_open = schedule.is_open(sampled.timestamp())
    if source_at.date() != sampled.date() or age < -5 or (market_open and age > BOOK_MAX_AGE):
        raise ValueError("order_book_stale_source")
    levels = {}
    for side, start, top in (("buy", 10, 6), ("sell", 20, 7)):
        for number in range(1, 6):
            offset = start + 2 * (number - 1)
            name = f"{side}_{number}"
            levels[name] = float(fields[offset + 1])
            levels[name + "_vol"] = int(fields[offset])
        if levels[f"{side}_1"] != float(fields[top]):
            raise ValueError("order_book_mismatched_best_price")
    return {"status": "observed", "source": "sina_5level", "as_of": source_at.isoformat(),
            "sampled_at": sampled.isoformat(), "freshness": "current" if market_open else "historical",
            "volume_unit": "shares", **_depth_levels(levels)}


class Feed:
    def __init__(self, cache_dir, *, clock=time.time, providers=PROVIDERS):
        self.cache_dir = Path(cache_dir)
        self.clock = clock
        self.providers = providers
        self.last_provider = None

    def _cache_path(self, code):
        return self.cache_dir / ("%s.json" % code)

    def _read_cache(self, code, *, include_expired=False):
        path = self._cache_path(code)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(value, dict) or not isinstance(value.get("bars"), list):
            return None
        if not include_expired and self.clock() - float(value.get("at") or 0) > CACHE_TTL_SECONDS:
            return None
        return value["bars"]

    def cached_closes(self, code, *, through):
        """Read a chart aligned with the stored indicator date, including historical caches."""
        provider_symbol(code)
        points = {}
        for row in self._read_cache(code, include_expired=True) or []:
            if not isinstance(row, dict):
                continue
            day, close = str(row.get("date", ""))[:10], row.get("close")
            if len(day) == 10 and day <= through and finite(close) and close > 0:
                points[day] = close
        days = sorted(points)
        return [points[day] for day in days[-60:]] if days and days[-1] == through else []

    def history(self, code, *, start=None, end=None, refresh=False):
        """Return daily bars, newest last. Raises ValueError when every provider fails."""
        code = str(code or "").strip()
        provider_symbol(code)  # validates
        if not refresh:
            cached = self._read_cache(code)
            if cached and _fresh_enough(cached, self.clock()):
                self.last_provider = "cache"
                return cached
        start = start or time.strftime("%Y%m%d", time.localtime(self.clock() - 200 * 86400))
        end = end or time.strftime("%Y%m%d", time.localtime(self.clock()))
        errors = []
        for name, fetch in self.providers:
            try:
                bars = fetch(code, start, end)
            except Exception as exc:  # provider throttle, network, schema drift
                errors.append("%s:%s" % (name, type(exc).__name__))
                continue
            if bars:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self._cache_path(code).write_text(
                    json.dumps({"code": code, "at": self.clock(), "provider": name,
                                "bars": bars}, ensure_ascii=False), encoding="utf-8")
                self.last_provider = name
                return bars
            errors.append("%s:empty" % name)
        raise ValueError("market_data_unavailable:" + ",".join(errors))

    def intraday(self, code, now):
        """Fetch five-minute OHLCV with one prior session to warm up indicators."""
        symbol = provider_symbol(code)
        stamp = schedule.local_time(now)
        opening = stamp.replace(hour=9, minute=30, second=0, microsecond=0)
        close = stamp.replace(hour=15, minute=0, second=0, microsecond=0)
        lunch = stamp.replace(hour=11, minute=30, second=0, microsecond=0)
        resume = stamp.replace(hour=13, minute=0, second=0, microsecond=0)
        end = min(stamp.replace(minute=stamp.minute // 5 * 5, second=0, microsecond=0), close)
        if lunch < end <= resume:
            end = lunch
        if not schedule.is_trading_day(now) or end <= opening:
            return []
        start = opening
        for offset in range(1, 15):
            earlier = opening - timedelta(days=offset)
            if schedule.is_trading_day(earlier.timestamp()):
                start = earlier
                break
        start_text, end_text = start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")
        global _AKSHARE_INTRADAY_BROKEN
        sources = []
        ak_attempted = False
        if not _AKSHARE_INTRADAY_BROKEN:
            try:
                import akshare as ak
                load = ak.fund_etf_hist_min_em if code.startswith(ETF_PREFIXES) else ak.stock_zh_a_hist_min_em
                sources.extend((
                    ("sina_5min_unadjusted", "day", OHLCV, 100,
                     lambda: ak.stock_zh_a_minute(symbol=symbol, period="5", adjust="")),
                    ("eastmoney_5min_unadjusted", "时间", ("开盘", "最高", "最低", "收盘", "成交量"), 1,
                     lambda: load(symbol=code, start_date=start_text, end_date=end_text, period="5", adjust="")),
                ))
                ak_attempted = True
            except Exception:
                pass
        sources.append(("sina_5min_direct", "day", OHLCV, 100, lambda: _direct_sina_5min(symbol)))
        latest = []
        ak_succeeded = False
        for source, time_key, fields, divisor, fetch in sources:
            try:
                bars = _minute_bars(fetch(), start_text, end_text, time_key=time_key,
                                    fields=fields, volume_divisor=divisor, source=source)
            except Exception:  # Provider failures or schema drift are isolated from the other source.
                continue
            if bars and (not latest or bars[-1]["date"] > latest[-1]["date"]):
                latest = bars
                if source != "sina_5min_direct":
                    ak_succeeded = True
            if latest and latest[-1]["date"] == end_text:
                break
        if ak_attempted and not ak_succeeded and latest and latest[-1].get("source") == "sina_5min_direct":
            # Avoid repeating slow proxy/TLS failures across all remaining symbols in this process.
            _AKSHARE_INTRADAY_BROKEN = True
        return latest

    def order_book(self, code):
        """Return the observed five-level A-share quote. Volumes are shares."""
        global _AKSHARE_DEPTH_BROKEN
        symbol = provider_symbol(code)
        if code.startswith(ETF_PREFIXES):
            return {"status": "order_book_unsupported"}
        try:
            return _sina_depth(symbol)
        except (OSError, ValueError):
            pass
        if _AKSHARE_DEPTH_BROKEN:
            return {"status": "order_book_unavailable"}
        try:
            import akshare as ak
            raw = ak.stock_bid_ask_em(symbol=code).set_index("item")["value"].to_dict()
        except Exception:
            _AKSHARE_DEPTH_BROKEN = True
            return {"status": "order_book_unavailable"}
        try:
            levels = _depth_levels(raw)
        except ValueError:
            return {"status": "order_book_unavailable"}
        return {"status": "observed", "source": "eastmoney_5level",
                "sampled_at": schedule.local_time(time.time()).isoformat(), "volume_unit": "shares", **levels}

    def closes_volumes(self, code, **kwargs):
        bars = self.history(code, **kwargs)
        return [bar["close"] for bar in bars], [bar["volume"] for bar in bars]

def _fresh_enough(bars, now):
    """Cache is only valid when its last bar is from the latest trading day.

    A six-hour TTL is not enough: a cache written just before the close still
    holds yesterday's last bar and silently produces wrong weekly numbers.
    """
    if not bars:
        return False
    last = str(bars[-1].get("date") or "")[:10]
    if not last:
        return False
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    if last == today:
        return True
    # On a weekend the newest possible bar is Friday's.
    weekday = time.localtime(now).tm_wday
    if weekday >= 5:
        back = 1 if weekday == 5 else 2
        return last == time.strftime("%Y-%m-%d", time.localtime(now - back * 86400))
    return False
