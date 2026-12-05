"""内置历史模拟回测引擎 & 本地实时纸面模拟仓。

让用户无需绑定同花顺账号也能：
1. 在「历史模拟模式」里拉取真实 A 股前复权历史日线（或零网络离线内置多剧本历史行情），
   逐日推进或让大肥鱼 AI 按你的 RPG 属性加点自动跑完一段完整行情；
2. 在「本地纸面模拟仓」里用实时行情演练买卖（严格遵守 100 股整数倍、T+1 与资金护栏）。
"""

from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import feed, market_live, style_rpg

LOT = 100
COMMISSION_RATE = 0.00025
STAMP_TAX_SELL = 0.0005

DEFAULT_CATALOG: dict[str, dict[str, Any]] = {
    "588000": {"name": "科创50ETF", "sector": "科创宽基", "base": 1.18, "vol": 0.026, "drift": 0.0028},
    "159915": {"name": "创业板ETF", "sector": "成长宽基", "base": 2.25, "vol": 0.022, "drift": 0.0020},
    "510300": {"name": "沪深300ETF", "sector": "权重宽基", "base": 3.92, "vol": 0.012, "drift": 0.0010},
    "688981": {"name": "中芯国际", "sector": "半导体", "base": 92.0, "vol": 0.036, "drift": 0.0038},
    "300308": {"name": "中际旭创", "sector": "光模块", "base": 140.0, "vol": 0.042, "drift": 0.0030},
    "600410": {"name": "华胜天成", "sector": "算力信创", "base": 16.4, "vol": 0.040, "drift": 0.0032},
    "000823": {"name": "超声电子", "sector": "PCB电子", "base": 17.8, "vol": 0.034, "drift": 0.0029},
    "002583": {"name": "海能达", "sector": "通信题材", "base": 11.6, "vol": 0.038, "drift": 0.0026},
    "000100": {"name": "TCL科技", "sector": "显示面板", "base": 4.45, "vol": 0.025, "drift": 0.0014},
    "600519": {"name": "贵州茅台", "sector": "白酒龙头", "base": 1520.0, "vol": 0.018, "drift": 0.0008},
}

SCENARIOS: dict[str, dict[str, Any]] = {
    "recent_60": {
        "id": "recent_60",
        "name": "真实历史 · 近 60 交易日（前复权）",
        "desc": "直连腾讯拉取观察池 + 上证指数最近 60 个真实交易日前复权日线（自动本地缓存）。",
        "days": 60,
        "seed": 0,
        "real": True,
    },
    "recent_120": {
        "id": "recent_120",
        "name": "真实历史 · 近 120 交易日（半年）",
        "desc": "真实前复权日线半年窗口，检验策略穿越震荡与主升段的能力。",
        "days": 120,
        "seed": 0,
        "real": True,
    },
    "recent_240": {
        "id": "recent_240",
        "name": "真实历史 · 近 1 年（240 交易日）",
        "desc": "真实完整年度行情 + 真实上证指数基准，完整统计收益回撤比与胜率。",
        "days": 240,
        "seed": 0,
        "real": True,
    },
    "custom_range": {
        "id": "custom_range",
        "name": "真实历史 · 自定义起止日期",
        "desc": "指定任意 YYYY-MM-DD ~ YYYY-MM-DD 真实历史区间进行回放与 A/B 对比。",
        "days": 120,
        "seed": 0,
        "real": True,
    },
    "offline_demo": {
        "id": "offline_demo",
        "name": "离线演示切片（无网兜底）",
        "desc": "仅在无外网且无本地缓存时兜底使用，联网后切回真实历史即可。",
        "days": 65,
        "seed": 202612,
        "real": False,
    },
}


def _trading_dates(n: int) -> list[str]:
    d = date(2026, 7, 1)
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _synth_series(codes: list[str], scenario_id: str) -> tuple[list[str], dict[str, list[dict[str, Any]]], dict[str, str]]:
    sc = SCENARIOS.get(scenario_id, SCENARIOS["offline_demo"])
    n_days = sc["days"]
    dates = _trading_dates(n_days)
    rng = random.Random(sc["seed"] or 202612)
    series: dict[str, list[dict[str, Any]]] = {}
    names: dict[str, str] = {}

    # Market factor per day so breadth & sector correlation feel authentic
    mkt_ret = []
    for i in range(n_days):
        if scenario_id == "bull_sprint":
            mu, sig = (0.0055 if i < 40 else 0.0015), 0.011
        elif scenario_id == "crash_survival":
            mu, sig = (-0.0065 if i < 38 else (-0.002 if i < 50 else 0.004)), 0.014
        else:  # rollercoaster
            if i < 24:
                mu, sig = 0.0052, 0.011
            elif i < 36:
                mu, sig = -0.0125, 0.018
            elif i < 44:
                mu, sig = -0.0015, 0.013
            else:
                mu, sig = 0.0060, 0.012
        mkt_ret.append(rng.gauss(mu, sig))

    for code in codes:
        meta = DEFAULT_CATALOG.get(code) or {
            "name": f"标的{code}", "sector": "自选", "base": 12.0 + (int(code[-2:]) % 30), "vol": 0.032, "drift": 0.0018
        }
        names[code] = meta["name"]
        digits = 3 if code.startswith(("5", "15", "16")) else 2
        px = float(meta["base"])
        bars = []
        beta = 0.75 if code == "510300" else (1.15 if code.startswith(("588", "159")) else 1.35)
        for i, day in enumerate(dates):
            r = mkt_ret[i] * beta + rng.gauss(meta["drift"], meta["vol"] * 0.7)
            cap = 0.195 if code.startswith(("30", "688")) else 0.098
            r = max(-cap, min(cap, r))
            prev = px
            close = round(max(0.5, prev * (1.0 + r)), digits)
            op = round(max(0.5, prev * (1.0 + rng.gauss(0, 0.006))), digits)
            hi = round(max(op, close) * (1.0 + abs(rng.gauss(0, 0.01))), digits)
            lo = round(min(op, close) * (1.0 - abs(rng.gauss(0, 0.01))), digits)
            vol_base = 180000.0
            vol = round(vol_base * (0.7 + abs(r) * 28 + rng.uniform(0.1, 0.8)), 0)
            bars.append({"date": day, "open": op, "high": hi, "low": lo, "close": close, "volume": vol})
            px = close
        series[code] = bars
    return dates, series, names


def _real_series(
    codes: list[str],
    days: int = 60,
    *,
    cache_dir: Path | None = None,
    start_date: str = "",
    end_date: str = "",
) -> tuple[list[str], dict[str, list[dict[str, Any]]], dict[str, str], list[dict[str, Any]], str]:
    """并发/缓存拉取真实 A 股前复权日线 + 真实上证指数基准日线。"""
    need_bars = max(days + 35, 320 if (start_date or end_date) else days + 40)
    raw: dict[str, dict[str, dict[str, Any]]] = {}
    names: dict[str, str] = {}
    source_tag = "real_tencent_live"

    quotes = market_live.fetch_rich_quotes(codes, timeout=4.0)
    for code in codes:
        names[code] = (quotes.get(code) or {}).get("name") or DEFAULT_CATALOG.get(code, {}).get("name", code)
        bars, src = market_live.fetch_real_daily_bars(code, count=need_bars, cache_dir=cache_dir)
        if src == "real_tencent_cached":
            source_tag = "real_tencent_cached"
        if len(bars) >= 30:
            raw[code] = {b["date"]: b for b in bars}

    bench_bars_raw, _ = market_live.fetch_real_daily_bars("sh000001", count=need_bars, cache_dir=cache_dir)
    bench_map = {b["date"]: b for b in bench_bars_raw}

    if len(raw) < 1:
        dates, series, snames = _synth_series(codes, "offline_demo")
        return dates, series, snames, [], "offline_demo_fallback"

    # Intersect dates across valid symbols
    common = sorted(set.intersection(*(set(m.keys()) for m in raw.values())))
    if start_date:
        # Include 22 warmup days before start_date if available
        start_idx = next((i for i, d in enumerate(common) if d >= start_date), 0)
        lo_idx = max(0, start_idx - 22)
        hi_idx = len(common)
        if end_date:
            hi_idx = next((i for i, d in enumerate(common) if d > end_date), len(common))
        dates = common[lo_idx:hi_idx]
    else:
        dates = common[-min(len(common), days + 22):]

    if len(dates) < 28:
        dates = common[-min(len(common), max(30, days + 22)):]
    if len(dates) < 15:
        dates, series, snames = _synth_series(codes, "offline_demo")
        return dates, series, snames, [], "offline_demo_fallback"

    series = {code: [raw[code][d] for d in dates] for code in raw}
    bench_aligned = [bench_map[d] for d in dates if d in bench_map]
    return dates, series, names, bench_aligned, source_tag


def _rsi(closes: list[float], n: int = 14) -> float | None:
    if len(closes) < n + 1:
        return None
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
    return 100.0 if al == 0 else round(100 - 100 / (1 + ag / al), 2)


def _ema(vals: list[float], n: int) -> list[float]:
    k = 2.0 / (n + 1)
    e = vals[0]
    out = [e]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def _macd(closes: list[float]) -> dict[str, Any] | None:
    if len(closes) < 35:
        return None
    ef, es = _ema(closes, 12), _ema(closes, 26)
    dif = [a - b for a, b in zip(ef, es)]
    dea = _ema(dif, 9)
    hist = (dif[-1] - dea[-1]) * 2
    return {"dif": round(dif[-1], 3), "dea": round(dea[-1], 3), "hist": round(hist, 3),
            "cross": "golden" if dif[-1] > dea[-1] else "dead"}


def build_kline_payload(
    code: str,
    bars: list[dict[str, Any]],
    *,
    name: str | None = None,
    source: str = "sim",
    limit: int = 60,
) -> dict[str, Any]:
    """将 OHLC 日线 enriched 为前端可直接渲染的 K 线 + MA5/10/20 + RSI/MACD 数据包。"""
    clean_code = str(code).strip()[-6:]
    digits = 3 if clean_code.startswith(("5", "15", "16")) else 2
    closes_all = [float(b["close"]) for b in bars]
    enriched: list[dict[str, Any]] = []
    for i, b in enumerate(bars):
        c_slice = closes_all[: i + 1]
        ma5 = round(sum(c_slice[-5:]) / 5, digits) if len(c_slice) >= 5 else None
        ma10 = round(sum(c_slice[-10:]) / 10, digits) if len(c_slice) >= 10 else None
        ma20 = round(sum(c_slice[-20:]) / 20, digits) if len(c_slice) >= 20 else None
        enriched.append({
            "date": b["date"],
            "open": round(float(b["open"]), digits),
            "high": round(float(b["high"]), digits),
            "low": round(float(b["low"]), digits),
            "close": round(float(b["close"]), digits),
            "volume": float(b.get("volume") or 0.0),
            "ma5": ma5,
            "ma10": ma10,
            "ma20": ma20,
        })
    tail = enriched[-max(10, int(limit)):]
    last = tail[-1] if tail else None
    prev = tail[-2] if len(tail) >= 2 else last
    pct = round((last["close"] / prev["close"] - 1) * 100, 2) if (last and prev and prev["close"] > 0) else 0.0
    hi20 = round(max(b["high"] for b in tail[-20:]), digits) if len(tail) >= 5 else (last["high"] if last else None)
    lo20 = round(min(b["low"] for b in tail[-20:]), digits) if len(tail) >= 5 else (last["low"] if last else None)
    return {
        "ok": bool(tail),
        "code": clean_code,
        "name": name or DEFAULT_CATALOG.get(clean_code, {}).get("name", clean_code),
        "source": source,
        "digits": digits,
        "count": len(tail),
        "latest": {
            "date": last["date"] if last else None,
            "close": last["close"] if last else None,
            "pct": pct,
            "ma5": last["ma5"] if last else None,
            "ma10": last["ma10"] if last else None,
            "ma20": last["ma20"] if last else None,
            "hi20": hi20,
            "lo20": lo20,
            "rsi14": _rsi(closes_all),
            "macd": _macd(closes_all),
        },
        "bars": tail,
    }


class HistorySimulator:
    """可逐日推进、可一键 AI 托管跑完的真实 A 股历史回测引擎（支持本地缓存与上证指数基准）。"""

    def __init__(
        self,
        codes: list[str] | None = None,
        scenario: str = "recent_60",
        initial_cash: float = 1_000_000.0,
        *,
        cache_dir: Path | None = None,
        offline_only: bool = False,
    ):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.offline_only = bool(offline_only)
        self.bench_bars: list[dict[str, Any]] = []
        self.bench_by_date: dict[str, dict[str, Any]] = {}
        self.data_source = "real_tencent_live"
        self.start_date = ""
        self.end_date = ""
        self.reset(
            codes or ["588000", "159915", "510300", "688981", "600410", "000823", "002583", "000100"],
            "offline_demo" if offline_only else scenario,
            initial_cash,
        )

    def reset(
        self,
        codes: list[str],
        scenario: str = "recent_60",
        initial_cash: float = 1_000_000.0,
        *,
        start_date: str = "",
        end_date: str = "",
    ) -> dict[str, Any]:
        clean = [c[-6:] for c in codes if isinstance(c, str) and len(c.strip()) >= 6][:16]
        if not clean:
            clean = ["588000", "159915", "510300", "688981", "000823"]
        # Legacy scenario name compatibility
        if scenario in ("rollercoaster", "bull_sprint", "crash_survival"):
            scenario = "offline_demo"
        elif scenario == "real_tencent":
            scenario = "recent_60"
        self.scenario = scenario if scenario in SCENARIOS else "recent_60"
        self.start_date = str(start_date or "").strip()
        self.end_date = str(end_date or "").strip()

        sc_meta = SCENARIOS[self.scenario]
        if sc_meta.get("real") and not self.offline_only:
            dates, series, names, bench_bars, src = _real_series(
                clean,
                days=int(sc_meta["days"]),
                cache_dir=self.cache_dir,
                start_date=self.start_date,
                end_date=self.end_date,
            )
            self.bench_bars = bench_bars
            self.bench_by_date = {b["date"]: b for b in bench_bars}
            self.data_source = src
        else:
            dates, series, names = _synth_series(clean, "offline_demo")
            self.bench_bars = []
            self.bench_by_date = {}
            self.data_source = "offline_demo"

        self.dates = dates
        self.series = series
        self.names = names
        self.codes = list(series.keys())
        self.warmup = min(21, max(5, len(dates) // 3))
        self.idx = self.warmup
        self.initial_cash = float(initial_cash)
        self.cash = float(initial_cash)
        self.positions: dict[str, dict[str, Any]] = {}
        self.trades: list[dict[str, Any]] = []
        self.equity_curve: list[dict[str, Any]] = []
        self.peak_equity = float(initial_cash)
        self.max_drawdown = 0.0
        self.last_mood = "idle"
        src_desc = "真实前复权历史日线" if self.data_source.startswith("real_") else "离线演示行情"
        self.last_speech = f"已载入 {src_desc}（{self.dates[self.warmup]} ~ {self.dates[-1]}，共 {len(self.dates) - self.warmup} 个交易日）。"
        self._record_nav()
        return self.snapshot()

    def _bar(self, code: str, idx: int | None = None) -> dict[str, Any]:
        i = self.idx if idx is None else idx
        return self.series[code][min(i, len(self.series[code]) - 1)]

    def _equity(self) -> tuple[float, float]:
        mv = 0.0
        for code, pos in self.positions.items():
            px = self._bar(code)["close"]
            mv += pos["shares"] * px
        return round(self.cash + mv, 2), round(mv, 2)

    def _record_nav(self) -> None:
        total, mv = self._equity()
        if total > self.peak_equity:
            self.peak_equity = total
        dd = (total / self.peak_equity - 1.0) * 100 if self.peak_equity > 0 else 0.0
        if dd < self.max_drawdown:
            self.max_drawdown = dd
        day = self.dates[self.idx]
        # Benchmark: real Shanghai Composite (sh000001) when available, else equal-weight pool
        w_day = self.dates[self.warmup]
        if self.bench_by_date and w_day in self.bench_by_date and day in self.bench_by_date:
            b0 = self.bench_by_date[w_day]["close"]
            b1 = self.bench_by_date[day]["close"]
            bench_nav = round(self.initial_cash * (b1 / b0), 2) if b0 > 0 else self.initial_cash
        else:
            bench = 0.0
            for c in self.codes:
                base = self.series[c][self.warmup]["close"]
                cur = self._bar(c)["close"]
                bench += (cur / base) if base > 0 else 1.0
            bench_nav = round(self.initial_cash * (bench / max(1, len(self.codes))), 2)
        point = {
            "date": day,
            "total": total,
            "cash": round(self.cash, 2),
            "market_value": mv,
            "equity_pct": round(mv / total * 100, 1) if total > 0 else 0.0,
            "pnl_pct": round((total / self.initial_cash - 1) * 100, 2),
            "bench_pct": round((bench_nav / self.initial_cash - 1) * 100, 2),
            "drawdown_pct": round(dd, 2),
        }
        if self.equity_curve and self.equity_curve[-1]["date"] == day:
            self.equity_curve[-1] = point
        else:
            self.equity_curve.append(point)

    def market_candidates(self, raw_stats: dict[str, Any] | None = None) -> tuple[float, list[dict[str, Any]]]:
        up = down = 0
        raw_cands = []
        for code in self.codes:
            bars = self.series[code][: self.idx + 1]
            cur = bars[-1]
            prev = bars[-2] if len(bars) >= 2 else cur
            pct = round((cur["close"] / prev["close"] - 1) * 100, 2) if prev["close"] > 0 else 0.0
            if pct > 0:
                up += 1
            elif pct < 0:
                down += 1
            closes = [b["close"] for b in bars]
            highs = [b["high"] for b in bars]
            vols = [b["volume"] for b in bars]
            digits = 3 if code.startswith(("5", "15", "16")) else 2
            ma5 = round(sum(closes[-5:]) / 5, digits) if len(closes) >= 5 else None
            ma10 = round(sum(closes[-10:]) / 10, digits) if len(closes) >= 10 else None
            ma20 = round(sum(closes[-20:]) / 20, digits) if len(closes) >= 20 else None
            hi20 = round(max(highs[-20:]), digits) if len(highs) >= 20 else None
            vol_ma5 = sum(vols[-6:-1]) / 5 if len(vols) >= 6 else (vols[-1] or 1.0)
            vr = round(vols[-1] / vol_ma5, 2) if vol_ma5 > 0 else 1.0
            raw_cands.append({
                "code": code,
                "name": self.names.get(code, code),
                "price": cur["close"],
                "pct": pct,
                "vr": vr,
                "ma5": ma5,
                "ma10": ma10,
                "ma20": ma20,
                "hi20": hi20,
                "dist_hi20_pct": round((cur["close"] / hi20 - 1) * 100, 1) if hi20 else None,
                "rsi14": _rsi(closes),
                "macd": _macd(closes),
                "bar_date": cur["date"],
                "bars_tail": bars[-30:],
            })
        ratio = round(up / down, 2) if down > 0 else (9.99 if up > 0 else 1.0)
        scored = [style_rpg.score_candidate(c, raw_stats, breadth_ratio=ratio) for c in raw_cands]
        scored.sort(key=lambda c: (0 if c["verdict"] != "BLOCK" else 1, -(c["score"]), c["code"]))
        return ratio, scored

    def place_order(self, side: str, code: str, shares: int, reason: str = "手动模拟委托") -> dict[str, Any]:
        side = side.lower()
        code = code[-6:]
        if code not in self.series:
            return {"ok": False, "error": "code_not_in_simulation"}
        if shares <= 0 or shares % LOT != 0:
            return {"ok": False, "error": "quantity_must_be_multiple_of_100"}
        px = self._bar(code)["close"]
        day = self.dates[self.idx]

        if side == "buy":
            gross = px * shares
            fee = max(5.0, gross * COMMISSION_RATE)
            need = gross + fee
            if need > self.cash:
                return {"ok": False, "error": "insufficient_cash"}
            self.cash -= need
            pos = self.positions.get(code)
            if pos:
                total_cost = pos["avg_cost"] * pos["shares"] + need
                pos["shares"] += shares
                pos["avg_cost"] = round(total_cost / pos["shares"], 4)
                pos["peak_px"] = max(pos["peak_px"], px)
                pos["locked_today"] = pos.get("locked_today", 0) + shares
                pos["last_buy_day"] = day
            else:
                self.positions[code] = {
                    "code": code,
                    "name": self.names.get(code, code),
                    "shares": shares,
                    "avg_cost": round(need / shares, 4),
                    "peak_px": px,
                    "locked_today": shares,
                    "last_buy_day": day,
                    "weak_days": 0,
                }
            rec = {"date": day, "side": "buy", "code": code, "name": self.names.get(code, code),
                   "price": px, "shares": shares, "amount": round(gross, 2), "reason": reason[:100]}
            self.trades.append(rec)
            self._record_nav()
            return {"ok": True, "trade": rec}

        if side == "sell":
            pos = self.positions.get(code)
            if not pos:
                return {"ok": False, "error": "no_position"}
            sellable = pos["shares"] - (pos.get("locked_today", 0) if pos.get("last_buy_day") == day else 0)
            if shares > sellable:
                return {"ok": False, "error": f"t_plus_1_locked_sellable_{sellable}"}
            gross = px * shares
            fee = max(5.0, gross * COMMISSION_RATE) + gross * STAMP_TAX_SELL
            pnl = round((px - pos["avg_cost"]) * shares - fee, 2)
            self.cash += gross - fee
            pos["shares"] -= shares
            if pos["shares"] <= 0:
                self.positions.pop(code, None)
            rec = {"date": day, "side": "sell", "code": code, "name": self.names.get(code, code),
                   "price": px, "shares": shares, "amount": round(gross, 2), "pnl": pnl, "reason": reason[:100]}
            self.trades.append(rec)
            self._record_nav()
            return {"ok": True, "trade": rec}

        return {"ok": False, "error": "invalid_side"}

    def step(self, raw_stats: dict[str, Any] | None = None, *, ai_trade: bool = False) -> dict[str, Any]:
        if self.idx >= len(self.dates) - 1:
            self.last_speech = "这段历史行情已经全部跑完啦！可以切换剧本或重调 RPG 加点再来一局~"
            return self.snapshot(raw_stats)
        self.idx += 1
        day = self.dates[self.idx]
        # Reset T+1 lock for new trading day & update peaks / weak streak
        for code, pos in list(self.positions.items()):
            pos["locked_today"] = 0
            cur_px = self._bar(code)["close"]
            pos["peak_px"] = max(pos["peak_px"], cur_px)

        ratio, cands = self.market_candidates(raw_stats)
        by_code = {c["code"]: c for c in cands}
        p = style_rpg.derive_params(raw_stats)
        orders_today = 0
        actions_note = []

        if ai_trade:
            # 1) Hard stop / trailing profit lock / weak rotation sells first
            for code, pos in list(self.positions.items()):
                if orders_today >= p["max_orders_per_day"]:
                    break
                c = by_code.get(code)
                if not c:
                    continue
                px = c["price"]
                pnl_pct = (px / pos["avg_cost"] - 1) * 100
                peak_pnl = (pos["peak_px"] / pos["avg_cost"] - 1) * 100
                is_etf = code.startswith(("5", "15", "16"))
                is_20cm = code.startswith(("30", "688"))
                stop_line = p["hard_stop_etf_pct"] if is_etf else (p["hard_stop_20cm_pct"] if is_20cm else p["hard_stop_stock_pct"])

                if c["ma5"] and px < c["ma5"]:
                    pos["weak_days"] = pos.get("weak_days", 0) + 1
                else:
                    pos["weak_days"] = 0

                sell_qty = 0
                sell_reason = ""
                if pnl_pct <= stop_line:
                    sell_qty = pos["shares"]
                    sell_reason = f"触发硬止损 {pnl_pct:.1f}% ≤ {stop_line}%"
                elif peak_pnl >= p["profit_lock_trigger_pct"] and (peak_pnl - pnl_pct) >= p["profit_lock_drawdown_pp"]:
                    sell_qty = (pos["shares"] // 2 // LOT) * LOT or pos["shares"]
                    sell_reason = f"浮盈回撤锁利(峰{peak_pnl:+.1f}%→{pnl_pct:+.1f}%)"
                elif pos["weak_days"] >= p["weak_rotate_days"] and c["verdict"] in ("WATCH", "BLOCK"):
                    sell_qty = pos["shares"]
                    sell_reason = f"连续{pos['weak_days']}日破MA5换弱留强"

                if sell_qty >= LOT:
                    res = self.place_order("sell", code, sell_qty, sell_reason)
                    if res.get("ok"):
                        orders_today += 1
                        actions_note.append(f"卖{c['name']}({sell_reason})")

            # 2) Right-side buys according to RPG target equity & concentration
            total, mv = self._equity()
            target_eq = p["target_equity_band"][1] if ratio >= p["g1_full_ratio"] else (
                p["target_equity_band"][0] if ratio >= p["g1_block_ratio"] else 0.0
            )
            if target_eq > 0 and mv / max(total, 1.0) < target_eq - 0.05:
                for c in cands:
                    if orders_today >= p["max_orders_per_day"]:
                        break
                    if c["verdict"] not in ("STRONG_BUY", "ALLOW"):
                        continue
                    code = c["code"]
                    if code not in self.positions and len(self.positions) >= p["max_holdings"]:
                        continue
                    is_etf = code.startswith(("5", "15", "16"))
                    cap_ratio = p["max_etf_position"] if is_etf else p["max_single_position"]
                    cur_val = self.positions[code]["shares"] * c["price"] if code in self.positions else 0.0
                    room_single = total * cap_ratio - cur_val
                    room_total = total * target_eq - mv
                    budget = min(self.cash * 0.96, room_single, room_total)
                    if budget < c["price"] * LOT * 2:
                        continue
                    qty = int(budget // (c["price"] * LOT)) * LOT
                    if qty >= LOT:
                        res = self.place_order("buy", code, qty, f"{c['verdict']} {c['score']}分(宽度{ratio})")
                        if res.get("ok"):
                            orders_today += 1
                            total, mv = self._equity()
                            actions_note.append(f"买{c['name']} {qty}股")

        self._record_nav()
        # Update DaFeiYu anime mood & dramatic speech!
        prev_nav = self.equity_curve[-2]["total"] if len(self.equity_curve) >= 2 else self.initial_cash
        cur_nav = self.equity_curve[-1]["total"]
        day_pnl_pct = (cur_nav / prev_nav - 1) * 100 if prev_nav > 0 else 0.0
        total_pnl = self.equity_curve[-1]["pnl_pct"]
        if day_pnl_pct <= -2.2 or any("硬止损" in a for a in actions_note):
            self.last_mood = "panic"
            self.last_speech = f"呜哇！！{day} 单日回撤 {day_pnl_pct:+.2f}%！瞳孔地震中… {'；'.join(actions_note) or '死守止损纪律绝不摊平！'}"
        elif day_pnl_pct >= 1.8 or total_pnl >= 8.0:
            self.last_mood = "profit"
            self.last_speech = f"噗！！{day} 单日大赚 {day_pnl_pct:+.2f}%（累计 {total_pnl:+.2f}%）！大肥鱼今天加餐三碗白饭！{' ' + '；'.join(actions_note) if actions_note else ''}"
        elif actions_note:
            self.last_mood = "scan"
            self.last_speech = f"{day} 雷达锁定动作：{'；'.join(actions_note)}（市场宽度 {ratio}）"
        else:
            self.last_mood = "idle"
            self.last_speech = f"{day} 盘面平稳（单日 {day_pnl_pct:+.2f}%，宽度 {ratio}），按既定属性持仓观察中~"

        return self.snapshot(raw_stats)

    def snapshot(self, raw_stats: dict[str, Any] | None = None) -> dict[str, Any]:
        total, mv = self._equity()
        ratio, cands = self.market_candidates(raw_stats)
        p = style_rpg.derive_params(raw_stats)
        pos_rows = []
        for code, pos in self.positions.items():
            px = self._bar(code)["close"]
            pnl_pct = round((px / pos["avg_cost"] - 1) * 100, 2)
            is_etf = code.startswith(("5", "15", "16"))
            is_20cm = code.startswith(("30", "688"))
            stop_line = p["hard_stop_etf_pct"] if is_etf else (p["hard_stop_20cm_pct"] if is_20cm else p["hard_stop_stock_pct"])
            dist_stop = round(pnl_pct - stop_line, 2)
            pos_rows.append({
                "code": code,
                "name": pos["name"],
                "shares": pos["shares"],
                "avg_cost": round(pos["avg_cost"], 3 if is_etf else 2),
                "price": px,
                "market_value": round(pos["shares"] * px, 2),
                "weight_pct": round(pos["shares"] * px / total * 100, 1) if total > 0 else 0.0,
                "pnl_pct": pnl_pct,
                "stop_line_pct": stop_line,
                "dist_to_stop_pp": dist_stop,
            })
        pos_rows.sort(key=lambda r: r["market_value"], reverse=True)
        return {
            "scenario": self.scenario,
            "scenario_meta": SCENARIOS[self.scenario],
            "data_source": self.data_source,
            "benchmark_name": "上证指数" if self.bench_by_date else "观察池等权",
            "date_range": [self.dates[self.warmup], self.dates[-1]],
            "date": self.dates[self.idx],
            "day_index": self.idx - self.warmup + 1,
            "total_days": len(self.dates) - self.warmup,
            "finished": self.idx >= len(self.dates) - 1,
            "account": {
                "total_assets": total,
                "cash": round(self.cash, 2),
                "market_value": mv,
                "equity_pct": round(mv / total * 100, 1) if total > 0 else 0.0,
                "pnl_amount": round(total - self.initial_cash, 2),
                "pnl_pct": round((total / self.initial_cash - 1) * 100, 2),
                "bench_pct": self.equity_curve[-1]["bench_pct"] if self.equity_curve else 0.0,
                "alpha_pct": round(
                    ((total / self.initial_cash - 1) * 100) - (self.equity_curve[-1]["bench_pct"] if self.equity_curve else 0.0),
                    2,
                ),
                "day_pnl_amount": round(
                    total - (self.equity_curve[-2]["total"] if len(self.equity_curve) >= 2 else self.initial_cash),
                    2,
                ),
                "day_pnl_pct": round(
                    (total / (self.equity_curve[-2]["total"] if len(self.equity_curve) >= 2 else self.initial_cash) - 1) * 100,
                    2,
                ) if self.initial_cash > 0 else 0.0,
                "max_drawdown_pct": round(self.max_drawdown, 2),
            },
            "breadth_ratio": ratio,
            "positions": pos_rows,
            "candidates": cands,
            "equity_curve": self.equity_curve,
            "trades": list(reversed(self.trades[-40:])),
            "mood": self.last_mood,
            "speech": self.last_speech,
        }

    def trade_markers_for(self, code: str) -> list[dict[str, Any]]:
        c = str(code).strip()[-6:]
        return [
            {"date": t["date"], "side": t["side"], "price": t["price"], "shares": t["shares"], "reason": t.get("reason", "")}
            for t in self.trades
            if t.get("code") == c
        ]

    def kline_for(self, code: str, *, limit: int = 90, period: str = "daily") -> dict[str, Any]:
        c = str(code).strip()[-6:]
        if c not in self.series:
            return {"ok": False, "code": c, "error": "code_not_in_simulation", "bars": []}
        bars = self.series[c][: self.idx + 1]
        return market_live.compute_full_technicals(
            c,
            bars,
            name=self.names.get(c, c),
            source=f"sim:{self.data_source}",
            period=period,
            limit=limit,
            trade_markers=self.trade_markers_for(c),
        )

    def _clone_fresh(self) -> "HistorySimulator":
        sim = HistorySimulator.__new__(HistorySimulator)
        sim.cache_dir = self.cache_dir
        sim.offline_only = self.offline_only
        sim.bench_bars = self.bench_bars
        sim.bench_by_date = self.bench_by_date
        sim.data_source = self.data_source
        sim.start_date = self.start_date
        sim.end_date = self.end_date
        sim.scenario = self.scenario
        sim.dates = list(self.dates)
        sim.series = self.series
        sim.names = dict(self.names)
        sim.codes = list(self.codes)
        sim.warmup = self.warmup
        sim.idx = self.warmup
        sim.initial_cash = self.initial_cash
        sim.cash = self.initial_cash
        sim.positions = {}
        sim.trades = []
        sim.equity_curve = []
        sim.peak_equity = self.initial_cash
        sim.max_drawdown = 0.0
        sim.last_mood = "idle"
        sim.last_speech = ""
        sim._record_nav()
        return sim

    def compare_presets(
        self,
        custom_stats: dict[str, Any] | None = None,
        *,
        custom_name: str = "当前自定义流派",
    ) -> dict[str, Any]:
        """在同一份历史行情切片上，将当前自定义 RPG 属性与 4 大预设流派做 A/B 同场回测对比。"""
        lineup: list[tuple[str, str, dict[str, int], bool]] = []
        if custom_stats is not None:
            lineup.append(("custom", custom_name, style_rpg.normalize_stats(custom_stats), True))
        for pid, preset in style_rpg.PRESETS.items():
            lineup.append((pid, preset["name"], style_rpg.normalize_stats(preset["stats"]), False))

        results: list[dict[str, Any]] = []
        bench_pct = 0.0
        for item_id, label, st, is_custom in lineup:
            sim = self._clone_fresh()
            while sim.idx < len(sim.dates) - 1:
                sim.step(st, ai_trade=True)
            last_pt = sim.equity_curve[-1] if sim.equity_curve else {"pnl_pct": 0.0, "bench_pct": 0.0, "equity_pct": 0.0}
            bench_pct = float(last_pt.get("bench_pct", 0.0))
            pnl_pct = float(last_pt.get("pnl_pct", 0.0))
            mdd = float(round(sim.max_drawdown, 2))
            sells = [t for t in sim.trades if t.get("side") == "sell"]
            wins = [t for t in sells if float(t.get("pnl") or 0.0) > 0]
            win_rate = round(len(wins) / len(sells) * 100, 1) if sells else None
            ratio = round(pnl_pct / abs(mdd), 2) if mdd < -0.05 else (round(pnl_pct, 2) if pnl_pct > 0 else 0.0)
            results.append({
                "id": item_id,
                "name": label,
                "is_custom": is_custom,
                "stats": st,
                "pnl_pct": round(pnl_pct, 2),
                "alpha_pct": round(pnl_pct - bench_pct, 2),
                "max_drawdown_pct": mdd,
                "return_dd_ratio": ratio,
                "win_rate_pct": win_rate,
                "trades_count": len(sim.trades),
                "sell_count": len(sells),
                "final_equity_pct": float(last_pt.get("equity_pct", 0.0)),
                "curve": [{"date": pt["date"], "pnl_pct": pt["pnl_pct"]} for pt in sim.equity_curve],
            })

        results.sort(key=lambda r: (r["pnl_pct"], r["return_dd_ratio"]), reverse=True)
        return {
            "ok": True,
            "scenario": self.scenario,
            "scenario_name": SCENARIOS[self.scenario]["name"],
            "days": len(self.dates) - self.warmup,
            "date_range": [self.dates[self.warmup], self.dates[-1]],
            "bench_pct": round(bench_pct, 2),
            "results": results,
        }


def load_paper_account(runtime: Path) -> dict[str, Any]:
    path = Path(runtime) / "paper-account.local.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and "cash" in data:
            return data
    except (OSError, ValueError):
        pass
    return {"initial_cash": 1_000_000.0, "cash": 1_000_000.0, "positions": {}, "trades": []}


def save_paper_account(runtime: Path, data: dict[str, Any]) -> None:
    runtime = Path(runtime)
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "paper-account.local.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
