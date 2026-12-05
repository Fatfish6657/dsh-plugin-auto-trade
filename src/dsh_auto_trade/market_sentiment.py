"""A 股公开基本面、情绪周期、主力资金轮动与龙虎榜引擎（纯标准库 · 零鉴权公开接口）。

合规声明：仅从主流财经网站公开未鉴权接口实时拉取数据用于个人学习研究与模拟盘，
不包含任何账号凭据、Cookie 或商业密钥；所有单源异常均独立降级，不影响主盯盘功能。
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

from . import market_live

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://finance.sina.com.cn/",
}
_EM_UT = "7eea3edcaed734bea9cbfc24409ed989"


def _f(val: Any) -> float | None:
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _get_json(url: str, *, timeout: float = 6.0, referer: str | None = None) -> Any:
    headers = dict(_UA)
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with _DIRECT.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _em_code(code: str) -> str:
    c = str(code).strip()[-6:]
    if c.startswith(("8", "4", "92")):
        return f"BJ{c}"
    if c.startswith(("6", "5", "9")):
        return f"SH{c}"
    return f"SZ{c}"


# ------------------------------------------------------------------ 1. Stock Fundamentals (个股基本面)
def fetch_fundamentals(code: str, *, quote: dict[str, Any] | None = None) -> dict[str, Any]:
    """拉取个股公司概况 + 最新财报核心比率，并生成大肥鱼一句话基本面体检。"""
    t0 = time.time()
    c = str(code).strip()[-6:]
    is_etf = c.startswith(("5", "15", "16"))
    b_info = market_live.board_tag(c, (quote or {}).get("name") or "")

    if is_etf:
        nm = (quote or {}).get("name") or c
        return {
            "ok": True,
            "code": c,
            "name": nm,
            "is_etf": True,
            "board_prefix": b_info["prefix"],
            "industry": "交易所交易基金 (ETF)",
            "province": "沪深交易所",
            "profile": f"{nm}（{c}）是追踪一篮子标的的指数/行业 ETF，天然分散个股暴雷风险，且 A 股买卖 ETF 免收印花税，非常适合新手用来跟踪主线方向。",
            "metrics": {
                "pe": None,
                "pb": None,
                "roe": None,
                "gross_margin": None,
                "net_margin": None,
                "rev_yoy": None,
                "profit_yoy": None,
                "debt_ratio": None,
                "eps": None,
                "bps": None,
                "market_cap_yi": (quote or {}).get("market_cap_yi"),
                "float_cap_yi": (quote or {}).get("float_cap_yi"),
                "report_period": "ETF无单家财报",
            },
            "verdict": {
                "tone": "up",
                "tag": "🧺 指数篮子 · 分散防雷",
                "text": "ETF 打包了一篮子行业股票，不存在单家公司突然财务暴雷退市的风险，适合用来稳健跟赛道！",
            },
            "elapsed_s": round(time.time() - t0, 2),
        }

    em_sym = _em_code(c)
    survey_url = f"https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax?code={em_sym}"
    zyzb_url = f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew?type=0&code={em_sym}"

    survey_data: dict[str, Any] = {}
    zyzb_row: dict[str, Any] = {}
    q = quote
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_sv = pool.submit(_get_json, survey_url, timeout=5.5, referer="https://emweb.securities.eastmoney.com/")
        f_zy = pool.submit(_get_json, zyzb_url, timeout=5.5, referer="https://emweb.securities.eastmoney.com/")
        f_q = None if q else pool.submit(market_live.fetch_rich_quotes, [c], timeout=4.5)
        try:
            sv = f_sv.result()
            jbzl = sv.get("jbzl") or []
            if isinstance(jbzl, list) and jbzl:
                survey_data = jbzl[0]
        except Exception:
            survey_data = {}
        try:
            zy = f_zy.result()
            rows = zy.get("data") or []
            if isinstance(rows, list) and rows:
                zyzb_row = rows[0]
        except Exception:
            zyzb_row = {}
        if f_q is not None:
            try:
                q = (f_q.result() or {}).get(c) or {}
            except Exception:
                q = {}

    q = q or {}
    nm = str(survey_data.get("SECURITY_NAME_ABBR") or q.get("name") or c)
    b_info = market_live.board_tag(c, nm)
    org_name = str(survey_data.get("ORG_NAME") or nm)
    industry = str(survey_data.get("EM2016") or survey_data.get("INDUSTRYCSRC1") or "A股上市公司")
    province = str(survey_data.get("PROVINCE") or "--")
    raw_prof = str(survey_data.get("ORG_PROFILE") or survey_data.get("BUSINESS_SCOPE") or "").strip()
    profile_short = (raw_prof[:180] + "…") if len(raw_prof) > 180 else (raw_prof or "暂未拉取到公司公开主营介绍。")

    pe = _f(q.get("pe"))
    pb = _f(q.get("pb"))
    mv = _f(q.get("market_cap_yi"))
    fmv = _f(q.get("float_cap_yi"))
    roe = _f(zyzb_row.get("ROEJQ"))
    gm = _f(zyzb_row.get("XSMLL"))
    nm_pct = _f(zyzb_row.get("XSJLL"))
    debt = _f(zyzb_row.get("ZCFZL"))
    rev_yoy = _f(zyzb_row.get("TOTALOPERATEREVETZ"))
    prof_yoy = _f(zyzb_row.get("PARENTNETPROFITTZ"))
    eps = _f(zyzb_row.get("EPSJB"))
    bps = _f(zyzb_row.get("BPS"))
    period = str(zyzb_row.get("REPORT_DATE_NAME") or "--")

    # DaFeiYu beginner fundamental health verdict
    if b_info["is_st"]:
        verdict = {
            "tone": "warn",
            "tag": f"⚠️ {b_info['st_tag']} 财务警示",
            "text": f"戴着 {b_info['st_tag']} 风险警示帽，基本面存在亏损或退市隐患，新手切勿当白马股长拿！",
        }
    elif (roe is not None and roe >= 10) and (prof_yoy is not None and prof_yoy >= 15) and (debt is None or debt < 65):
        verdict = {
            "tone": "up",
            "tag": "💎 绩优高成长",
            "text": f"赚钱能力强（ROE {roe:.1f}%）且利润同比大增 {prof_yoy:+.1f}%，负债率健康，属于基本面扎实的好学生！",
        }
    elif (prof_yoy is not None and prof_yoy >= 25) or (rev_yoy is not None and rev_yoy >= 20):
        verdict = {
            "tone": "up",
            "tag": "🚀 业绩提速扩张",
            "text": f"最新财报（{period}）增速亮眼（营收 {rev_yoy or 0:+.1f}% / 净利 {prof_yoy or 0:+.1f}%），注意结合 PE 估值别买太贵。",
        }
    elif (eps is not None and eps < 0) or (pe is not None and pe < 0) or (debt is not None and debt >= 75):
        verdict = {
            "tone": "down",
            "tag": "⚠️ 亏损或高负债提醒",
            "text": f"当前存在亏损（EPS={eps if eps is not None else '--'}）或负债率偏高（{debt if debt is not None else '--'}%），这类票波动大、靠题材驱动，一定要带硬止损！",
        }
    elif roe is not None and roe >= 6:
        verdict = {
            "tone": "flat",
            "tag": "⚖️ 基本面稳健",
            "text": f"最新财报（{period}）经营总体平稳（ROE {roe:.1f}%、毛利率 {gm if gm is not None else '--'}%），可结合技术面趋势择机跟踪。",
        }
    else:
        verdict = {
            "tone": "flat",
            "tag": "🔍 常规基本面",
            "text": f"所属行业「{industry}」，建议点开各项指标旁的 ? 了解估值与盈利质量后再决策。",
        }

    return {
        "ok": bool(survey_data or zyzb_row or q),
        "code": c,
        "name": nm,
        "org_name": org_name,
        "is_etf": False,
        "board_prefix": b_info["prefix"],
        "is_st": b_info["is_st"],
        "st_tag": b_info["st_tag"],
        "industry": industry,
        "province": province,
        "profile": profile_short,
        "metrics": {
            "pe": round(pe, 2) if pe is not None else None,
            "pb": round(pb, 2) if pb is not None else None,
            "roe": round(roe, 2) if roe is not None else None,
            "gross_margin": round(gm, 2) if gm is not None else None,
            "net_margin": round(nm_pct, 2) if nm_pct is not None else None,
            "rev_yoy": round(rev_yoy, 2) if rev_yoy is not None else None,
            "profit_yoy": round(prof_yoy, 2) if prof_yoy is not None else None,
            "debt_ratio": round(debt, 2) if debt is not None else None,
            "eps": round(eps, 3) if eps is not None else None,
            "bps": round(bps, 2) if bps is not None else None,
            "market_cap_yi": round(mv, 1) if mv is not None else None,
            "float_cap_yi": round(fmv, 1) if fmv is not None else None,
            "report_period": period,
        },
        "verdict": verdict,
        "elapsed_s": round(time.time() - t0, 2),
    }


# ------------------------------------------------------------------ 2. A-Share Sentiment Cycle (情绪周期 + 连板天梯)
def _latest_pool_date() -> tuple[str, dict[str, Any]]:
    """探测最近有涨停池数据的真实交易日（自动跳过周末与节假日）。"""
    today = date.today()
    for delta in range(8):
        ds = (today - timedelta(days=delta)).strftime("%Y%m%d")
        try:
            url = (
                f"https://push2ex.eastmoney.com/getTopicZTPool?ut={_EM_UT}"
                f"&dpt=wz.ztzt&Pageindex=0&pagesize=80&sort=lbc:desc&date={ds}"
            )
            res = _get_json(url, timeout=4.5, referer="https://quote.eastmoney.com/")
            data = res.get("data") or {}
            if data and (data.get("tc") or data.get("pool")):
                return ds, data
        except Exception:
            continue
    return today.strftime("%Y%m%d"), {}


def fetch_sentiment_cycle() -> dict[str, Any]:
    """拉取真实涨停池、炸板池、跌停池、昨涨停表现与连板天梯，计算 A 股情绪周期。"""
    t0 = time.time()
    ds, zt_data = _latest_pool_date()
    if not zt_data:
        return {"ok": False, "error": "sentiment_unavailable", "trade_date": ds}

    zb_url = f"https://push2ex.eastmoney.com/getTopicZBPool?ut={_EM_UT}&dpt=wz.ztzt&Pageindex=0&pagesize=40&sort=fbt:asc&date={ds}"
    dt_url = f"https://push2ex.eastmoney.com/getTopicDTPool?ut={_EM_UT}&dpt=wz.ztzt&Pageindex=0&pagesize=40&sort=fund:asc&date={ds}"
    yz_url = f"https://push2ex.eastmoney.com/getYesterdayZTPool?ut={_EM_UT}&dpt=wz.ztzt&Pageindex=0&pagesize=80&sort=zs:desc&date={ds}"

    zb_data, dt_data, yz_data = {}, {}, {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_zb = pool.submit(_get_json, zb_url, timeout=4.5, referer="https://quote.eastmoney.com/")
        f_dt = pool.submit(_get_json, dt_url, timeout=4.5, referer="https://quote.eastmoney.com/")
        f_yz = pool.submit(_get_json, yz_url, timeout=4.5, referer="https://quote.eastmoney.com/")
        for fut, slot in ((f_zb, "zb"), (f_dt, "dt"), (f_yz, "yz")):
            try:
                d = (fut.result() or {}).get("data") or {}
                if slot == "zb":
                    zb_data = d
                elif slot == "dt":
                    dt_data = d
                else:
                    yz_data = d
            except Exception:
                pass

    zt_count = int(zt_data.get("tc") or len(zt_data.get("pool") or []))
    zb_count = int(zb_data.get("tc") or len(zb_data.get("pool") or []))
    dt_count = int(dt_data.get("tc") or len(dt_data.get("pool") or []))
    attempt = zt_count + zb_count
    zb_rate = round((zb_count / attempt) * 100, 1) if attempt > 0 else 0.0
    seal_rate = round(100.0 - zb_rate, 1) if attempt > 0 else 0.0

    # Yesterday limit-up today's average return (赚钱效应溢价)
    yz_pool = yz_data.get("pool") or []
    yz_zdps = [_f(it.get("zdp")) for it in yz_pool if _f(it.get("zdp")) is not None]
    yz_avg_pct = round(sum(yz_zdps) / len(yz_zdps), 2) if yz_zdps else None
    yz_up_rate = round(sum(1 for x in yz_zdps if x > 0) / len(yz_zdps) * 100, 1) if yz_zdps else None

    # Consecutive board ladder (连板天梯)
    zt_pool = zt_data.get("pool") or []
    ladder_map: dict[int, list[dict[str, Any]]] = {}
    max_boards = 0
    for it in zt_pool:
        lbc = int(it.get("lbc") or 1)
        max_boards = max(max_boards, lbc)
        code = str(it.get("c") or "").zfill(6)
        nm = str(it.get("n") or code)
        b = market_live.board_tag(code, nm)
        ladder_map.setdefault(lbc, []).append({
            "code": code,
            "name": nm,
            "boards": lbc,
            "board": b["tag"],
            "board_cls": b["cls"],
            "st_tag": b["st_tag"],
            "sector": str(it.get("hybk") or ""),
            "price": round((_f(it.get("p")) or 0) / 1000.0, 2),
            "pct": round(_f(it.get("zdp")) or 0.0, 2),
            "seal_wan": round((_f(it.get("fund")) or 0) / 10000.0, 0),
        })

    ladder = [
        {"boards": lv, "count": len(ladder_map[lv]), "stocks": ladder_map[lv][:8]}
        for lv in sorted(ladder_map.keys(), reverse=True)
        if lv >= 2
    ]
    if not ladder and 1 in ladder_map:
        ladder = [{"boards": 1, "count": len(ladder_map[1]), "stocks": ladder_map[1][:8]}]

    # 5-stage A-share sentiment cycle classification
    score = 50.0
    score += min(25.0, (zt_count - 40) * 0.45)
    score -= min(30.0, dt_count * 0.65)
    score -= max(0.0, (zb_rate - 25.0) * 0.6)
    if yz_avg_pct is not None:
        score += max(-18.0, min(18.0, yz_avg_pct * 4.0))
    if max_boards >= 5:
        score += 8.0
    score = max(5, min(98, int(round(score))))

    if dt_count >= 30 or (zt_count < 35 and (yz_avg_pct is not None and yz_avg_pct < -1.5)):
        stage = {
            "id": "ice", "label": "❄️ 冰点绝望期", "tone": "down", "sprite": "./assets/mascot_panic.jpg",
            "advice": "跌停多、昨涨停吃面，属于情绪冰点！新手管住手别硬追，等冰点次日资金试探修复再看。",
        }
    elif zb_rate >= 42 and dt_count >= 15:
        stage = {
            "id": "ebb", "label": "🌧️ 分歧退潮期", "tone": "warn", "sprite": "./assets/ind_overheat.jpg",
            "advice": "炸板率偏高且高位开始分歧兑现，接力容错率变低，手里有高标注意落袋为安。",
        }
    elif zt_count >= 85 and zb_rate < 28 and (yz_avg_pct is None or yz_avg_pct >= 1.5):
        stage = {
            "id": "climax", "label": "🌋 情绪高潮期", "tone": "up", "sprite": "./assets/mascot_profit.jpg",
            "advice": "全场情绪极度亢奋、连板赚钱效应拉满！但高潮次日最容易分歧分化，别盲目追后排跟风股。",
        }
    elif zt_count >= 55 and seal_rate >= 68:
        stage = {
            "id": "ferment", "label": "🔥 主升发酵期", "tone": "up", "sprite": "./assets/ind_bull.jpg",
            "advice": "涨停多、封板稳、空间高度健康，是短线和趋势最舒服的顺风窗口，聚焦主线前排！",
        }
    else:
        stage = {
            "id": "repair", "label": "🌱 震荡修复期", "tone": "flat", "sprite": "./assets/ind_range.jpg",
            "advice": "市场情绪温和试探、热点轮动较快，适合低吸主线核心或用模拟盘观察，切忌追高轮动杂毛。",
        }

    qdate_real = str(zt_data.get("qdate") or ds)
    iso_date = f"{qdate_real[:4]}-{qdate_real[4:6]}-{qdate_real[6:8]}" if len(qdate_real) == 8 else qdate_real
    return {
        "ok": True,
        "trade_date": iso_date,
        "emotion_score": score,
        "stage": stage,
        "stats": {
            "zt_count": zt_count,
            "zb_count": zb_count,
            "dt_count": dt_count,
            "zb_rate_pct": zb_rate,
            "seal_rate_pct": seal_rate,
            "max_boards": max_boards,
            "yz_avg_pct": yz_avg_pct,
            "yz_up_rate_pct": yz_up_rate,
        },
        "ladder": ladder,
        "elapsed_s": round(time.time() - t0, 2),
    }


# ------------------------------------------------------------------ 3. Capital Rotation (行业 & 概念资金轮动)
def fetch_capital_rotation(*, kind: str = "industry", limit: int = 10) -> dict[str, Any]:
    """直连新浪公开板块资金流向接口，返回净流入 Top N 与净流出 Top N（含领涨龙头）。"""
    t0 = time.time()
    fenlei = "1" if kind == "concept" else "0"
    in_url = f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_bk?page=1&num={limit}&sort=netamount&asc=0&fenlei={fenlei}"
    out_url = f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/MoneyFlow.ssl_bkzj_bk?page=1&num={limit}&sort=netamount&asc=1&fenlei={fenlei}"

    def _parse(rows: Any) -> list[dict[str, Any]]:
        if not isinstance(rows, list):
            return []
        res = []
        for r in rows:
            net_yi = round((_f(r.get("netamount")) or 0.0) / 1e8, 2)
            chg_pct = round((_f(r.get("avg_changeratio")) or 0.0) * 100.0, 2)
            ratio_pct = round((_f(r.get("ratioamount")) or 0.0) * 100.0, 2)
            lead_sym = str(r.get("ts_symbol") or "")
            lead_code = lead_sym[-6:] if len(lead_sym) >= 6 else ""
            res.append({
                "category": str(r.get("category") or ""),
                "name": str(r.get("name") or ""),
                "pct": chg_pct,
                "net_yi": net_yi,
                "ratio_pct": ratio_pct,
                "leader_code": lead_code,
                "leader_name": str(r.get("ts_name") or ""),
                "leader_pct": round((_f(r.get("ts_changeratio")) or 0.0) * 100.0, 2) if _f(r.get("ts_changeratio")) is not None else None,
            })
        return res

    inflow, outflow = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_in = pool.submit(_get_json, in_url, timeout=5.0)
        f_out = pool.submit(_get_json, out_url, timeout=5.0)
        try:
            inflow = _parse(f_in.result())
        except Exception:
            inflow = []
        try:
            outflow = _parse(f_out.result())
        except Exception:
            outflow = []

    return {
        "ok": bool(inflow or outflow),
        "kind": "concept" if kind == "concept" else "industry",
        "inflow": inflow,
        "outflow": outflow,
        "elapsed_s": round(time.time() - t0, 2),
    }


# ------------------------------------------------------------------ 4. Dragon-Tiger List (龙虎榜 + 买卖五席位)
def fetch_lhb_list(*, limit: int = 24) -> dict[str, Any]:
    """拉取最新交易日公开龙虎榜上榜个股及净买入排行。"""
    t0 = time.time()
    url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        "reportName=RPT_DAILYBILLBOARD_DETAILSNEW"
        "&columns=SECURITY_CODE,SECURITY_NAME_ABBR,TRADE_DATE,EXPLAIN,CLOSE_PRICE,CHANGE_RATE,"
        "BILLBOARD_NET_AMT,BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,TURNOVERRATE,ACCUM_AMOUNT"
        f"&pageNumber=1&pageSize={max(limit * 2, 40)}&sortTypes=-1,-1&sortColumns=TRADE_DATE,BILLBOARD_NET_AMT"
    )
    try:
        raw = _get_json(url, timeout=6.0, referer="https://data.eastmoney.com/")
        rows = ((raw.get("result") or {}).get("data")) or []
    except Exception as exc:
        return {"ok": False, "error": str(exc), "items": []}

    if not rows:
        return {"ok": False, "error": "empty_lhb", "items": []}

    latest_date = str(rows[0].get("TRADE_DATE") or "")[:10]
    seen = set()
    items = []
    for r in rows:
        td = str(r.get("TRADE_DATE") or "")[:10]
        if td != latest_date:
            continue
        code = str(r.get("SECURITY_CODE") or "").strip().zfill(6)
        if code in seen or not code.isdigit():
            continue
        seen.add(code)
        nm = str(r.get("SECURITY_NAME_ABBR") or code)
        b = market_live.board_tag(code, nm)
        items.append({
            "code": code,
            "name": nm,
            "trade_date": td,
            "board": b["tag"],
            "board_cls": b["cls"],
            "board_limit": b["limit"],
            "is_st": b["is_st"],
            "st_tag": b["st_tag"],
            "price": round(_f(r.get("CLOSE_PRICE")) or 0.0, 2),
            "pct": round(_f(r.get("CHANGE_RATE")) or 0.0, 2),
            "turnover_pct": round(_f(r.get("TURNOVERRATE")) or 0.0, 2),
            "net_wan": round((_f(r.get("BILLBOARD_NET_AMT")) or 0.0) / 10000.0, 1),
            "buy_wan": round((_f(r.get("BILLBOARD_BUY_AMT")) or 0.0) / 10000.0, 1),
            "sell_wan": round((_f(r.get("BILLBOARD_SELL_AMT")) or 0.0) / 10000.0, 1),
            "reason": str(r.get("EXPLAIN") or "异常波动上榜"),
        })
        if len(items) >= limit:
            break

    return {
        "ok": bool(items),
        "trade_date": latest_date,
        "count": len(items),
        "items": items,
        "elapsed_s": round(time.time() - t0, 2),
    }


def fetch_lhb_seats(code: str, trade_date: str) -> dict[str, Any]:
    """拉取单只龙虎榜个股的买前五与卖前五营业部席位（自动标注机构/北向/游资）。"""
    c = str(code).strip()[-6:]
    td = str(trade_date or "").strip()[:10]
    filt = urllib.parse.quote(f"(SECURITY_CODE=\"{c}\")(TRADE_DATE='{td}')")
    buy_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        "reportName=RPT_BILLBOARD_DAILYDETAILSBUY"
        f"&columns=SECURITY_CODE,OPERATEDEPT_NAME,BUY,SELL,NET,TRADE_DATE&filter={filt}&pageNumber=1&pageSize=8"
    )
    sell_url = (
        "https://datacenter-web.eastmoney.com/api/data/v1/get?"
        "reportName=RPT_BILLBOARD_DAILYDETAILSSELL"
        f"&columns=SECURITY_CODE,OPERATEDEPT_NAME,BUY,SELL,NET,TRADE_DATE&filter={filt}&pageNumber=1&pageSize=8"
    )

    def _tag_seat(name: str) -> str:
        if "机构专用" in name:
            return "机构"
        if "股通专用" in name:
            return "北向"
        if "拉萨" in name:
            return "散户大本营"
        return "游资"

    def _parse(rows: Any) -> list[dict[str, Any]]:
        out = []
        seen = set()
        for r in (rows or []):
            dept = str(r.get("OPERATEDEPT_NAME") or "")
            if not dept or dept in seen:
                continue
            seen.add(dept)
            out.append({
                "dept": dept,
                "role": _tag_seat(dept),
                "buy_wan": round((_f(r.get("BUY")) or 0.0) / 10000.0, 1),
                "sell_wan": round((_f(r.get("SELL")) or 0.0) / 10000.0, 1),
                "net_wan": round((_f(r.get("NET")) or 0.0) / 10000.0, 1),
            })
            if len(out) >= 5:
                break
        return out

    buys, sells = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        fb = pool.submit(_get_json, buy_url, timeout=5.0, referer="https://data.eastmoney.com/")
        fs = pool.submit(_get_json, sell_url, timeout=5.0, referer="https://data.eastmoney.com/")
        try:
            buys = _parse(((fb.result() or {}).get("result") or {}).get("data"))
        except Exception:
            buys = []
        try:
            sells = _parse(((fs.result() or {}).get("result") or {}).get("data"))
        except Exception:
            sells = []

    return {"ok": bool(buys or sells), "code": c, "trade_date": td, "buys": buys, "sells": sells}


def fetch_sentiment_bundle(*, rotation_kind: str = "industry") -> dict[str, Any]:
    """并发拉取情绪周期 + 资金轮动 + 龙虎榜，任一模块失败独立降级。"""
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_s = pool.submit(fetch_sentiment_cycle)
        f_r = pool.submit(fetch_capital_rotation, kind=rotation_kind, limit=10)
        f_l = pool.submit(fetch_lhb_list, limit=24)
        sent = f_s.result()
        rot = f_r.result()
        lhb = f_l.result()
    return {
        "ok": bool(sent.get("ok") or rot.get("ok") or lhb.get("ok")),
        "as_of": time.strftime("%H:%M:%S"),
        "elapsed_s": round(time.time() - t0, 2),
        "sentiment": sent,
        "rotation": rot,
        "lhb": lhb,
    }
