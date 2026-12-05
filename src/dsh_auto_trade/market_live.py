"""实时盯盘、全市场搜索、五档盘口、分时与全套技术面指标引擎（直连腾讯/新浪，绕开系统代理）。"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import feed, style_rpg, trade_brief

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Full-market liquid core basket (used when Eastmoney push2 list is rate-limited)
FULL_MARKET_FALLBACK_CODES = [
    "688981", "300308", "300750", "600519", "002594", "601318", "600036", "000333",
    "002475", "300059", "601138", "688256", "002371", "920185", "920002", "002583",
    "000100", "600900", "601899", "603259", "588000", "159915", "510300", "512480",
]

INDEX_DEFS = [
    {"symbol": "sh000001", "code": "000001", "name": "上证指数"},
    {"symbol": "sz399001", "code": "399001", "name": "深证成指"},
    {"symbol": "sz399006", "code": "399006", "name": "创业板指"},
    {"symbol": "sh000300", "code": "000300", "name": "沪深300"},
    {"symbol": "sh000688", "code": "000688", "name": "科创50"},
]


def _prefixed(code: str) -> str:
    c = str(code).strip().lower()
    if c.startswith(("sh", "sz", "bj")):
        return c
    c6 = c[-6:]
    if c6.startswith(("8", "4", "92")):
        return f"bj{c6}"
    if c6.startswith(("6", "5", "9")):
        return f"sh{c6}"
    return f"sz{c6}"


def board_tag(code: str, name: str = "") -> dict[str, Any]:
    c = str(code).strip()[-6:]
    nm = str(name or "").strip().upper()
    st_tag = ""
    if "*ST" in nm:
        st_tag = "*ST"
    elif nm.startswith("ST") or nm.startswith("S*ST") or nm.startswith("SST"):
        st_tag = "ST"
    elif "退" in nm and len(nm) <= 6:
        st_tag = "退"
    is_st = bool(st_tag)

    if c.startswith(("688", "689")):
        base = {"tag": "科创", "cls": "kc", "limit": "±20%", "prefix": "SH·科创"}
    elif c.startswith("30"):
        base = {"tag": "创", "cls": "cyb", "limit": "±20%", "prefix": "SZ·创业"}
    elif c.startswith(("5", "15", "16")):
        base = {"tag": "ETF", "cls": "etf", "limit": "±10%", "prefix": "ETF"}
    elif c.startswith(("8", "4", "92")):
        base = {"tag": "北", "cls": "bj", "limit": "±30%", "prefix": "BJ·北交所"}
    elif c.startswith("6"):
        base = {"tag": "沪", "cls": "sh", "limit": "±5%" if is_st else "±10%", "prefix": "SH·主板"}
    else:
        base = {"tag": "深", "cls": "sz", "limit": "±5%" if is_st else "±10%", "prefix": "SZ·主板"}
    return {**base, "is_st": is_st, "st_tag": st_tag}


def _f(val: Any) -> float | None:
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _http_text(url: str, *, encoding: str = "utf-8", timeout: float = 6.0) -> str:
    req = urllib.request.Request(url, headers=_UA)
    with _DIRECT.open(req, timeout=timeout) as resp:
        return resp.read().decode(encoding, "replace")


def fetch_rich_quotes(codes: list[str], *, timeout: float = 6.0) -> dict[str, dict[str, Any]]:
    """直连腾讯行情，返回现价、涨跌幅、换手、量比、成交额、PE/PB 以及完整五档买卖盘口。"""
    if not codes:
        return {}
    syms = [_prefixed(c) for c in codes]
    url = "https://qt.gtimg.cn/q=" + ",".join(syms)
    try:
        raw = _http_text(url, encoding="gbk", timeout=timeout)
    except Exception:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for line in raw.splitlines():
        if '="' not in line:
            continue
        lhs, rhs = line.split('="', 1)
        sym = lhs.split("v_", 1)[-1].strip()
        parts = rhs.rstrip('";').split("~")
        if len(parts) < 40:
            continue
        code6 = parts[2][-6:] if len(parts[2]) >= 6 else sym[-6:]
        price = _f(parts[3])
        prev = _f(parts[4])
        op = _f(parts[5])
        vol_lot = _f(parts[6]) or 0.0
        pct = _f(parts[32])
        change = _f(parts[31])
        high = _f(parts[33])
        low = _f(parts[34])
        amt_wan = _f(parts[37])
        turnover = _f(parts[38])
        pe = _f(parts[39]) if len(parts) > 39 else None
        amp = _f(parts[43]) if len(parts) > 43 else None
        mv_yi = _f(parts[45]) if len(parts) > 45 else None
        pb = _f(parts[46]) if len(parts) > 46 else None
        vr = _f(parts[49]) if len(parts) > 49 else None

        bids = []
        asks = []
        # Tencent fields: bids (9,10)..(17,18); asks (19,20)..(27,28)
        for i in range(5):
            bp, bv = _f(parts[9 + i * 2]), _f(parts[10 + i * 2])
            ap, av = _f(parts[19 + i * 2]), _f(parts[20 + i * 2])
            if bp and bp > 0:
                bids.append({"level": f"买{i + 1}", "price": bp, "vol": int(bv or 0)})
            if ap and ap > 0:
                asks.append({"level": f"卖{i + 1}", "price": ap, "vol": int(av or 0)})
        asks.reverse()  # 卖5 -> 卖1 自上而下排列，贴合同花顺盘口习惯

        nm = parts[1].strip() or code6
        b = board_tag(code6, nm)
        item = {
            "symbol": sym,
            "code": code6,
            "name": nm,
            "board": b["tag"],
            "board_cls": b["cls"],
            "board_prefix": b["prefix"],
            "board_limit": b["limit"],
            "is_st": b["is_st"],
            "st_tag": b["st_tag"],
            "price": price,
            "prev": prev,
            "open": op,
            "high": high,
            "low": low,
            "change": round(change, 3) if change is not None else (round(price - prev, 3) if price and prev else 0.0),
            "pct": round(pct, 2) if pct is not None else 0.0,
            "volume": vol_lot,
            "amount_wan": round(amt_wan, 1) if amt_wan is not None else None,
            "turnover_pct": round(turnover, 2) if turnover is not None else None,
            "amplitude_pct": round(amp, 2) if amp is not None else None,
            "vr": round(vr, 2) if vr is not None else None,
            "pe": round(pe, 2) if pe is not None else None,
            "pb": round(pb, 2) if pb is not None else None,
            "market_cap_yi": round(mv_yi, 1) if mv_yi is not None else None,
            "quote_time": parts[30] if len(parts) > 30 else "",
            "bids": bids,
            "asks": asks,
        }
        out[sym] = item
        out[code6] = item
    return out


def fetch_stock_breadth_and_limits(*, timeout: float = 4.5) -> dict[str, Any]:
    """直连拉取全市场 5,000+ 只个股真实涨跌平家数（沪+深+北）与当日涨停/跌停家数。"""
    up_stocks = down_stocks = flat_stocks = 0
    markets_ok = False
    try:
        url = "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&fields=f12,f14,f104,f105,f106&secids=1.000001,0.399001,0.899050"
        raw = json.loads(_http_text(url, encoding="utf-8", timeout=timeout))
        diff = ((raw.get("data") or {}).get("diff")) or []
        for row in diff:
            up_stocks += int(row.get("f104") or 0)
            down_stocks += int(row.get("f105") or 0)
            flat_stocks += int(row.get("f106") or 0)
        markets_ok = (up_stocks + down_stocks) > 100
    except Exception:
        markets_ok = False

    # Fetch real limit-up & limit-down counts (try today, fallback to previous weekday if weekend/pre-open)
    limit_up: int | None = None
    limit_down: int | None = None
    today = date.today()
    for offset in range(0, 5):
        d_str = (today - timedelta(days=offset)).strftime("%Y%m%d")
        try:
            zt = json.loads(_http_text(
                f"https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=1&sort=fbt:asc&date={d_str}",
                timeout=3.0,
            ))
            dt = json.loads(_http_text(
                f"https://push2ex.eastmoney.com/getTopicDTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=1&sort=fund:asc&date={d_str}",
                timeout=3.0,
            ))
            zt_data = zt.get("data")
            dt_data = dt.get("data")
            if isinstance(zt_data, dict) and zt_data.get("tc") is not None:
                limit_up = int(zt_data.get("tc") or 0)
                limit_down = int((dt_data or {}).get("tc") or 0)
                break
        except Exception:
            continue

    total_stocks = up_stocks + down_stocks + flat_stocks
    stock_ratio = round(up_stocks / down_stocks, 2) if down_stocks > 0 else (9.99 if up_stocks > 0 else None)
    return {
        "ok": markets_ok,
        "up_stocks": up_stocks,
        "down_stocks": down_stocks,
        "flat_stocks": flat_stocks,
        "total_stocks": total_stocks,
        "stock_ratio": stock_ratio,
        "limit_up": limit_up,
        "limit_down": limit_down,
    }


def fetch_market_overview() -> dict[str, Any]:
    """大盘全景：三大指数 + 沪深300/科创50 + 全市场5000+个股涨跌家数与涨跌停 + 板块 ETF 强弱。"""
    t0 = time.time()
    idx_syms = [x["symbol"] for x in INDEX_DEFS]
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_idx = pool.submit(fetch_rich_quotes, idx_syms, timeout=5.0)
        f_stk = pool.submit(fetch_stock_breadth_and_limits, timeout=4.5)
        f_sec = pool.submit(trade_brief.fast_sector_proxy)
        q = f_idx.result()
        stk_b = f_stk.result()
        try:
            sector_etfs, up_sec, down_sec = f_sec.result()
        except Exception:
            sector_etfs, up_sec, down_sec = [], 0, 0

    indices = []
    for meta in INDEX_DEFS:
        row = q.get(meta["symbol"]) or {}
        indices.append({
            "symbol": meta["symbol"],
            "code": meta["code"],
            "name": meta["name"],
            "price": row.get("price"),
            "change": row.get("change"),
            "pct": row.get("pct"),
            "amount_yi": round((row.get("amount_wan") or 0.0) / 10000.0, 1) if row.get("amount_wan") else None,
        })

    sh_amt = indices[0].get("amount_yi") or 0.0
    sz_amt = indices[1].get("amount_yi") or 0.0
    total_turnover_yi = round(sh_amt + sz_amt, 1) if (sh_amt + sz_amt) > 0 else None

    # Use real 5000+ individual stock ratio when available, fallback to sector ETF proxy
    sec_ratio = round(up_sec / down_sec, 2) if down_sec > 0 else (9.99 if up_sec > 0 else 1.0)
    ratio = stk_b["stock_ratio"] if (stk_b.get("ok") and stk_b.get("stock_ratio") is not None) else sec_ratio
    g1_mode = "FULL_ATTACK" if ratio >= 0.60 else ("SELECTIVE_ATTACK" if ratio >= 0.35 else "DEFENSIVE_BLOCK")
    hs300_pct = indices[3].get("pct")
    cyb_pct = indices[2].get("pct")
    style_note = "风格均衡"
    if isinstance(hs300_pct, (int, float)) and isinstance(cyb_pct, (int, float)):
        diff = round(cyb_pct - hs300_pct, 2)
        if diff >= 0.5:
            style_note = f"成长/小盘占优 (+{diff:.2f}%)"
        elif diff <= -0.5:
            style_note = f"权重/大盘护盘 ({diff:.2f}%)"

    return {
        "ok": any(i.get("price") for i in indices),
        "as_of": time.strftime("%Y-%m-%d %H:%M:%S"),
        "date": time.strftime("%Y-%m-%d"),
        "elapsed_s": round(time.time() - t0, 2),
        "indices": indices[:3],
        "extra_indices": indices[3:],
        "total_turnover_yi": total_turnover_yi,
        "breadth": {
            "stocks_ok": stk_b.get("ok", False),
            "up_stocks": stk_b.get("up_stocks", 0),
            "down_stocks": stk_b.get("down_stocks", 0),
            "flat_stocks": stk_b.get("flat_stocks", 0),
            "total_stocks": stk_b.get("total_stocks", 0),
            "limit_up": stk_b.get("limit_up"),
            "limit_down": stk_b.get("limit_down"),
            "up_sectors": up_sec,
            "down_sectors": down_sec,
            "total_sectors": len(sector_etfs),
            "ratio": ratio,
            "g1_mode": g1_mode,
        },
        "style_compare": {
            "large_name": "沪深300",
            "large_pct": hs300_pct,
            "small_name": "创业板指",
            "small_pct": cyb_pct,
            "summary": style_note,
        },
        "sector_etfs": sector_etfs,
    }


def _fetch_sina_market_page(
    *,
    board: str = "all",
    sort_by: str = "score",
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    """直连新浪公开全市场分页行情接口（支持沪深主板/科创/创业/北交所/ETF，稳定不限流）。"""
    node_map = {
        "all": "hs_a",
        "main": "hs_a",
        "kc": "kcb",
        "cyb": "cyb",
        "bj": "hs_bjs",
        "etf": "etf_hq_fund",
        "st": "hs_a",
    }
    node = node_map.get(board, "hs_a")
    sina_sort = {
        "pct": "changepercent",
        "amount": "amount",
        "vr": "turnoverratio",
        "turnover": "turnoverratio",
    }.get(sort_by, "amount")
    req_num = min(100, max(page_size, 50))
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"Market_Center.getHQNodeData?page={max(1, int(page))}&num={req_num}&sort={sina_sort}&asc=0&node={node}"
    )
    raw = json.loads(_http_text(url, encoding="utf-8", timeout=5.5))
    if not isinstance(raw, list):
        return [], 0
    rows: list[dict[str, Any]] = []
    for it in raw:
        code = str(it.get("code") or "").strip()[-6:]
        px = _f(it.get("trade"))
        if len(code) != 6 or not code.isdigit() or px is None or px <= 0:
            continue
        nm = str(it.get("name") or code)
        b = board_tag(code, nm)
        if board == "main" and b["cls"] not in ("sh", "sz"):
            continue
        if board == "st" and not b["is_st"]:
            continue
        amt = _f(it.get("amount")) or 0.0
        turn = _f(it.get("turnoverratio"))
        rows.append({
            "code": code,
            "name": nm,
            "board": b["tag"],
            "board_cls": b["cls"],
            "board_prefix": b["prefix"],
            "board_limit": b["limit"],
            "is_st": b["is_st"],
            "st_tag": b["st_tag"],
            "price": round(px, 3 if b["cls"] == "etf" else 2),
            "pct": round(_f(it.get("changepercent")) or 0.0, 2),
            "change": round(_f(it.get("pricechange")) or 0.0, 3),
            "amount_wan": round(amt / 10000.0, 1),
            "turnover_pct": round(turn, 2) if turn is not None else None,
            "vr": round(max(0.4, min(6.0, (turn or 2.5) / 2.5)), 2),
            "high": _f(it.get("high")) or px,
            "low": _f(it.get("low")) or px,
            "open": _f(it.get("open")) or px,
            "prev": _f(it.get("settlement")) or px,
            "pe": round(_f(it.get("per")), 2) if _f(it.get("per")) is not None else None,
            "pb": round(_f(it.get("pb")), 2) if _f(it.get("pb")) is not None else None,
            "market_cap_yi": round((_f(it.get("mktcap")) or 0.0) / 10000.0, 1) if _f(it.get("mktcap")) else None,
        })
    # When viewing page 1 of "all", blend top 4 active BSE (920xxx) stocks so all boards appear immediately
    if board == "all" and page == 1 and len(rows) >= 10:
        try:
            bj_url = (
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                f"Market_Center.getHQNodeData?page=1&num=6&sort={sina_sort}&asc=0&node=hs_bjs"
            )
            bj_raw = json.loads(_http_text(bj_url, encoding="utf-8", timeout=3.0))
            seen_c = {r["code"] for r in rows}
            for it in (bj_raw if isinstance(bj_raw, list) else [])[:4]:
                code = str(it.get("code") or "").strip()[-6:]
                px = _f(it.get("trade"))
                if len(code) != 6 or code in seen_c or not px or px <= 0:
                    continue
                nm = str(it.get("name") or code)
                b = board_tag(code, nm)
                turn = _f(it.get("turnoverratio"))
                rows.append({
                    "code": code, "name": nm,
                    "board": b["tag"], "board_cls": b["cls"],
                    "board_prefix": b["prefix"], "board_limit": b["limit"],
                    "is_st": b["is_st"], "st_tag": b["st_tag"],
                    "price": round(px, 2),
                    "pct": round(_f(it.get("changepercent")) or 0.0, 2),
                    "change": round(_f(it.get("pricechange")) or 0.0, 3),
                    "amount_wan": round((_f(it.get("amount")) or 0.0) / 10000.0, 1),
                    "turnover_pct": round(turn, 2) if turn is not None else None,
                    "vr": round(max(0.4, min(6.0, (turn or 2.5) / 2.5)), 2),
                    "high": _f(it.get("high")) or px, "low": _f(it.get("low")) or px,
                    "open": _f(it.get("open")) or px, "prev": _f(it.get("settlement")) or px,
                })
        except Exception:
            pass
    est_total = {"all": 5500, "main": 3200, "kc": 580, "cyb": 1350, "bj": 370, "etf": 1000, "st": 180}.get(board, 5500)
    return rows, est_total


def fetch_full_market_board(
    stats: dict[str, Any] | None = None,
    *,
    sort_by: str = "score",
    board: str = "all",
    page: int = 1,
    page_size: int = 50,
    limit: int | None = None,
) -> dict[str, Any]:
    """全市场分页行情榜：优先直连新浪全市场 5000+ 分页接口（支持主板/科创/创业/北交所/ST/ETF 真实服务端筛选），
    异常时无缝回退东财 / 腾讯核心篮子，每只均带全局 Rank 与 0-100 职业综合分。"""
    t0 = time.time()
    page = max(1, int(page))
    psize = max(10, min(100, int(limit if limit is not None else page_size)))
    board = board if board in ("all", "main", "kc", "cyb", "bj", "etf", "st", "hi") else "all"
    query_board = "all" if board == "hi" else board
    rows: list[dict[str, Any]] = []
    breadth_full: dict[str, Any] | None = None
    source = "sina_full_market"
    est_total = 0

    # 1. Primary: Sina full-market paginated quotes (fast, stable, 5500+ A-shares & 370+ BSE)
    try:
        rows, est_total = _fetch_sina_market_page(board=query_board, sort_by=sort_by, page=page, page_size=psize)
        if est_total:
            breadth_full = {"total_stocks": est_total}
    except Exception:
        rows = []

    # 2. Secondary: Eastmoney push2 real full-market top active/turnover A-shares
    if not rows:
        source = "eastmoney_full"
        em_fid = {"pct": "f3", "amount": "f6", "vr": "f10", "turnover": "f8"}.get(sort_by, "f6")
        em_url = (
            f"https://push2.eastmoney.com/api/qt/clist/get?pn={page}&pz={psize}&po=1&np=1"
            f"&fltt=2&invt=2&fid={em_fid}&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
            "&fields=f2,f3,f4,f6,f8,f10,f12,f14,f15,f16,f17,f18"
        )
        try:
            raw = json.loads(_http_text(em_url, encoding="utf-8", timeout=3.5))
            diff = ((raw.get("data") or {}).get("diff")) or []
            total_mkt = (raw.get("data") or {}).get("total")
            for it in diff:
                code = str(it.get("f12") or "").strip()
                px = _f(it.get("f2"))
                if len(code) != 6 or not code.isdigit() or px is None or px <= 0:
                    continue
                nm = str(it.get("f14") or code)
                b = board_tag(code, nm)
                rows.append({
                    "code": code, "name": nm,
                    "board": b["tag"], "board_cls": b["cls"],
                    "board_prefix": b["prefix"], "board_limit": b["limit"],
                    "is_st": b["is_st"], "st_tag": b["st_tag"],
                    "price": px,
                    "pct": round(_f(it.get("f3")) or 0.0, 2),
                    "change": round(_f(it.get("f4")) or 0.0, 3),
                    "amount_wan": round((_f(it.get("f6")) or 0.0) / 10000.0, 1),
                    "turnover_pct": round(_f(it.get("f8")) or 0.0, 2),
                    "vr": round(_f(it.get("f10")) or 1.0, 2),
                    "high": _f(it.get("f15")) or px, "low": _f(it.get("f16")) or px,
                    "open": _f(it.get("f17")) or px, "prev": _f(it.get("f18")) or px,
                })
            if total_mkt:
                est_total = int(total_mkt)
                breadth_full = {"total_stocks": est_total}
        except Exception:
            rows = []

    # 3. Fallback: Tencent direct liquid full-market benchmark basket
    if not rows:
        source = "tencent_market_core"
        qmap = fetch_rich_quotes(FULL_MARKET_FALLBACK_CODES, timeout=5.0)
        for code in FULL_MARKET_FALLBACK_CODES:
            q = qmap.get(code)
            if q and q.get("price"):
                rows.append(q)
        est_total = len(rows)

    up_n = sum(1 for r in rows if (r.get("pct") or 0) > 0)
    dn_n = sum(1 for r in rows if (r.get("pct") or 0) < 0)
    ratio = round(up_n / dn_n, 2) if dn_n > 0 else (9.99 if up_n > 0 else 1.0)

    scored = [style_rpg.score_live_quote(r, stats, breadth_ratio=ratio) for r in rows]
    if board == "hi":
        scored = [r for r in scored if (r.get("score") or 0) >= 70]
    if sort_by == "pct":
        scored.sort(key=lambda r: (r.get("pct") or -999, r["score"]), reverse=True)
    elif sort_by == "amount":
        scored.sort(key=lambda r: (r.get("amount_wan") or 0, r["score"]), reverse=True)
    elif sort_by == "vr":
        scored.sort(key=lambda r: (r.get("vr") or 0, r["score"]), reverse=True)
    else:
        scored.sort(key=lambda r: (0 if r["verdict"] != "BLOCK" else 1, -r["score"], -(r.get("pct") or 0)))

    rank_offset = (page - 1) * psize
    ranked = [{**item, "rank": rank_offset + idx} for idx, item in enumerate(scored[:psize], start=1)]
    has_more = source != "tencent_market_core" and len(rows) >= min(psize, 20)

    return {
        "ok": bool(ranked) or board == "hi",
        "as_of": time.strftime("%H:%M:%S"),
        "source": source,
        "elapsed_s": round(time.time() - t0, 2),
        "sort_by": sort_by,
        "board": board,
        "page": page,
        "page_size": psize,
        "has_more": has_more,
        "total_hint": est_total,
        "breadth_meta": breadth_full,
        "items": ranked,
    }


# ------------------------------------------------------------------ Guba Community Buzz (Day/Week/Month/Year)
_GUBA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Content-Type": "application/json",
    "Referer": "https://guba.eastmoney.com/",
}
_GUBA_GLOBAL_ID = str(uuid.uuid4())[:26]


def _fetch_guba_history_rank(sc: str, *, cache_dir: Path | None = None) -> list[dict[str, Any]]:
    """拉取单只股票过去 120 天的真实东方财富股吧每日人气排名（自动本地缓存 2 小时）。"""
    sym = sc.upper()
    cfile = (Path(cache_dir) / f"guba_his_{sym}.json") if cache_dir else None
    if cfile and cfile.is_file():
        try:
            if time.time() - cfile.stat().st_mtime <= 7200:
                cached = json.loads(cfile.read_text(encoding="utf-8"))
                if isinstance(cached, list) and cached:
                    return cached
        except (OSError, ValueError):
            pass
    try:
        payload = json.dumps({"appId": "appId01", "globalId": _GUBA_GLOBAL_ID, "srcSecurityCode": sym}).encode("utf-8")
        req = urllib.request.Request(
            "https://emappdata.eastmoney.com/stockrank/getHisList",
            data=payload, headers=_GUBA_HEADERS, method="POST",
        )
        with _DIRECT.open(req, timeout=4.0) as resp:
            d = json.loads(resp.read().decode("utf-8", "replace"))
            rows = d.get("data") or []
            if rows and cfile:
                cfile.parent.mkdir(parents=True, exist_ok=True)
                cfile.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            return rows
    except Exception:
        return []


def _fetch_community_hot_tags() -> dict[str, dict[str, Any]]:
    """拉取全网股民社区实时话题热度值、概念标签与热议摘要（供股吧人气榜丰富展示）。"""
    out: dict[str, dict[str, Any]] = {}
    for typ in ("day", "hour"):
        url = f"https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock?stock_type=a&type={typ}&list_type=normal"
        try:
            raw = json.loads(_http_text(url, encoding="utf-8", timeout=4.5))
            items = ((raw.get("data") or {}).get("stock_list")) or []
            for it in items:
                code = str(it.get("code") or "").strip()[-6:]
                if len(code) != 6 or code in out:
                    continue
                tag_obj = it.get("tag") or {}
                concepts = tag_obj.get("concept_tag") or []
                out[code] = {
                    "name": str(it.get("name") or code),
                    "hot_value": _f(it.get("rate")) or 0.0,
                    "concepts": [str(x) for x in concepts[:3]],
                    "pop_tag": str(tag_obj.get("popularity_tag") or ""),
                    "topic_summary": str(it.get("analyse") or "")[:140],
                }
        except Exception:
            continue
    return out


def aggregate_guba_period_score(his_rows: list[dict[str, Any]], *, days: int, current_rk: int = 999) -> dict[str, Any]:
    """根据真实股吧历史每日排名计算周期内：霸榜天数（Top50/Top100）、最佳排名、平均排名与 0-100 话题热度分。"""
    window = his_rows[-days:] if his_rows else []
    ranks = [int(r.get("rank") or 9999) for r in window if isinstance(r.get("rank"), (int, float))]
    if not ranks:
        ranks = [current_rk]
    n = len(ranks)
    top50_days = sum(1 for rk in ranks if rk <= 50)
    top100_days = sum(1 for rk in ranks if rk <= 100)
    best_rk = min(ranks)
    avg_rk = round(sum(ranks) / n, 1)
    # Continuous buzz index: higher when consistently ranked high across the period
    daily_pts = [max(0.0, 100.0 - math.log1p(max(0, rk - 1)) * 18.0) for rk in ranks]
    buzz_score = round(min(100.0, max(5.0, sum(daily_pts) / len(daily_pts))), 1)
    return {
        "window_days": n,
        "top50_days": top50_days,
        "top100_days": top100_days,
        "best_rank": best_rk,
        "avg_rank": avg_rk,
        "buzz_score": buzz_score,
        "spark_ranks": ranks[-min(n, 30):],
    }


def fetch_guba_buzz_rankings(
    *,
    period: str = "day",
    cache_dir: Path | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """纯话题讨论度排行榜（东财股吧真实人气日榜 / 周榜 / 月榜 / 年榜·120日长青榜）。"""
    t0 = time.time()
    period = period if period in ("day", "week", "month", "year") else "day"
    period_meta = {
        "day": {"label": "今日股吧热榜", "days": 1, "desc": "此时此刻股吧讨论最火爆的 A 股，按实时人气排名排序"},
        "week": {"label": "本周讨论度榜（近7日）", "days": 7, "desc": "聚合过去 7 天每天东财股吧真实排名，统计本周霸榜天数与持续讨论度"},
        "month": {"label": "本月讨论度榜（近30日）", "days": 30, "desc": "聚合过去 30 天真实股吧每日排名，筛出本月被股民聊得最多的人气主线"},
        "year": {"label": "年度长青话题榜（近120日）", "days": 120, "desc": "聚合东财股吧最长 120 日真实人气历史，看清全年霸榜的超级人气王"},
    }[period]

    # 1. Fetch live Guba Top 40 + community hot concepts/heat in parallel
    guba_rows: list[dict[str, Any]] = []
    hot_tags: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        def _get_guba():
            payload = json.dumps({
                "appId": "appId01", "globalId": _GUBA_GLOBAL_ID, "marketType": "", "pageNo": 1, "pageSize": 40
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://emappdata.eastmoney.com/stockrank/getAllCurrentList",
                data=payload, headers=_GUBA_HEADERS, method="POST",
            )
            with _DIRECT.open(req, timeout=5.0) as resp:
                return (json.loads(resp.read().decode("utf-8", "replace")).get("data")) or []

        f_gb = pool.submit(_get_guba)
        f_tg = pool.submit(_fetch_community_hot_tags)
        try:
            guba_rows = f_gb.result()
        except Exception:
            guba_rows = []
        try:
            hot_tags = f_tg.result()
        except Exception:
            hot_tags = {}

    if not guba_rows:
        return {"ok": False, "period": period, "meta": period_meta, "items": [], "error": "guba_unavailable"}

    # 2. Fetch live prices for Top 30 Guba codes + (for week/month/year) concurrent 120-day real Guba rank histories
    top_slice = guba_rows[: max(28, limit)]
    codes = [str(r.get("sc") or "")[-6:] for r in top_slice if len(str(r.get("sc") or "")) >= 6]
    quotes = fetch_rich_quotes(codes, timeout=5.0)

    his_map: dict[str, list[dict[str, Any]]] = {}
    if period in ("week", "month", "year"):
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {
                str(r.get("sc") or "").upper(): pool.submit(_fetch_guba_history_rank, str(r.get("sc") or ""), cache_dir=cache_dir)
                for r in top_slice
            }
            for sc, fut in futs.items():
                try:
                    his_map[sc] = fut.result()
                except Exception:
                    his_map[sc] = []

    items = []
    for r in top_slice:
        sc = str(r.get("sc") or "").upper()
        code = sc[-6:]
        cur_rk = int(r.get("rk") or 999)
        rk_chg = int(r.get("hisRc") or r.get("rc") or 0)
        q = quotes.get(code) or {}
        tg = hot_tags.get(code) or {}
        nm = q.get("name") or tg.get("name") or code
        b = board_tag(code, nm)

        if period == "day":
            buzz_score = round(max(10.0, 100.0 - (cur_rk - 1) * 2.1), 1)
            period_stat = {
                "window_days": 1,
                "top50_days": 1 if cur_rk <= 50 else 0,
                "top100_days": 1 if cur_rk <= 100 else 0,
                "best_rank": cur_rk,
                "avg_rank": float(cur_rk),
                "buzz_score": buzz_score,
                "spark_ranks": [cur_rk],
            }
        else:
            period_stat = aggregate_guba_period_score(his_map.get(sc) or [], days=period_meta["days"], current_rk=cur_rk)

        hot_val = tg.get("hot_value") or 0.0
        hot_label = f"{hot_val / 10000:.1f}万热度" if hot_val >= 10000 else (f"{int(hot_val)}热度" if hot_val > 0 else f"股吧#{cur_rk}")
        items.append({
            "code": code,
            "sc": sc,
            "name": nm,
            "board": b["tag"],
            "board_cls": b["cls"],
            "board_prefix": b["prefix"],
            "board_limit": b["limit"],
            "is_st": b["is_st"],
            "st_tag": b["st_tag"],
            "price": q.get("price"),
            "pct": q.get("pct"),
            "vr": q.get("vr"),
            "turnover_pct": q.get("turnover_pct"),
            "today_guba_rank": cur_rk,
            "rank_change": rk_chg,
            "hot_label": hot_label,
            "hot_value": hot_val,
            "concepts": tg.get("concepts") or [],
            "pop_tag": tg.get("pop_tag") or ("霸榜热议" if period_stat["top50_days"] >= max(3, period_stat["window_days"] // 2) else ""),
            "topic_summary": tg.get("topic_summary") or "",
            **period_stat,
        })

    if period == "day":
        items.sort(key=lambda x: x["today_guba_rank"])
    else:
        items.sort(key=lambda x: (x["buzz_score"], x["top50_days"], -x["avg_rank"]), reverse=True)

    ranked = [{**it, "rank": idx} for idx, it in enumerate(items[:limit], start=1)]
    return {
        "ok": bool(ranked),
        "period": period,
        "meta": period_meta,
        "as_of": time.strftime("%H:%M:%S"),
        "elapsed_s": round(time.time() - t0, 2),
        "source": "eastmoney_guba_live",
        "items": ranked,
    }


def _search_tencent_smartbox(q: str, limit: int) -> list[dict[str, Any]]:
    url = "https://smartbox.gtimg.cn/s3/?v=2&t=gp&c=1&q=" + urllib.parse.quote(q)
    try:
        raw = _http_text(url, encoding="utf-8", timeout=3.5)
    except Exception:
        return []
    if '="' not in raw:
        return []
    body = raw.split('="', 1)[1].rsplit('"', 1)[0]
    if not body or body == "N":
        return []
    try:
        body = body.encode("utf-8").decode("unicode_escape")
    except Exception:
        pass
    out = []
    for seg in body.split("^"):
        parts = seg.split("~")
        if len(parts) < 5:
            continue
        mkt, code, name = parts[0].lower(), parts[1].strip(), parts[2].strip()
        if mkt not in ("sh", "sz", "bj") or len(code) != 6 or not code.isdigit():
            continue
        if not code.startswith(("0", "1", "3", "4", "5", "6", "8", "92")):
            continue
        out.append({"code": code, "name": name, "market": mkt})
        if len(out) >= limit:
            break
    return out


def _search_eastmoney_suggest(q: str, limit: int) -> list[dict[str, Any]]:
    """东方财富智能搜索：完整覆盖北交所(920/83/43)、科创板(688)、创业板(30)、ST 与 ETF。"""
    url = (
        "https://searchapi.eastmoney.com/api/suggest/get?input="
        + urllib.parse.quote(q)
        + f"&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count={max(limit, 12)}"
    )
    try:
        raw = json.loads(_http_text(url, encoding="utf-8", timeout=3.5))
        rows = ((raw.get("QuotationCodeTable") or {}).get("Data")) or []
    except Exception:
        return []
    out = []
    for r in rows:
        code = str(r.get("Code") or "").strip()
        name = str(r.get("Name") or "").strip()
        sec_type = str(r.get("SecurityTypeName") or "")
        classify = str(r.get("Classify") or "")
        if len(code) != 6 or not code.isdigit():
            continue
        if not code.startswith(("0", "1", "3", "4", "5", "6", "8", "92")):
            continue
        if sec_type not in ("沪A", "深A", "京A", "科创板", "创业板", "基金", "ETF", "LOF") and classify not in ("AStock", "NEEQ", "Fund"):
            continue
        mkt = "bj" if code.startswith(("8", "4", "92")) else ("sh" if code.startswith(("6", "5")) else "sz")
        out.append({"code": code, "name": name or code, "market": mkt})
        if len(out) >= limit:
            break
    return out


def search_stocks(query: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """双源并行搜索（东财 Suggest + 腾讯 Smartbox）：代码/拼音/中文简称搜全 A 股（含北交所 920/83/43、科创、创业、ST、ETF）。"""
    q = str(query or "").strip()
    if not q:
        return []
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_tx = pool.submit(_search_tencent_smartbox, q, limit)
        f_em = pool.submit(_search_eastmoney_suggest, q, limit)
        tx_rows = f_tx.result()
        em_rows = f_em.result()

    # Merge: prioritize Eastmoney first when query looks like BSE or Chinese name, Tencent first for ST/general
    ordered = (em_rows + tx_rows) if q.startswith(("92", "83", "87", "43")) else (tx_rows + em_rows)
    out = []
    seen = set()
    for r in ordered:
        code = r["code"]
        if code in seen:
            continue
        seen.add(code)
        b = board_tag(code, r["name"])
        out.append({
            "code": code, "name": r["name"], "market": r["market"],
            "board": b["tag"], "board_cls": b["cls"],
            "board_prefix": b["prefix"], "board_limit": b["limit"],
            "is_st": b["is_st"], "st_tag": b["st_tag"],
        })
        if len(out) >= limit:
            break
    return out


def fetch_real_daily_bars(
    code: str,
    *,
    count: int = 320,
    cache_dir: Path | None = None,
    max_cache_age_s: int = 21600,
) -> tuple[list[dict[str, Any]], str]:
    """拉取真实 A 股前复权日线（带本地磁盘缓存；指数自动走非复权日线）。"""
    sym = _prefixed(code)
    is_index = sym in ("sh000001", "sz399001", "sz399006", "sh000300", "sh000688")
    cache_file = (Path(cache_dir) / f"{sym}.json") if cache_dir else None

    if cache_file and cache_file.is_file():
        try:
            age = time.time() - cache_file.stat().st_mtime
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= min(count, 40) and age <= max_cache_age_s:
                return cached[-count:], "real_tencent_cached"
        except (OSError, ValueError):
            pass

    param = f"{sym},day,,,{int(count)}" + ("" if is_index else ",qfq")
    # 北交所 (bj*) 必须走 newfqkline 接口才能拿到完整历史前复权日线；沪深也兼容 newfqkline 作为回退
    urls = (
        [
            f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={param}",
            f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={param}",
        ]
        if sym.startswith("bj")
        else [
            f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={param}",
            f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={param}",
        ]
    )
    bars: list[dict[str, Any]] = []
    for url in urls:
        cur: list[dict[str, Any]] = []
        try:
            raw = json.loads(_http_text(url, encoding="utf-8", timeout=8.0))
            node = (raw.get("data") or {}).get(sym) or {}
            rows = node.get("qfqday") or node.get("day") or []
            for r in rows:
                if not isinstance(r, list) or len(r) < 6:
                    continue
                op, cl, hi, lo, vol = _f(r[1]), _f(r[2]), _f(r[3]), _f(r[4]), _f(r[5])
                if None in (op, cl, hi, lo):
                    continue
                cur.append({
                    "date": str(r[0])[:10],
                    "open": op,
                    "close": cl,
                    "high": hi,
                    "low": lo,
                    "volume": vol or 0.0,
                })
        except Exception:
            cur = []
        if len(cur) > len(bars):
            bars = cur
        if len(bars) >= 15:
            break

    # Third fallback: Sina daily K-line (covers bj/sh/sz)
    if len(bars) < 10 and not is_index:
        try:
            s_url = (
                "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                f"CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={int(count)}"
            )
            s_rows = json.loads(_http_text(s_url, encoding="utf-8", timeout=8.0))
            if isinstance(s_rows, list) and len(s_rows) > len(bars):
                parsed = []
                for r in s_rows:
                    op, cl, hi, lo, vol = _f(r.get("open")), _f(r.get("close")), _f(r.get("high")), _f(r.get("low")), _f(r.get("volume"))
                    if None in (op, cl, hi, lo):
                        continue
                    parsed.append({"date": str(r.get("day") or "")[:10], "open": op, "close": cl, "high": hi, "low": lo, "volume": vol or 0.0})
                if len(parsed) > len(bars):
                    bars = parsed
        except Exception:
            pass

    if bars:
        if cache_file:
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(bars, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return bars[-count:], "real_tencent_live"

    # Stale cache fallback if network temporarily unreachable
    if cache_file and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached[-count:], "real_tencent_stale_cache"
        except (OSError, ValueError):
            pass
    return [], "unavailable"


def fetch_real_monthly_bars(
    code: str,
    *,
    count: int = 72,
    cache_dir: Path | None = None,
    max_cache_age_s: int = 21600,
) -> tuple[list[dict[str, Any]], str]:
    """拉取真实 A 股 3-6 年前复权月 K 线（支持沪深/科创/创业/北交所/ETF）。"""
    sym = _prefixed(code)
    is_index = sym in ("sh000001", "sz399001", "sz399006", "sh000300", "sh000688")
    cache_file = (Path(cache_dir) / f"{sym}_month.json") if cache_dir else None
    if cache_file and cache_file.is_file():
        try:
            age = time.time() - cache_file.stat().st_mtime
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= 6 and age <= max_cache_age_s:
                return cached[-count:], "real_tencent_month_cached"
        except (OSError, ValueError):
            pass

    param = f"{sym},month,,,{int(count)}" + ("" if is_index else ",qfq")
    urls = [
        f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={param}",
        f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={param}",
    ]
    bars: list[dict[str, Any]] = []
    for url in urls:
        cur: list[dict[str, Any]] = []
        try:
            raw = json.loads(_http_text(url, encoding="utf-8", timeout=8.0))
            node = (raw.get("data") or {}).get(sym) or {}
            rows = node.get("qfqmonth") or node.get("month") or []
            for r in rows:
                if not isinstance(r, list) or len(r) < 6:
                    continue
                op, cl, hi, lo, vol = _f(r[1]), _f(r[2]), _f(r[3]), _f(r[4]), _f(r[5])
                if None in (op, cl, hi, lo):
                    continue
                cur.append({"date": str(r[0])[:10], "open": op, "close": cl, "high": hi, "low": lo, "volume": vol or 0.0})
        except Exception:
            cur = []
        if len(cur) > len(bars):
            bars = cur
        if len(bars) >= 12:
            break

    if bars:
        if cache_file:
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(bars, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return bars[-count:], "real_tencent_month_live"

    daily, dsrc = fetch_real_daily_bars(code, count=360, cache_dir=cache_dir)
    if daily:
        return aggregate_monthly(daily), f"{dsrc}_monthly"
    return [], "unavailable"


def aggregate_monthly(daily_bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将日线聚合为自然月 K 线（当月直拉不可用或离线模拟时兜底）。"""
    buckets: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for b in daily_bars:
        key = str(b["date"])[:7]
        if key not in buckets:
            buckets[key] = dict(b)
            order.append(key)
        else:
            cur = buckets[key]
            cur["date"] = b["date"]
            cur["close"] = b["close"]
            cur["high"] = max(cur["high"], b["high"])
            cur["low"] = min(cur["low"], b["low"])
            cur["volume"] = round(float(cur.get("volume") or 0) + float(b.get("volume") or 0), 2)
    return [buckets[k] for k in order]


def fetch_intraday(code: str) -> dict[str, Any]:
    """拉取当日真实分时曲线（含均价线 VWAP、昨收参考价与分时量能）。"""
    sym = _prefixed(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={sym}"
    try:
        raw = json.loads(_http_text(url, encoding="utf-8", timeout=6.0))
        node = (raw.get("data") or {}).get(sym) or {}
        qt = (node.get("qt") or {}).get(sym) or []
        prev_close = _f(qt[4]) if len(qt) > 4 else None
        name = str(qt[1]).strip() if len(qt) > 1 else code
        rows = ((node.get("data") or {}).get("data")) or []
        pts = []
        cum_pv = 0.0
        cum_v = 0.0
        prev_cum_vol = 0.0
        for row in rows:
            parts = str(row).split()
            if len(parts) < 3:
                continue
            hhmm = parts[0]
            px = _f(parts[1])
            cum_vol = _f(parts[2]) or 0.0
            if px is None:
                continue
            bar_vol = max(0.0, cum_vol - prev_cum_vol)
            prev_cum_vol = cum_vol
            cum_pv += px * bar_vol
            cum_v += bar_vol
            vwap = round(cum_pv / cum_v, 3) if cum_v > 0 else px
            pts.append({
                "time": f"{hhmm[:2]}:{hhmm[2:4]}" if len(hhmm) >= 4 else hhmm,
                "price": px,
                "avg": vwap,
                "volume": bar_vol,
            })
        if pts:
            return {
                "ok": True,
                "code": sym[-6:],
                "name": name,
                "date": (node.get("data") or {}).get("date") or time.strftime("%Y%m%d"),
                "prev_close": prev_close or pts[0]["price"],
                "points": pts,
                "source": "real_tencent_minute",
            }
    except Exception:
        pass
    return {"ok": False, "code": sym[-6:], "points": [], "error": "intraday_unavailable"}


def aggregate_weekly(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将真实日线聚合成标准 ISO 周 K 线。"""
    weeks: dict[tuple[int, int], dict[str, Any]] = {}
    order: list[tuple[int, int]] = []
    for b in bars:
        try:
            d = date.fromisoformat(b["date"][:10])
            wk = d.isocalendar()[:2]
        except ValueError:
            continue
        if wk not in weeks:
            order.append(wk)
            weeks[wk] = {
                "date": b["date"],
                "open": b["open"],
                "high": b["high"],
                "low": b["low"],
                "close": b["close"],
                "volume": b.get("volume") or 0.0,
            }
        else:
            w = weeks[wk]
            w["date"] = b["date"]
            w["high"] = max(w["high"], b["high"])
            w["low"] = min(w["low"], b["low"])
            w["close"] = b["close"]
            w["volume"] += b.get("volume") or 0.0
    return [weeks[k] for k in order]


def _ema_series(vals: list[float], n: int) -> list[float]:
    if not vals:
        return []
    k = 2.0 / (n + 1)
    e = vals[0]
    out = [e]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def _rsi_series(closes: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    out[n] = 100.0 if al == 0 else round(100.0 - 100.0 / (1.0 + ag / al), 2)
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
        out[i + 1] = 100.0 if al == 0 else round(100.0 - 100.0 / (1.0 + ag / al), 2)
    return out


def compute_full_technicals(
    code: str,
    raw_bars: list[dict[str, Any]],
    *,
    name: str | None = None,
    source: str = "real_tencent",
    period: str = "daily",
    limit: int = 90,
    quote: dict[str, Any] | None = None,
    trade_markers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """输出完整技术面数据包：OHLC + MA5/10/20/60 + BOLL + MACD + RSI6/14 + KDJ + 诊断标签。"""
    clean = str(code).strip()[-6:]
    digits = 3 if clean.startswith(("5", "15", "16")) else 2
    if period == "weekly":
        bars = aggregate_weekly(raw_bars)
    elif period == "monthly":
        # If already monthly bars (dates > 20 days apart on average), keep as-is; else aggregate
        is_already_monthly = len(raw_bars) >= 2 and str(raw_bars[0]["date"])[:7] != str(raw_bars[1]["date"])[:7]
        bars = list(raw_bars) if is_already_monthly else aggregate_monthly(raw_bars)
    else:
        bars = list(raw_bars)
    if not bars:
        return {"ok": False, "code": clean, "error": "no_bars", "bars": []}

    closes = [float(b["close"]) for b in bars]
    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]

    # MACD(12, 26, 9)
    ef = _ema_series(closes, 12)
    es = _ema_series(closes, 26)
    dif = [round(a - b, 4) for a, b in zip(ef, es)]
    dea = [round(x, 4) for x in _ema_series(dif, 9)]
    macd_hist = [round((a - b) * 2, 4) for a, b in zip(dif, dea)]

    # RSI(6) & RSI(14)
    rsi6 = _rsi_series(closes, 6)
    rsi14 = _rsi_series(closes, 14)

    # KDJ(9, 3, 3)
    k_val, d_val = 50.0, 50.0
    ks, ds, js = [], [], []
    for i in range(len(bars)):
        lo9 = min(lows[max(0, i - 8): i + 1])
        hi9 = max(highs[max(0, i - 8): i + 1])
        rsv = 50.0 if hi9 <= lo9 else (closes[i] - lo9) / (hi9 - lo9) * 100.0
        k_val = (2.0 / 3.0) * k_val + (1.0 / 3.0) * rsv
        d_val = (2.0 / 3.0) * d_val + (1.0 / 3.0) * k_val
        j_val = 3.0 * k_val - 2.0 * d_val
        ks.append(round(k_val, 2))
        ds.append(round(d_val, 2))
        js.append(round(j_val, 2))

    enriched: list[dict[str, Any]] = []
    for i, b in enumerate(bars):
        c_sl = closes[: i + 1]
        prev_c = closes[i - 1] if i > 0 else float(b["open"])
        pct = round((closes[i] / prev_c - 1) * 100, 2) if prev_c > 0 else 0.0
        ma5 = round(sum(c_sl[-5:]) / 5, digits) if len(c_sl) >= 5 else None
        ma10 = round(sum(c_sl[-10:]) / 10, digits) if len(c_sl) >= 10 else None
        ma20 = round(sum(c_sl[-20:]) / 20, digits) if len(c_sl) >= 20 else None
        ma60 = round(sum(c_sl[-60:]) / 60, digits) if len(c_sl) >= 60 else None
        boll_up = boll_dn = None
        if len(c_sl) >= 20 and ma20 is not None:
            win = c_sl[-20:]
            std = math.sqrt(sum((x - ma20) ** 2 for x in win) / 20.0)
            boll_up = round(ma20 + 2 * std, digits)
            boll_dn = round(ma20 - 2 * std, digits)
        enriched.append({
            "date": b["date"],
            "open": round(float(b["open"]), digits),
            "high": round(float(b["high"]), digits),
            "low": round(float(b["low"]), digits),
            "close": round(float(b["close"]), digits),
            "pct": pct,
            "volume": float(b.get("volume") or 0.0),
            "ma5": ma5,
            "ma10": ma10,
            "ma20": ma20,
            "ma60": ma60,
            "boll_up": boll_up,
            "boll_mid": ma20,
            "boll_dn": boll_dn,
            "dif": dif[i],
            "dea": dea[i],
            "macd": macd_hist[i],
            "rsi6": rsi6[i],
            "rsi14": rsi14[i],
            "k": ks[i],
            "d": ds[i],
            "j": js[i],
        })

    tail = enriched[-max(15, int(limit)):]
    last = tail[-1]
    prev = tail[-2] if len(tail) >= 2 else last
    hi20 = round(max(b["high"] for b in tail[-20:]), digits)
    lo20 = round(min(b["low"] for b in tail[-20:]), digits)

    # Structured Technical Diagnosis
    signals: list[dict[str, str]] = []
    if last["ma5"] and last["ma10"] and last["ma20"]:
        if last["close"] >= last["ma5"] >= last["ma10"] >= last["ma20"]:
            signals.append({"label": "多头排列", "tone": "up", "detail": "价格站稳 MA5 > MA10 > MA20，右侧趋势强劲"})
        elif last["close"] <= last["ma5"] <= last["ma10"] <= last["ma20"]:
            signals.append({"label": "空头排列", "tone": "down", "detail": "均线空头压制，注意回避下跌惯性"})
        elif last["close"] >= last["ma5"] and last["close"] >= last["ma20"]:
            signals.append({"label": "站上生命线", "tone": "up", "detail": "收盘位于 MA5 与 MA20 上方"})
        else:
            signals.append({"label": "均线震荡", "tone": "neutral", "detail": f"现价处于 MA5({last['ma5']}) 与 MA20({last['ma20']}) 间整理"})

    if last["dif"] > last["dea"]:
        if prev["dif"] <= prev["dea"]:
            signals.append({"label": "MACD 刚金叉", "tone": "up", "detail": f"DIF 上穿 DEA（柱 {last['macd']:+.3f}）"})
        else:
            signals.append({"label": "MACD 多头", "tone": "up", "detail": f"DIF({last['dif']:.3f}) > DEA({last['dea']:.3f})"})
    else:
        if prev["dif"] >= prev["dea"]:
            signals.append({"label": "MACD 刚死叉", "tone": "down", "detail": f"DIF 下穿 DEA（柱 {last['macd']:+.3f}）"})
        else:
            signals.append({"label": "MACD 空头", "tone": "down", "detail": f"DIF({last['dif']:.3f}) < DEA({last['dea']:.3f})"})

    if last["rsi14"] is not None:
        if last["rsi14"] >= 75:
            signals.append({"label": f"RSI超买({last['rsi14']})", "tone": "warn", "detail": "短线偏热，谨防追高回踩"})
        elif last["rsi14"] <= 30:
            signals.append({"label": f"RSI超卖({last['rsi14']})", "tone": "up", "detail": "短线超跌，关注止跌反抽信号"})
        else:
            signals.append({"label": f"RSI中性({last['rsi14']})", "tone": "neutral", "detail": "动量处于健康区间"})

    if last["boll_up"] and last["boll_dn"]:
        if last["close"] >= last["boll_up"]:
            signals.append({"label": "突破布林上轨", "tone": "warn", "detail": f"站上上轨 {last['boll_up']}，强势加速或偏离"})
        elif last["close"] <= last["boll_dn"]:
            signals.append({"label": "触及布林下轨", "tone": "down", "detail": f"回踩下轨 {last['boll_dn']} 支撑测试"})

    if last["k"] > last["d"] and last["j"] < 85:
        signals.append({"label": "KDJ金叉区", "tone": "up", "detail": f"K={last['k']} D={last['d']} J={last['j']}"})
    elif last["j"] >= 95:
        signals.append({"label": "KDJ钝化预警", "tone": "warn", "detail": f"J值达 {last['j']}，防短线回撤"})

    # Visual beginner-friendly indicator cards (Q-version DaFeiYu + ELI5 translation)
    vr_val = (quote or {}).get("vr")
    if vr_val is None and len(tail) >= 6:
        v5 = sum(b["volume"] for b in tail[-6:-1]) / 5.0
        vr_val = round(last["volume"] / v5, 2) if v5 > 0 else 1.0

    # 1) Trend (MA)
    if last["ma5"] and last["ma20"] and last["close"] >= last["ma5"] >= last["ma20"]:
        v_trend = {
            "key": "ma", "title": "均线趋势", "badge": "多头起飞", "tone": "up", "meter": 85,
            "sprite": "./assets/ind_bull.jpg",
            "headline": f"股价站稳 5日线({last['ma5']}) 与 20日线({last['ma20']}) 上方",
            "eli5_now": "大肥鱼冲浪中！最近买进去的人基本都在赚钱，顺水行舟最轻松～",
        }
    elif last["ma5"] and last["ma20"] and last["close"] < last["ma5"] and last["close"] < last["ma20"]:
        v_trend = {
            "key": "ma", "title": "均线趋势", "badge": "空头潜水", "tone": "down", "meter": 20,
            "sprite": "./assets/mascot_panic.jpg",
            "headline": f"股价落在 5日/20日均线下方，上方压力位 {last['ma20']}",
            "eli5_now": "现在在水下逆流游呢，上方全是套牢盘压着，别急着伸手接飞刀！",
        }
    else:
        v_trend = {
            "key": "ma", "title": "均线趋势", "badge": "震荡整理", "tone": "neutral", "meter": 52,
            "sprite": "./assets/ind_range.jpg",
            "headline": f"股价在 MA5({last['ma5'] or '--'}) 与 MA20({last['ma20'] or '--'}) 之间拉锯",
            "eli5_now": "大肥鱼先泡茶观望～多空正在拔河，等选出方向再跟不迟。",
        }

    # 2) Momentum (MACD)
    if last["dif"] > last["dea"] and last["macd"] > 0:
        v_macd = {
            "key": "macd", "title": "MACD 动能", "badge": "红柱多头", "tone": "up", "meter": 80,
            "sprite": "./assets/ind_bull.jpg",
            "headline": f"DIF({last['dif']:.3f}) > DEA({last['dea']:.3f}) · 红柱 {last['macd']:+.3f}",
            "eli5_now": "发动机踩油门啦！短期涨势跑赢长期均速，动能正往上涨。",
        }
    elif last["dif"] <= last["dea"] and last["macd"] < 0:
        v_macd = {
            "key": "macd", "title": "MACD 动能", "badge": "绿柱偏弱", "tone": "down", "meter": 25,
            "sprite": "./assets/mascot_panic.jpg",
            "headline": f"DIF({last['dif']:.3f}) < DEA({last['dea']:.3f}) · 绿柱 {last['macd']:+.3f}",
            "eli5_now": "动力引擎松油门了，下跌惯性还在，等绿柱缩脚或翻红更稳妥。",
        }
    else:
        v_macd = {
            "key": "macd", "title": "MACD 动能", "badge": "临界变盘", "tone": "neutral", "meter": 50,
            "sprite": "./assets/ind_range.jpg",
            "headline": f"DIF 与 DEA 贴近（柱 {last['macd']:+.3f}）",
            "eli5_now": "两条线快撞在一起了，随时可能金叉起飞或者死叉回踩，盯紧哦！",
        }

    # 3) Capital Heat (Volume Ratio)
    vr_num = float(vr_val or 1.0)
    if vr_num >= 1.8:
        v_vol = {
            "key": "vr", "title": "量比热度", "badge": f"放量 {vr_num:.2f}x", "tone": "up", "meter": min(98, int(vr_num * 32)),
            "sprite": "./assets/mascot_profit.jpg",
            "headline": f"今日成交节奏是近 5 日均值的 {vr_num:.2f} 倍",
            "eli5_now": "鱼塘突然涌进一大群抢鱼的人！大资金明显在动手，关注真突破还是出货。",
        }
    elif vr_num <= 0.75:
        v_vol = {
            "key": "vr", "title": "量比热度", "badge": f"缩量 {vr_num:.2f}x", "tone": "neutral", "meter": max(12, int(vr_num * 45)),
            "sprite": "./assets/ind_range.jpg",
            "headline": f"今日成交节奏仅为近 5 日均值的 {vr_num:.2f} 倍",
            "eli5_now": "大伙都在岸边喝茶摸鱼呢，没啥大资金进出，走势通常比较温和。",
        }
    else:
        v_vol = {
            "key": "vr", "title": "量比热度", "badge": f"温和 {vr_num:.2f}x", "tone": "neutral", "meter": int(min(75, vr_num * 42)),
            "sprite": "./assets/mascot_idle.jpg",
            "headline": f"成交活跃度正常（量比 {vr_num:.2f}）",
            "eli5_now": "买鱼卖鱼的人数和平常差不多，属于健康的正常换手节奏～",
        }

    # 4) Temperature (RSI & KDJ)
    rsi_v = float(last["rsi14"]) if last["rsi14"] is not None else 50.0
    if rsi_v >= 75 or last["j"] >= 95:
        badge_hot = f"发烧过热 {rsi_v:.0f}°" if rsi_v >= 75 else f"KDJ过热 J={last['j']:.0f}"
        v_heat = {
            "key": "rsi", "title": "冷热温度计", "badge": badge_hot, "tone": "warn", "meter": min(98, max(int(rsi_v), 82)),
            "sprite": "./assets/ind_overheat.jpg",
            "headline": f"RSI14={rsi_v:.1f} · KDJ(J={last['j']:.1f}) 偏热",
            "eli5_now": "呼呼太烫啦！短线涨太急容易喘口气回调，新手千万别在这时候一把梭哈追高！",
        }
    elif rsi_v <= 30 or last["j"] <= 10:
        badge_cold = f"冰点超卖 {rsi_v:.0f}°" if rsi_v <= 30 else f"短线超跌 J={last['j']:.0f}"
        v_heat = {
            "key": "rsi", "title": "冷热温度计", "badge": badge_cold, "tone": "down", "meter": max(8, min(int(rsi_v), 22)),
            "sprite": "./assets/mascot_panic.jpg",
            "headline": f"RSI14={rsi_v:.1f} · KDJ(J={last['j']:.1f}) 偏冷",
            "eli5_now": "冻成冰块啦！短期跌得有点过头，随时可能有反抽，但要等企稳阳线再看。",
        }
    else:
        v_heat = {
            "key": "rsi", "title": "冷热温度计", "badge": f"舒适区 {rsi_v:.0f}°", "tone": "up" if rsi_v >= 55 else "neutral", "meter": int(rsi_v),
            "sprite": "./assets/mascot_idle.jpg",
            "headline": f"RSI14={rsi_v:.1f} · KDJ(K={last['k']:.0f}/D={last['d']:.0f}/J={last['j']:.0f})",
            "eli5_now": "水温刚刚好～既没涨过头发烧，也没跌太惨，情绪很健康！",
        }

    disp_name = name or (quote or {}).get("name") or clean
    b_info = board_tag(clean, disp_name)

    # Risk alert banners for beginners (ST / BSE 30cm / STAR-CYB 20cm / Overheat)
    risk_alerts: list[dict[str, str]] = []
    if b_info["is_st"]:
        risk_alerts.append({
            "level": "danger",
            "badge": f"{b_info['st_tag']} 风险警示",
            "text": f"肥鱼防雷提醒：这是 {b_info['st_tag']} 风险警示股（存在财务亏损或退市风险，涨跌停 {b_info['limit']}），小白只看不乱碰哦！",
        })
    if b_info["tag"] == "北":
        risk_alerts.append({
            "level": "warn",
            "badge": "BJ·北交所 ±30%",
            "text": "肥鱼过山车提醒：北交所单日最高涨跌 ±30%（普通主板的 3 倍），波动非常刺激，千万别一把梭哈！",
        })
    elif b_info["tag"] in ("科创", "创"):
        risk_alerts.append({
            "level": "info",
            "badge": f"{b_info['prefix']} ±20%",
            "text": f"肥鱼波动提醒：{b_info['prefix']} 涨跌停 ±20%（俗称 20cm），比主板弹性大一倍，盯紧止损线！",
        })
    if rsi_v >= 75 or last["j"] >= 95:
        risk_alerts.append({
            "level": "warn",
            "badge": "短线发烧过热",
            "text": f"肥鱼降温提醒：RSI({rsi_v:.0f}°) / KDJ(J={last['j']:.0f}) 已进入超买过热区，最近涨太急随时可能冷水回踩，别在最烫手时追高！",
        })

    # One-sentence 5-year-old ELI5 summary combining Trend + MACD + Heat + Board
    if b_info["is_st"]:
        eli5_summary = {
            "tone": "warn",
            "tag": f"高危防雷 · {b_info['st_tag']}",
            "headline": f"{disp_name} 戴着 {b_info['st_tag']} 风险警示帽，当前处于「{v_trend['badge']} / {v_heat['badge']}」。",
            "advice": "哪怕短期反弹再诱人，新手也当故事看热闹就好，切忌重仓赌退市股！",
        }
    elif v_trend["tone"] == "up" and v_macd["tone"] == "up" and v_heat["tone"] != "warn":
        eli5_summary = {
            "tone": "up",
            "tag": "多头顺风 · 趋势健康",
            "headline": f"{disp_name} 站稳 5日/20日均线，MACD 踩着红柱油门，水温 {rsi_v:.0f}° 还不烫手。",
            "advice": f"技术面很漂亮！如果大盘也在晴天，可放观察池紧盯；跌破 20 日均线({last['ma20']})就要警惕转弱。",
        }
    elif v_heat["tone"] == "warn":
        eli5_summary = {
            "tone": "warn",
            "tag": "短线发烧 · 谨防追高",
            "headline": f"{disp_name} 短期冲太猛已经有点发烧（RSI {rsi_v:.0f}° / J={last['j']:.0f}），获利盘随时可能兑现。",
            "advice": "手里有的别贪心，设好移动止盈；空仓的小朋友千万别眼红追在山顶，等回踩均线再看！",
        }
    elif v_trend["tone"] == "down" and (rsi_v <= 30 or last["j"] <= 10):
        eli5_summary = {
            "tone": "down",
            "tag": "下跌超卖 · 喘气待稳",
            "headline": f"{disp_name} 还在均线水下潜水，但短线跌过头了（{v_heat['badge']}），随时可能有技术反抽。",
            "advice": "先别急着徒手接飞刀！放进自选观察，等出现放量红柱重新站上 5 日线({last['ma5']})再考虑。",
        }
    elif v_trend["tone"] == "down":
        eli5_summary = {
            "tone": "down",
            "tag": "水下偏弱 · 多看少动",
            "headline": f"{disp_name} 处于 5日/20日均线下方，MACD 绿柱偏弱，上方套牢压力在 {last['ma20']} 附近。",
            "advice": "顺水推舟容易、逆水行舟累，新手先看戏保存体力，等趋势拐头翻红再出手。",
        }
    else:
        eli5_summary = {
            "tone": "flat",
            "tag": "箱体拔河 · 耐心等方向",
            "headline": f"{disp_name} 在近期地板({lo20})与天花板({hi20})之间拉锯，量比 {vr_num:.2f}x、水温 {rsi_v:.0f}°。",
            "advice": "多空还在打平手，大肥鱼建议先喝茶观望，突破天花板放量或回踩地板缩量企稳时更有把握。",
        }

    return {
        "ok": True,
        "code": clean,
        "name": disp_name,
        "board": b_info["tag"],
        "board_cls": b_info["cls"],
        "board_prefix": b_info["prefix"],
        "board_limit": b_info["limit"],
        "is_st": b_info["is_st"],
        "st_tag": b_info["st_tag"],
        "period": period,
        "source": source,
        "digits": digits,
        "count": len(tail),
        "latest": {
            **last,
            "vr": vr_num,
            "hi20": hi20,
            "lo20": lo20,
            "dist_hi20_pct": round((last["close"] / hi20 - 1) * 100, 1) if hi20 else None,
            "macd_cross": "golden" if last["dif"] > last["dea"] else "dead",
        },
        "key_levels": {"hi20": hi20, "lo20": lo20, "ma20": last["ma20"], "ma5": last["ma5"]},
        "eli5_summary": eli5_summary,
        "risk_alerts": risk_alerts,
        "diagnosis": signals,
        "visual_indicators": [v_trend, v_macd, v_vol, v_heat],
        "quote": quote,
        "markers": trade_markers or [],
        "bars": tail,
    }
