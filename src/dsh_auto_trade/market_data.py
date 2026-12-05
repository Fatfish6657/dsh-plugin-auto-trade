"""Self-collected A-share market data for the trading module.

宿主自带的 research/watch 包在收盘后会整片 `unavailable`（2026-11-17 演练实测：
8 只标的 daily/intraday 全空，coverage_total=10），盘后复盘与预演没法依赖它。
这里只用公开行情接口自采，覆盖：

- 日线（腾讯前复权）：收盘价、量、区间
- 5 分钟线（新浪）：当日结构
- 指标：MA / RSI14 / MACD / BOLL20 / ATR14 / 量比
- 基本面（东财）：PE、PB、总市值
- 板块强弱：用行业 ETF 代理

只读、无凭据、不下单。任何接口失败都以 error 字段返回，绝不抛穿调用方。
"""
from __future__ import annotations

import json
import time
import urllib.request
from typing import Any

UA = {"User-Agent": "Mozilla/5.0"}
TIMEOUT = 12

# 行业/宽基 ETF 代理：不依赖第三方板块接口，涨跌方向足够看强弱。
SECTOR_PROXIES: tuple[tuple[str, str], ...] = (
    ("半导体", "sh512480"),
    ("游戏", "sz159869"),
    ("证券", "sh512880"),
    ("军工", "sh512660"),
    ("医药", "sh512010"),
    ("有色", "sh512400"),
    ("光伏", "sh515790"),
    ("酒", "sh512690"),
    ("消费", "sz159928"),
    ("银行", "sh512800"),
    ("红利", "sh510880"),
    ("中证500", "sh510500"),
    ("沪深300", "sh510300"),
    ("创业板", "sz159915"),
    ("科创50", "sh588000"),
)


def normalize_code(code: str) -> str:
    """补交易所前缀：调用方常常只给 6 位数字（宿主包、自选池都是这样）。

    6/5 开头走沪市（股票/ETF），0/3/1 走深市（股票/ETF）。
    """
    text = str(code or "").strip().lower()
    if text.startswith(("sh", "sz")):
        return text
    if not text.isdigit() or len(text) != 6:
        return text
    return ("sh" if text[0] in "56" else "sz") + text


_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get(url: str) -> bytes:
    with _DIRECT_OPENER.open(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as resp:
        return resp.read()


def daily(code: str, bars: int = 80) -> list[dict[str, Any]]:
    """腾讯前复权日线。code 形如 sh600088 / sz002338。"""
    code = normalize_code(code)
    bars = max(10, min(320, int(bars)))
    url = (
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        f"?param={code},day,,,{bars},qfq"
    )
    data = json.loads(_get(url).decode("utf-8", "replace"))["data"][code]
    rows = data.get("qfqday") or data.get("day") or []
    return [
        {
            "date": row[0],
            "open": float(row[1]),
            "close": float(row[2]),
            "high": float(row[3]),
            "low": float(row[4]),
            "volume": float(row[5]),
        }
        for row in rows
    ]


def intraday(code: str, scale: int = 5, bars: int = 48) -> list[dict[str, Any]]:
    """新浪 5/15/30/60 分钟线，返回当日（或最近）若干根。"""
    code = normalize_code(code)
    scale = scale if scale in (5, 15, 30, 60) else 5
    bars = max(8, min(240, int(bars)))
    url = (
        "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
        f"?symbol={code}&scale={scale}&ma=no&datalen={bars}"
    )
    rows = json.loads(_get(url).decode("utf-8", "replace"))
    return [
        {
            "at": row["day"],
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        }
        for row in rows
    ]


def quote(code: str) -> dict[str, Any]:
    """一次五档快照：现价、涨跌幅、买卖一。"""
    code = normalize_code(code)
    fields = _get(f"https://qt.gtimg.cn/q={code}").decode("gbk", "replace").split("~")
    return {
        "code": fields[2],
        "name": fields[1],
        "last": float(fields[3]),
        "prev_close": float(fields[4]),
        "chg_pct": float(fields[32]),
        "bid1": float(fields[9] or 0),
        "ask1": float(fields[19] or 0),
    }


def fundamentals(code: str) -> dict[str, Any]:
    """东财估值快照。secid 前缀：沪市 1.，深市 0.。"""
    code = normalize_code(code)
    market = "1" if code.startswith("sh") else "0"
    secid = f"{market}.{code[2:]}"
    url = (
        "https://push2.eastmoney.com/api/qt/stock/get"
        f"?secid={secid}&fields=f57,f58,f162,f167,f116,f43"
    )
    data = json.loads(_get(url).decode("utf-8", "replace")).get("data") or {}

    def scaled(key, digits=2):
        value = data.get(key)
        if isinstance(value, (int, float)) and value not in (-1, 0):
            return round(value / 100, digits)
        return None

    return {
        "code": data.get("f57"),
        "name": data.get("f58"),
        "pe": scaled("f162"),
        "pb": scaled("f167"),
        "market_cap": (round(data["f116"] / 1e8, 2) if data.get("f116") else None),
    }


def _ma(values: list[float], n: int) -> float | None:
    return sum(values[-n:]) / n if len(values) >= n else None


def _ema(values: list[float], n: int) -> float:
    k = 2 / (n + 1)
    out = values[0]
    for value in values[1:]:
        out = value * k + out * (1 - k)
    return out


def _rsi(values: list[float], n: int = 14) -> float | None:
    if len(values) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        diff = values[-i] - values[-i - 1]
        gains += max(diff, 0.0)
        losses += max(-diff, 0.0)
    if losses == 0:
        return 100.0
    return round(100 - 100 / (1 + gains / losses), 1)


def _macd(values: list[float]) -> dict[str, float] | None:
    if len(values) < 35:
        return None
    fast = [ _ema(values[: i + 1], 12) for i in range(len(values)) ]
    slow = [ _ema(values[: i + 1], 26) for i in range(len(values)) ]
    dif = [f - s for f, s in zip(fast, slow)]
    dea = _ema(dif, 9)
    return {"dif": round(dif[-1], 3), "dea": round(dea, 3), "hist": round((dif[-1] - dea) * 2, 3)}


def _boll(values: list[float], n: int = 20) -> dict[str, float] | None:
    if len(values) < n:
        return None
    mid = _ma(values, n)
    var = sum((v - mid) ** 2 for v in values[-n:]) / n
    sd = var ** 0.5
    return {"lower": round(mid - 2 * sd, 3), "mid": round(mid, 3), "upper": round(mid + 2 * sd, 3)}


def _atr(rows: list[dict[str, Any]], n: int = 14) -> float | None:
    if len(rows) <= n:
        return None
    trs = []
    for i in range(1, n + 1):
        cur, prev = rows[-i], rows[-i - 1]
        trs.append(max(cur["high"] - cur["low"],
                       abs(cur["high"] - prev["close"]),
                       abs(cur["low"] - prev["close"])))
    return round(sum(trs) / len(trs), 3)


def indicators(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [r["close"] for r in rows]
    if len(closes) < 2:
        return {}
    volumes = [r["volume"] for r in rows[:-1]]
    vol_ma5 = _ma(volumes, 5)
    return {
        "ma": {str(n): (round(_ma(closes, n), 3) if _ma(closes, n) else None)
               for n in (5, 10, 20, 60)},
        "rsi14": _rsi(closes),
        "macd": _macd(closes),
        "boll20": _boll(closes),
        "atr14": _atr(rows),
        "volume_ratio_vs_ma5": (round(rows[-1]["volume"] / vol_ma5, 2) if vol_ma5 else None),
        "range20": {"low": round(min(closes[-20:]), 2),
                    "high": round(max(closes[-20:]), 2)},
    }


def snapshot(code: str, name: str | None = None) -> dict[str, Any]:
    """一只标的的完整画像。单个接口失败只影响对应字段。"""
    result: dict[str, Any] = {"code": code, "name": name}
    try:
        rows = daily(normalize_code(code))
        result["daily_as_of"] = rows[-1]["date"]
        result["last"] = rows[-1]["close"]
        if len(rows) > 1:
            result["chg_1d_pct"] = round((rows[-1]["close"] / rows[-2]["close"] - 1) * 100, 2)
        if len(rows) > 5:
            result["chg_5d_pct"] = round((rows[-1]["close"] / rows[-6]["close"] - 1) * 100, 2)
        result.update(indicators(rows))
    except Exception as exc:  # noqa: BLE001
        result["daily_error"] = type(exc).__name__
    try:
        bars = intraday(code)
        if bars:
            result["intraday_last"] = bars[-1]
            result["intraday_bars"] = len(bars)
    except Exception as exc:  # noqa: BLE001
        result["intraday_error"] = type(exc).__name__
    try:
        result["fundamentals"] = fundamentals(code)
    except Exception as exc:  # noqa: BLE001
        result["fundamentals_error"] = type(exc).__name__
    return result


def sectors(proxies: tuple[tuple[str, str], ...] = SECTOR_PROXIES) -> list[dict[str, Any]]:
    """板块强弱：按今日涨跌排序，取不到的跳过。"""
    out = []
    for name, code in proxies:
        try:
            out.append({"sector": name, "chg_pct": quote(code)["chg_pct"]})
        except Exception:  # noqa: BLE001
            continue
        time.sleep(0.12)
    return sorted(out, key=lambda item: item["chg_pct"], reverse=True)
