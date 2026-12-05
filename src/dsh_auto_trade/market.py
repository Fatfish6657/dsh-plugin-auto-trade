"""Universe filtering and technical indicators for stock review.

Pure functions only: no network, no framework. Data arrives as plain rows so the
same logic can be fed by AKShare, the broker, or a test fixture.
"""

import math
from statistics import pstdev

ETF_PREFIXES = ("51", "52", "15", "16", "18", "56", "58")   # 交易所基金/ETF/LOF
INDEX_PREFIXES = ("000",)                                    # 指数代码与个股重叠，需靠名称排除

EXCLUDED_NAME_MARKERS = ("ST", "*ST", "退", "ETF", "LOF", "指数", "基金", "转债")


def is_individual_stock(code, name):
    """Only A-share single names: 6 digits, no ST/退, no ETF/LOF/index/fund."""
    code = str(code or "").strip()
    name = str(name or "").strip()
    if len(code) != 6 or not code.isdigit():
        return False
    upper = name.upper()
    if any(marker.upper() in upper for marker in EXCLUDED_NAME_MARKERS):
        return False
    if code.startswith(ETF_PREFIXES):
        return False
    if code.startswith(("688", "689")) or code.startswith(("600", "601", "603", "605")):
        return True
    return code.startswith(("000", "001", "002", "003", "300", "301"))


def filter_universe(rows):
    """Keep only tradable single names; returns the filtered list unchanged."""
    kept = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if is_individual_stock(row.get("code") or row.get("代码"), row.get("name") or row.get("名称")):
            kept.append(row)
    return kept


def sma(values, window):
    if window <= 0 or len(values) < window:
        return None
    chunk = values[-window:]
    return sum(chunk) / float(window)


def ema(values, window):
    if window <= 0 or not values:
        return None
    alpha = 2.0 / (window + 1)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1 - alpha) * result
    return result


def _wilder(values, period):
    if period <= 0 or len(values) < period:
        return None
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = (result * (period - 1) + value) / period
    return result


def rsi(values, period=14):
    changes = [current - previous for previous, current in zip(values, values[1:])]
    gain = _wilder([max(value, 0) for value in changes], period)
    loss = _wilder([max(-value, 0) for value in changes], period)
    if gain is None or loss is None:
        return None
    if loss == 0:
        return 100.0 if gain else 50.0
    return 100.0 - 100.0 / (1.0 + gain / loss)


def macd(values, fast=12, slow=26, signal=9):
    """Signal is EMA of the DIF series. Histogram uses DIF minus DEA."""
    if not 0 < fast < slow or signal <= 0 or len(values) < slow:
        return None
    quick = lag = values[0]
    differences = []
    for value in values:
        quick += 2.0 / (fast + 1) * (value - quick)
        lag += 2.0 / (slow + 1) * (value - lag)
        differences.append(quick - lag)
    dif = differences[-1]
    dea = ema(differences, signal)
    return {"dif": round(dif, 4), "dea": round(dea, 4), "hist": round(dif - dea, 4)}


def volume_ratio(volumes, window=5):
    if len(volumes) < window + 1:
        return None
    base = sum(volumes[-window - 1:-1]) / float(window)
    if base <= 0:
        return None
    return round(volumes[-1] / base, 2)


def technical_summary(closes, volumes):
    """A bounded set of price and volume indicators with explicit missing windows."""
    closes = [float(x) for x in closes if finite(x) and x > 0]
    volumes = [float(x) for x in volumes if finite(x) and x >= 0]
    if len(closes) < 2:
        return {"bars": len(closes), "ready": False}
    averages = {f"ma{window}": sma(closes, window) for window in (5, 10, 20, 60, 120)}
    ratios = {f"chg_{n}d": round((closes[-1] / closes[-1-n] - 1) * 100, 2)
              if len(closes) > n else None for n in (1, 5, 20)}
    value = {
        "bars": len(closes), "ready": averages["ma20"] is not None, "last": round(closes[-1], 3),
        **{key: round(price, 3) if price is not None else None for key, price in averages.items()},
        **ratios, "rsi14": rsi(closes), "macd": macd(closes),
        "vol_ratio": volume_ratio(volumes) if len(volumes) == len(closes) else None,
    }
    if value["rsi14"] is not None:
        value["rsi14"] = round(value["rsi14"], 1)
    ma5, ma20 = averages["ma5"], averages["ma20"]
    if ma20 is not None:
        sigma = pstdev(closes[-20:])
        value["boll20"] = {"lower": round(ma20 - 2 * sigma, 3), "mid": round(ma20, 3),
                           "upper": round(ma20 + 2 * sigma, 3)}
        value["trend"] = "up" if ma5 > ma20 else "down" if ma5 < ma20 else "flat"
    if len(closes) >= 21:
        changes = [current / previous - 1 for previous, current in zip(closes[-21:-1], closes[-20:])]
        peak, drawdown = closes[-20], 0.0
        for close in closes[-20:]:
            peak = max(peak, close)
            drawdown = min(drawdown, close / peak - 1)
        value["volatility20_annualized_pct"] = round(pstdev(changes) * math.sqrt(252) * 100, 2)
        value["max_drawdown20_pct"] = round(drawdown * 100, 2)
    return value


def ohlcv_indicators(bars):
    closes = [bar["close"] for bar in bars]
    volumes = [bar.get("volume") for bar in bars]
    result = technical_summary(closes, volumes)
    if len(bars) >= 20:
        result["range20"] = {"low": min(bar["low"] for bar in bars[-20:]),
                             "high": max(bar["high"] for bar in bars[-20:])}
    ranges = [max(bar["high"] - bar["low"], abs(bar["high"] - previous["close"]),
                  abs(bar["low"] - previous["close"])) for previous, bar in zip(bars, bars[1:])]
    atr = _wilder(ranges, 14)
    result["atr14"] = round(atr, 4) if atr is not None else None
    if len(bars) >= 9:
        k = d = 50.0
        for index in range(8, len(bars)):
            window = bars[index - 8:index + 1]
            high, low = max(bar["high"] for bar in window), min(bar["low"] for bar in window)
            rsv = (closes[index] - low) * 100 / (high - low) if high > low else 50.0
            k = (2 * k + rsv) / 3
            d = (2 * d + k) / 3
        result["kdj9"] = {"k": round(k, 2), "d": round(d, 2), "j": round(3 * k - 2 * d, 2)}
    if len(closes) >= 2 and all(finite(volume) and volume >= 0 for volume in volumes):
        result["obv"] = round(sum(volume * ((current > prior) - (current < prior))
                                  for prior, current, volume in zip(closes, closes[1:], volumes[1:])), 2)
    return result


def rank_candidates(rows, *, limit=10):
    """Order by a simple, explainable score: momentum + volume, no black box."""
    scored = []
    for row in rows or []:
        tech = row.get("technical") or {}
        chg = tech.get("chg_1d")
        vol = tech.get("vol_ratio")
        rsi_value = tech.get("rsi14")
        if not isinstance(chg, (int, float)) or not isinstance(vol, (int, float)):
            continue
        if isinstance(rsi_value, (int, float)) and rsi_value > 80:
            continue  # chasing an overbought name is not a plan
        score = chg * 1.0 + (vol - 1.0) * 2.0
        scored.append({**row, "score": round(score, 2)})
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:limit]


def clamp(value, low=0.0, high=1.0):
    if value != value:  # NaN guard
        return low
    return max(low, min(high, value))


def safe_div(a, b):
    if not b:
        return None
    return a / b


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def kline_summary(bars, n=5):
    """Compact weekly view: last n daily bars plus one aggregated week bar.

    Bars arrive newest-last with open/high/low/close/volume keys. Missing values
    stay None rather than being filled with guesses.
    """
    usable = [b for b in (bars or []) if isinstance(b, dict) and b.get("close") is not None]
    if not usable:
        return {"days": [], "week": None}
    tail = usable[-n:]
    days = []
    for bar in tail:
        o, h, l, c = bar.get("open"), bar.get("high"), bar.get("low"), bar.get("close")
        days.append({"date": str(bar.get("date"))[:10], "open": o, "high": h, "low": l,
                     "close": c, "volume": bar.get("volume")})
    week = {
        "open": tail[0].get("open"),
        "high": max((b.get("high") for b in tail if isinstance(b.get("high"), (int, float))), default=None),
        "low": min((b.get("low") for b in tail if isinstance(b.get("low"), (int, float))), default=None),
        "close": tail[-1].get("close"),
        "volume": sum(b.get("volume") or 0 for b in tail),
        "days": len(tail),
    }
    if week["open"] and week["close"]:
        week["change_pct"] = round((week["close"] / week["open"] - 1) * 100, 2)
    else:
        week["change_pct"] = None
    return {"days": days, "week": week}


def sanitize_bars(bars, *, max_move_pct=21.0):
    """Flag bars whose close moves more than one daily limit from the previous close."""
    clean, dropped, previous = [], [], None
    for bar in bars or []:
        try:
            close = float(bar.get("close"))
            high = float(bar.get("high"))
            low = float(bar.get("low"))
        except (AttributeError, TypeError, ValueError):
            dropped.append({"bar": bar, "reason": "ohlc_missing"})
            continue
        if not all(math.isfinite(value) for value in (close, high, low)) or not 0 < low <= close <= high:
            dropped.append({"bar": bar, "reason": "ohlc_not_positive"})
            continue
        if previous is not None:
            move = (close / previous - 1.0) * 100.0
            if abs(move) > max_move_pct:
                dropped.append({"bar": bar, "reason": "move_%.1f" % move})
                previous = close
                continue
        clean.append({**bar, "close": close, "high": high, "low": low})
        previous = close
    return clean, dropped
