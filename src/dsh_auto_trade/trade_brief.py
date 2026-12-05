"""盯盘简报 —— 把行情/技术/宽度/公告接进决策，输出一屏可执行的判断。

四条闸与动量评分（v2 高风险重仓右侧进攻版，均基于可检验数据）：
  G1 市场宽度  >=0.60 满仓进攻(FULL_ATTACK)；0.35~0.60 精选前2强(SELECTIVE_ATTACK)；<0.35 冰点停新开(DEFENSIVE_BLOCK)
  G2 板块强度  精扫看涨停行业前 8；快扫看 15 只行业/宽基 ETF 实时涨跌
  G3 公告      近 3 日有公告 → 标「有事」，需先看公告再决定（精扫默认只查排名前 5 候选提速）
  G4 位置/弹性 主板/ETF 追高线 +7.5%，20cm(30/688) 追高线 +12%；距MA5>18%且RSI>82判末端过热拦截
  SCORE        0~100 动量综合分，按可执行性与得分倒序排名并给出重仓参考档位（15%~30%）

用法：
  python trade_brief.py --universe --fast        # 盘中快扫（直连腾讯/新浪，5~15秒出排名）
  python trade_brief.py --universe               # 精扫（含宽度、涨停行业、前5名公告与新闻）
  python trade_brief.py --codes 588000,002583 --fast --json
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import runtime_dir

DSA_CACHE = Path(os.environ.get("DSA_CACHE") or (runtime_dir() / ".cache" / "dsa"))
POLICY = runtime_dir() / "research-policy.local.json"

_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_UA = {"User-Agent": "Mozilla/5.0"}

SECTOR_PROXIES = (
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


def _px_digits(code: str) -> int:
    return 3 if str(code).startswith(("5", "15", "16")) else 2


def _sym(code: str) -> str:
    c = str(code).strip().lower()
    if c.startswith(("sh", "sz")):
        return c
    c = c[-6:]
    return ("sh" if c[:1] in ("6", "5") else "sz") + c


def _direct_get(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(url, headers=_UA)
    with _DIRECT_OPENER.open(req, timeout=timeout) as resp:
        return resp.read()


def dsa(what: str, **kw):
    """调内置 DSA 数据层，返回 data 段；失败返回 None 并把原因带出来。"""
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "dsh_auto_trade.dsa_data", "--what", what]
    for k, v in kw.items():
        cmd += [f"--{k}", str(v)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        lines = (p.stdout or "").strip().splitlines()
        if not lines:
            return None, "no_stdout"
        j = json.loads(lines[-1])
        if not j.get("ok"):
            return None, str(j.get("error"))
        return j.get("data"), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}"


def tencent_quotes(codes):
    """腾讯实时/收盘快照（直连不走代理），返回 {6位代码: {name, price, prev, pct, high, low, vr}}。"""
    if not codes:
        return {}
    syms = [_sym(c) for c in codes]
    url = "http://qt.gtimg.cn/q=" + ",".join(syms)
    try:
        req = urllib.request.Request(url, headers=_UA)
        with _DIRECT_OPENER.open(req, timeout=15) as resp:
            raw = resp.read().decode("gbk", "ignore")
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for seg in raw.split(";"):
        if '="' not in seg:
            continue
        f = seg.split('"')[1].split("~")
        if len(f) < 40:
            continue
        try:
            out[f[2]] = {
                "name": f[1], "price": float(f[3]), "prev": float(f[4]),
                "pct": float(f[32]), "high": float(f[33]), "low": float(f[34]),
                "vr": float(f[49]) if len(f) > 49 and f[49] else None,
            }
        except (ValueError, IndexError):
            continue
    return out


def _ema(values, n):
    k = 2.0 / (n + 1)
    e = values[0]
    out = [e]
    for v in values[1:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def _rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
    if al == 0:
        return 100.0
    return round(100 - 100 / (1 + ag / al), 2)


def _macd(closes, fast=12, slow=26, sig=9):
    if len(closes) < slow + sig:
        return None
    ef, es = _ema(closes, fast), _ema(closes, slow)
    dif = [a - b for a, b in zip(ef, es)]
    dea = _ema(dif, sig)
    hist = [(a - b) * 2 for a, b in zip(dif, dea)]
    return {
        "dif": round(dif[-1], 3), "dea": round(dea[-1], 3),
        "hist": round(hist[-1], 3),
        "cross": "golden" if dif[-1] > dea[-1] else "dead",
    }


def _fast_tech_one(code: str):
    """直连腾讯前复权日线 + 新浪 5 分钟线（单票 ~0.3 秒，无东财限流休眠）。"""
    sym = _sym(code)
    digits = _px_digits(code)
    daily_item = {}
    intra_item = {}
    try:
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,80,qfq"
        payload = json.loads(_direct_get(url, timeout=10).decode("utf-8", "replace"))["data"][sym]
        rows = payload.get("qfqday") or payload.get("day") or []
        if len(rows) >= 20:
            closes = [float(r[2]) for r in rows]
            highs = [float(r[3]) for r in rows]
            lows = [float(r[4]) for r in rows]
            ma = {f"ma{n}": round(sum(closes[-n:]) / n, digits)
                  for n in (5, 10, 20, 60) if len(closes) >= n}
            daily_item = {
                "status": "ok",
                "last_bar": str(rows[-1][0]),
                "close": closes[-1],
                "ma": ma,
                "rsi14": _rsi(closes),
                "macd": _macd(closes),
                "hi20": round(max(highs[-20:]), digits),
                "lo20": round(min(lows[-20:]), digits),
            }
    except Exception:  # noqa: BLE001
        daily_item = {}

    try:
        url5 = (
            "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
            f"?symbol={sym}&scale=5&ma=no&datalen=24"
        )
        rows5 = json.loads(_direct_get(url5, timeout=10).decode("utf-8", "replace"))
        if isinstance(rows5, list) and len(rows5) >= 2:
            tail = rows5[-12:]
            closes5 = [float(r["close"]) for r in tail]
            up = sum(1 for i in range(1, len(closes5)) if closes5[i] >= closes5[i - 1])
            intra_item = {
                "status": "ok",
                "last_bar": str(tail[-1]["day"]),
                "last_12_up_bars": up,
                "last_12_bars": len(tail) - 1,
            }
    except Exception:  # noqa: BLE001
        intra_item = {}

    return code, daily_item, intra_item


def fast_technical(codes):
    daily, intra = {}, {}
    if not codes:
        return {"daily": daily, "intraday_5min": intra}
    with ThreadPoolExecutor(max_workers=min(6, len(codes))) as pool:
        for code, d_item, i_item in pool.map(_fast_tech_one, codes):
            if d_item:
                daily[code] = d_item
            if i_item:
                intra[code] = i_item
    return {"daily": daily, "intraday_5min": intra}


def _cached_breadth(max_age: int = 1800):
    day = datetime.now().strftime("%Y%m%d")
    f = DSA_CACHE / "breadth" / f"{day}.json"
    try:
        if f.is_file() and (time.time() - f.stat().st_mtime) < max_age:
            j = json.loads(f.read_text(encoding="utf-8"))
            if j.get("ok") and isinstance(j.get("data"), dict):
                return j["data"]
    except Exception:  # noqa: BLE001
        return None
    return None


def fast_sector_proxy():
    """用 15 只行业/宽基 ETF 实时涨跌做快扫宽度与主线代理（1 次批量请求）。"""
    q = tencent_quotes([sym for _, sym in SECTOR_PROXIES])
    rows = []
    for name, sym in SECTOR_PROXIES:
        hit = q.get(sym[-6:])
        if hit and isinstance(hit.get("pct"), (int, float)):
            rows.append({"name": name, "code": sym[-6:], "pct": hit["pct"]})
    rows.sort(key=lambda x: x["pct"], reverse=True)
    up = sum(1 for x in rows if x["pct"] > 0)
    down = sum(1 for x in rows if x["pct"] < 0)
    return rows, up, down


def universe_codes():
    try:
        value = json.loads(POLICY.read_text(encoding="utf-8-sig"))
        return [c[-6:] for c in (value.get("universe") or []) if isinstance(c, str)]
    except Exception:  # noqa: BLE001
        return []


def _g1_verdict(breadth, proxy_up=None, proxy_down=None):
    up = (breadth or {}).get("up")
    down = (breadth or {}).get("down")
    source = "full_market"
    if up is None or not down:
        if proxy_up is not None and proxy_down is not None and (proxy_up + proxy_down) > 0:
            up, down = proxy_up, max(proxy_down, 1)
            ratio = proxy_up / proxy_down if proxy_down > 0 else 9.99
            source = "fast_sector_proxy"
        else:
            ratio = None
    else:
        ratio = up / down

    if ratio is None:
        g1_mode, g1_ok = "UNKNOWN", False
    elif ratio >= 0.60:
        g1_mode, g1_ok = "FULL_ATTACK", True
    elif ratio >= 0.35:
        g1_mode, g1_ok = "SELECTIVE_ATTACK", True
    else:
        g1_mode, g1_ok = "DEFENSIVE_BLOCK", False

    if source == "full_market" and breadth:
        reading = f"全市场 {breadth.get('total')} 只，涨 {up} 跌 {down}，中位 {breadth.get('median_pct')}%"
    elif source == "fast_sector_proxy":
        reading = f"快扫行业ETF代理（15只）：涨 {proxy_up} 跌 {proxy_down}"
    else:
        reading = "无宽度数据"

    return {
        "ratio": round(ratio, 2) if ratio is not None else None,
        "mode": g1_mode,
        "pass": g1_ok,
        "source": source,
        "rule": ">=0.60 满仓进攻(85-95%)；0.35~0.60 精选前2强(65-80%)；<0.35 冰点停新开",
        "reading": reading,
    }


def build(codes, want_news=True, *, fast=False, top_detail=5):
    report = {
        "as_of": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": "fast" if fast else "full",
        "codes": codes, "gates": {}, "candidates": [], "errors": {},
    }

    breadth, industry = None, None
    proxy_rows, proxy_up, proxy_down = [], None, None

    if fast:
        breadth = _cached_breadth()
        proxy_rows, proxy_up, proxy_down = fast_sector_proxy()
        report["gates"]["G1_breadth"] = breadth or {"source": "fast_sector_proxy", "up": proxy_up, "down": proxy_down}
        report["gates"]["G2_industry"] = {"source": "fast_sector_proxy", "sector_etfs": proxy_rows}
        tech = fast_technical(codes)
        daily = tech.get("daily") or {}
        intra = tech.get("intraday_5min") or {}
    else:
        breadth, err = dsa("breadth")
        report["gates"]["G1_breadth"] = breadth or {"error": err}
        if err:
            report["errors"]["breadth"] = err

        industry, err = dsa("industry")
        report["gates"]["G2_industry"] = industry or {"error": err}
        if err:
            report["errors"]["industry"] = err

        tech, err = dsa("technical", codes=",".join(codes)) if codes else (None, "no_codes")
        if err:
            report["errors"]["technical"] = err
        daily = (tech or {}).get("daily") or {}
        intra = (tech or {}).get("intraday_5min") or {}

    quotes = tencent_quotes(codes)
    g1 = _g1_verdict(breadth, proxy_up=proxy_up, proxy_down=proxy_down)
    g1_mode = g1["mode"]
    report["gates"]["G1_verdict"] = g1

    for code in codes:
        q = quotes.get(code) or {}
        bar = daily.get(code) or {}
        iv = intra.get(code) or {}
        ma = bar.get("ma") or {}
        ma5 = ma.get("ma5")
        ma20 = ma.get("ma20")
        hi20 = bar.get("hi20")
        rsi14 = bar.get("rsi14")
        macd = bar.get("macd") or {}
        price = q.get("price")
        pct = q.get("pct")
        vr = q.get("vr")
        digits = _px_digits(code)
        is_20cm = code.startswith(("30", "688"))
        chase_cap = 12.0 if is_20cm else 7.5

        flags = []
        if g1_mode == "DEFENSIVE_BLOCK":
            flags.append("G1_BLOCK_冰点普跌")
        elif g1_mode == "SELECTIVE_ATTACK":
            flags.append("G1_精选模式_仅前2强")
        elif g1_mode == "UNKNOWN":
            flags.append("G1_无宽度数据")
        if pct is not None and pct >= chase_cap:
            flags.append(f"追高_涨超{chase_cap:g}%")
        if ma5 and price and price > ma5 * 1.18 and (rsi14 is None or rsi14 > 82):
            flags.append("过热_距MA5超18%且RSI高")

        # 动量综合打分 (0..100)：趋势 + 突破接近度 + 量比 + RSI甜区 + MACD + 5分钟强弱
        score = 0
        if price and ma20 and price >= ma20:
            score += 20
        if price and ma5 and price >= ma5:
            score += 15
        if price and hi20 and hi20 > 0:
            dist = (price / hi20 - 1) * 100
            if dist >= -3.0:
                score += 20
            elif dist >= -7.0:
                score += 12
            elif dist >= -12.0:
                score += 5
        if vr is not None:
            if vr >= 1.8:
                score += 15
            elif vr >= 1.2:
                score += 10
            elif vr >= 0.8:
                score += 5
        if rsi14 is not None:
            if 52 <= rsi14 <= 76:
                score += 12
            elif 42 <= rsi14 < 52:
                score += 6
            elif rsi14 > 82:
                score -= 10
        if macd.get("cross") == "golden" or (isinstance(macd.get("hist"), (int, float)) and macd["hist"] > 0):
            score += 10
        up5, tot5 = iv.get("last_12_up_bars"), iv.get("last_12_bars")
        if isinstance(up5, int) and isinstance(tot5, int) and tot5 > 0:
            if up5 / tot5 >= 0.55:
                score += 8
            elif up5 / tot5 >= 0.45:
                score += 4
        if pct is not None and 0.5 <= pct < chase_cap:
            score += 5
        score = max(0, min(100, score))

        blocked = any(f.startswith(("G1_BLOCK", "追高", "过热")) for f in flags)
        if blocked:
            verdict, target_weight = "BLOCK", "0%"
        elif score >= 75:
            verdict, target_weight = "STRONG_BUY", "25%-30%"
        elif score >= 60:
            verdict, target_weight = "ALLOW", "15%-20%"
        else:
            verdict, target_weight = "WATCH", "0%-10%"

        report["candidates"].append({
            "code": code,
            "name": q.get("name") or bar.get("name"),
            "price": price,
            "pct": pct,
            "vr": vr,
            "high": q.get("high"),
            "low": q.get("low"),
            "ma5": round(ma5, digits) if ma5 else None,
            "ma20": round(ma20, digits) if ma20 else None,
            "hi20": round(hi20, digits) if hi20 else None,
            "dist_hi20_pct": round((price / hi20 - 1) * 100, 1) if (price and hi20) else None,
            "rsi14": rsi14,
            "macd": bar.get("macd"),
            "bar_date": bar.get("last_bar"),
            "five_min_last": iv.get("last_bar"),
            "five_min_up": up5,
            "five_min_scope": tot5,
            "latest_disclosure": None,
            "latest_news": None,
            "score": score,
            "target_weight": target_weight,
            "flags": flags,
            "verdict": verdict,
        })

    # 按可执行性与动量得分倒序排列（重仓进攻直接看前排）
    report["candidates"].sort(
        key=lambda c: (0 if c["verdict"] != "BLOCK" else 1, -(c.get("score") or 0), c["code"])
    )

    # 精扫模式只对前 top_detail 名拉公告与新闻（top_detail<=0 表示全量），大幅压缩等待时间
    if not fast and report["candidates"]:
        if top_detail and top_detail > 0:
            detail_codes = [c["code"] for c in report["candidates"][:top_detail]]
        else:
            detail_codes = [c["code"] for c in report["candidates"]]
        disc, err = dsa("disclosures", codes=",".join(detail_codes), limit=5)
        if err:
            report["errors"]["disclosures"] = err
        news = None
        if want_news:
            news, err = dsa("news", codes=",".join(detail_codes), limit=4)
            if err:
                report["errors"]["news"] = err
        by_code = {c["code"]: c for c in report["candidates"]}
        for code in detail_codes:
            c = by_code[code]
            d_items = ((disc or {}).get(code) or {}).get("items") or []
            n_items = ((news or {}).get(code) or {}).get("items") or []
            if d_items:
                c["latest_disclosure"] = d_items[0]
                c["flags"].append(f"G3_有事_{len(d_items)}条公告")
            if n_items:
                c["latest_news"] = n_items[0]

    return report


def render(rep):
    L = []
    g1 = rep["gates"]["G1_verdict"]
    tag = "FAST 快扫" if rep.get("mode") == "fast" else "FULL 精扫"
    L.append(f"盯盘简报（v2 高风险重仓进攻版 · {tag}） {rep['as_of']}")
    L.append("")
    L.append("【市场宽度】" + g1["reading"])
    L.append(f"  涨/跌 = {g1['ratio']}  模式 {g1.get('mode')}（{g1['rule']}）")
    ind = rep["gates"].get("G2_industry") or {}
    ups = ind.get("up_industries") or []
    etfs = ind.get("sector_etfs") or []
    if ups:
        top = "、".join(f"{x['name']}{x['count']}" for x in ups[:5])
        L.append(f"  涨停行业前五：{top}")
    elif etfs:
        top = "、".join(f"{x['name']}{x['pct']:+.2f}%" for x in etfs[:5])
        bot = "、".join(f"{x['name']}{x['pct']:+.2f}%" for x in etfs[-3:])
        L.append(f"  行业ETF领涨：{top} | 领跌：{bot}")
    L.append("")
    L.append("【候选（按动量得分倒序）】")
    for c in rep["candidates"]:
        pct = f"{c['pct']:+.2f}%" if isinstance(c["pct"], (int, float)) else "涨跌未知"
        head = (
            f"  [{c.get('score', 0):3d}分 | {c['verdict']} | 建议仓位 {c.get('target_weight', '-')}] "
            f"{c['code']} {c['name'] or '?'}  {c['price'] or '—'}  {pct}  量比{c['vr'] or '—'}"
        )
        L.append(head)
        bits = []
        if c["ma5"]:
            bits.append(f"MA5 {c['ma5']}")
        if c["ma20"]:
            bits.append(f"MA20 {c['ma20']}")
        if c["dist_hi20_pct"] is not None:
            bits.append(f"距20日高 {c['dist_hi20_pct']:+.1f}%")
        if bits:
            L.append("    " + " | ".join(bits))
        extra = []
        if c.get("rsi14") is not None:
            extra.append(f"RSI14 {c['rsi14']}")
        if c.get("macd"):
            extra.append(f"MACD {c['macd'].get('cross')} hist {c['macd'].get('hist')}")
        if c.get("five_min_scope"):
            extra.append(f"5分钟近{c['five_min_scope']}根涨{c['five_min_up']}")
        if extra:
            L.append("    " + " | ".join(extra))
        if c["latest_disclosure"]:
            L.append(f"    公告 {c['latest_disclosure'].get('date')} {str(c['latest_disclosure'].get('title'))[:40]}")
        if c["latest_news"]:
            L.append(f"    新闻 {c['latest_news'].get('date')} {str(c['latest_news'].get('title'))[:40]}")
        if c["flags"]:
            L.append("    标记：" + "、".join(c["flags"]))
    if rep["errors"]:
        L.append("")
        L.append("【取数失败】" + json.dumps(rep["errors"], ensure_ascii=False))
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default="")
    ap.add_argument("--universe", action="store_true")
    ap.add_argument("--fast", action="store_true", help="盘中快扫：直连腾讯/新浪，5~15秒出排名")
    ap.add_argument("--top-detail", type=int, default=5, help="精扫只查前N名公告与新闻（0=全量）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-news", action="store_true")
    args = ap.parse_args()

    codes = [c.strip()[-6:] for c in args.codes.replace("；", ",").split(",") if c.strip()]
    if args.universe or not codes:
        codes = universe_codes()
    if not codes:
        print("没有候选代码：给 --codes 或用 --universe", file=sys.stderr)
        return 2

    rep = build(codes, want_news=not args.no_news, fast=args.fast, top_detail=args.top_detail)
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
