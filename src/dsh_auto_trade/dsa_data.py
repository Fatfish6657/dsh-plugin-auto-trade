"""DSA 数据层薄封装 —— 只采数，不做分析，不调大模型，不推送。

设计约束：
1. 只吐数据，绝不吐「买入/卖出/评分」
2. 不主动推送，只在被调用时执行一次
3. 无需配置任何 LLM key，纯直连公开行情接口

实现取向：上游仓库只当「接口对照表」用，真正发请求的是这里的直连客户端。
原因（2026-11-23 实测）：
  - akshare 的 requests 走系统代理 → SSLError（本机 127.0.0.1:7890 会拦 TLS）
  - akshare 不带 UA → 东财直接 RemoteDisconnected
  - 用 requests.Session(trust_env=False) + 真 UA → 直连成功，全市场 5931 只

用法（必须用 dsa 的 venv 跑）：

    .venv\\Scripts\\python.exe dsa_data.py --what breadth
    .venv\\Scripts\\python.exe dsa_data.py --what kline --codes 601728,000823 --days 60
    .venv\\Scripts\\python.exe dsa_data.py --what intraday --codes 601728 --scale 5
    .venv\\Scripts\\python.exe dsa_data.py --what zhangting
    .venv\\Scripts\\python.exe dsa_data.py --what industry

输出统一 JSON 到 stdout：
    {"ok": true,  "what": "...", "as_of": "...", "source": "eastmoney", "data": {...}}
    {"ok": false, "what": "...", "error": "rate_limited", "detail": "..."}
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

SOURCE = "eastmoney"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
UT = "bd1d9ddb04089700cf9c27f6f7426281"
# 全部 A 股：沪深主板 + 创业板 + 科创板 + 北交所
FS_ALL_A = "m:0 t:6,m:0 t:80,m:1 t:2,m:1 t:23,m:0 t:81 s:2048"
FS_INDUSTRY = "m:90 t:2"

UA_LIST = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]

# 两次东财请求之间的最小间隔（秒）。上游项目的取值是随机 1-4 秒。
MIN_INTERVAL = 1.6
_last_at = 0.0
_nid = {"value": None, "expire": 0.0}


def _throttle():
    """按最小间隔节流，宁可慢，别被封。"""
    global _last_at
    now = time.time()
    wait = MIN_INTERVAL - (now - _last_at)
    if wait > 0:
        time.sleep(wait + random.uniform(0, 1.2))
    _last_at = time.time()


def _get_nid(ua: str):
    """公开未鉴权直连模式：不再上报设备指纹。"""
    return None


import urllib.error
import urllib.parse
import urllib.request


class _StdlibResp:
    def __init__(self, status: int, body: bytes):
        self.status_code = status
        self._body = body
        self.text = body.decode("utf-8", "replace")

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise urllib.error.HTTPError("", self.status_code, f"HTTP {self.status_code}", None, None)

    def json(self):
        return json.loads(self.text)


class _StdlibSession:
    """纯 Python 标准库直连会话：绕开系统代理、零第三方 pip 依赖。"""

    def __init__(self):
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.headers = {
            "User-Agent": random.choice(UA_LIST),
            "Referer": "https://quote.eastmoney.com/",
        }

    def get(self, url: str, *, params: dict | None = None, timeout: float = 20.0, headers: dict | None = None) -> _StdlibResp:
        full_url = url
        if params:
            qs = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            full_url = f"{url}{'&' if '?' in url else '?'}{qs}"
        merged = dict(self.headers)
        if headers:
            merged.update(headers)
        req = urllib.request.Request(full_url, headers=merged, method="GET")
        with self._opener.open(req, timeout=timeout) as resp:
            return _StdlibResp(getattr(resp, "status", 200), resp.read())


_session = None


class _Ctx:
    key = None


_CTX = _Ctx()


def session():
    """直连会话：纯标准库 urllib，不吃系统代理，带常规浏览器 UA。"""
    global _session
    if _session is None:
        _session = _StdlibSession()
    return _session


def get_json(url: str, params: dict, tries: int = 3):
    last = None
    for i in range(tries):
        try:
            _throttle()
            s = session()
            r = s.get(url, params=params, timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.6 * (i + 1))
    raise last  # type: ignore[misc]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_PROJECT = Path(__file__).resolve().parents[2]
CACHE_DIR = Path(os.environ.get("DSA_CACHE") or (_PROJECT / "runtime" / ".cache" / "dsa"))
# 各类数据的缓存时长（秒）。全市场快照一天内复用，避免反复拉 60 页。
PAGE_TTL = 420  # 分页快照 7 分钟过期，否则一天都在用早上的数
TTL = {"breadth": 1800, "zhangting": 300, "industry": 300,
       "kline": 3600, "intraday": 60}


def cache_path(what: str, key: str) -> Path:
    return CACHE_DIR / what / (key + ".json")


def cache_get(what: str, key: str):
    ttl = TTL.get(what, 60)
    f = cache_path(what, key)
    try:
        if f.is_file() and (time.time() - f.stat().st_mtime) < ttl:
            return json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return None


def cache_put(what: str, key: str, payload: dict) -> None:
    try:
        f = cache_path(what, key)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def emit(payload: dict) -> None:
    key = getattr(_CTX, "key", None)
    if payload.get("ok") and key:
        cache_put(payload["what"], key, payload)
    print(json.dumps(payload, ensure_ascii=False, default=str))


def fail(what: str, error: str, detail: str = "") -> None:
    emit({"ok": False, "what": what, "error": error,
          "detail": str(detail)[:400], "at": now_iso()})
    sys.exit(0)


def norm_code(code: str) -> str:
    code = code.strip().upper()
    for p in ("SH", "SZ", "BJ"):
        if code.startswith(p):
            code = code[2:]
    return code


def secid(code: str) -> str:
    """东财 secid：1=沪，0=深/北。"""
    code = norm_code(code)
    if code.startswith(("60", "68", "se", "5", "11", "9")):
        return f"1.{code}"
    if code.startswith(("00", "30", "20", "15", "16", "12")):
        return f"0.{code}"
    if code.startswith(("43", "83", "87", "92")):
        return f"0.{code}"
    return f"1.{code}"


# ---------------------------------------------------------------- breadth
SINA_LIST_URL = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/"
                 "json_v2.php/Market_Center.getHQNodeData")


def _sina_page(page: int, num: int = 100):
    s = session()
    s.headers["Referer"] = "https://finance.sina.com.cn/"
    _throttle()
    r = s.get(SINA_LIST_URL, timeout=20, params={
        "page": page, "num": num, "sort": "symbol", "asc": 1,
        "node": "hs_a", "symbol": "", "_s_r_a": "page"})
    r.raise_for_status()
    txt = (r.text or "").strip()
    if not txt or txt == "null":
        return []
    return json.loads(txt)


def do_breadth(_args):
    """全市场涨跌家数。

    主源走新浪 Market_Center（2026-11-23 实测未限流，56 页拉完 5580 只），
    备源走东财 push2（会被限流，仅在主源挂了时试一次）。
    逐页落盘，断了能续；拿不满总数只报 partial，绝不用部分数据冒充全市场。
    """
    day = datetime.now().strftime("%Y%m%d")
    page_dir = CACHE_DIR / "breadth-pages" / day

    rows, page, fetched, from_cache = [], 1, 0, 0
    while True:
        pf = page_dir / f"p{page}.json"
        page_rows = None
        if pf.is_file() and (time.time() - pf.stat().st_mtime) < PAGE_TTL:
            try:
                page_rows = json.loads(pf.read_text(encoding="utf-8"))
                from_cache += 1
            except Exception:  # noqa: BLE001
                page_rows = None
        if page_rows is None:
            try:
                page_rows = _sina_page(page)
            except Exception as exc:  # noqa: BLE001
                fail("breadth", "partial",
                     f"第 {page} 页失败（已拿 {len(rows)} 行，缓存已存，重跑会续）："
                     f"{type(exc).__name__}: {exc}")
            if page_rows:
                try:
                    pf.parent.mkdir(parents=True, exist_ok=True)
                    pf.write_text(json.dumps(page_rows, ensure_ascii=False), encoding="utf-8")
                except Exception:  # noqa: BLE001
                    pass
                fetched += 1
        if not page_rows:
            break
        rows.extend(page_rows)
        page += 1
        if page > 70:
            break

    pcts = []
    for r in rows:
        v = r.get("changepercent")
        try:
            pcts.append(float(v))
        except (TypeError, ValueError):
            continue
    if not pcts:
        fail("breadth", "empty", f"拿到 {len(rows)} 行但没有涨跌幅")
    if len(pcts) < 4000:
        fail("breadth", "partial",
             f"只拿到 {len(pcts)} 只（远少于全市场约 5580），不当作全市场；缓存已存，重跑会续")

    up = sum(1 for x in pcts if x > 0)
    down = sum(1 for x in pcts if x < 0)
    flat = sum(1 for x in pcts if x == 0)
    s = sorted(pcts)
    emit({"ok": True, "what": "breadth", "as_of": now_iso(), "source": "sina",
          "data": {"total": len(pcts), "up": up, "down": down, "flat": flat,
                   "limit_up_approx": sum(1 for x in pcts if x >= 9.8),
                   "limit_down_approx": sum(1 for x in pcts if x <= -9.8),
                   "median_pct": round(s[len(s) // 2], 2),
                   "pages_fetched": fetched, "pages_from_cache": from_cache,
                   "note": "涨停/跌停为 ≥9.8%/≤-9.8% 近似，精确数以 zhangting 为准"}})


# ---------------------------------------------------------------- zhangting
def do_zhangting(_args):
    day = datetime.now().strftime("%Y%m%d")
    url = "https://push2ex.eastmoney.com/getTopicZTPool"
    p = {"ut": "7eea3edcaed734bea9cbfc24409ed989", "dpt": "wz.ztzt",
         "Pageindex": 0, "pagesize": 60, "sort": "fbt:asc", "date": day}
    try:
        j = get_json(url, p)
    except Exception as exc:  # noqa: BLE001
        fail("zhangting", "fetch_failed", f"{type(exc).__name__}: {exc}")
    d = j.get("data")
    if d is None:
        emit({"ok": True, "what": "zhangting", "as_of": now_iso(), "source": SOURCE,
              "data": {"date": day, "count": 0, "top": [],
                       "note": "东财返回 data=null，可能是非交易日或当日无涨停"}})
        return
    pool = d.get("pool") or []
    items = [{"code": str(x.get("c", "")), "name": str(x.get("n", "")),
              "pct": x.get("zdp"), "lianban": x.get("lbc"),
              "industry": str(x.get("hybk", ""))} for x in pool[:40]]
    emit({"ok": True, "what": "zhangting", "as_of": now_iso(), "source": SOURCE,
          "data": {"date": day, "count": len(pool), "top": items}})


# ---------------------------------------------------------------- industry
def _limit_pool(kind: str, day: str):
    """涨停/跌停池。push2ex 域名，2026-11-23 实测未被限流。"""
    endpoints = {"up": ("getTopicZTPool", "fbt:asc"), "down": ("getTopicDTPool", "fund:asc")}
    endpoint, order = endpoints[kind]
    p = {"ut": "7eea3edcaed734bea9cbfc24409ed989", "dpt": "wz.ztzt",
         "Pageindex": 0, "pagesize": 300, "sort": order, "date": day}
    j = get_json(f"https://push2ex.eastmoney.com/{endpoint}", p)
    data = j.get("data") or {}
    return data.get("pool") or []


def do_industry(_args):
    """板块强弱：用涨停/跌停池按行业聚合。

    为什么不直接取板块涨跌幅：东财 push2（板块行情）现在按 IP 限流，
    而 push2ex（涨停/跌停池）不受影响。行业聚合回答的是同一个问题：
    「今天哪些行业在扛、哪些在杀」。字段名标明来源，不含糊。
    """
    day = datetime.now().strftime("%Y%m%d")
    try:
        up_pool = _limit_pool("up", day)
        down_pool = _limit_pool("down", day)
    except Exception as exc:  # noqa: BLE001
        fail("industry", "fetch_failed", f"{type(exc).__name__}: {exc}")

    def agg(pool):
        d = {}
        for x in pool:
            hy = str(x.get("hybk") or "未分类").strip() or "未分类"
            d[hy] = d.get(hy, 0) + 1
        return sorted(({"name": k, "count": v} for k, v in d.items()),
                      key=lambda r: r["count"], reverse=True)

    up = agg(up_pool)
    down = agg(down_pool)
    emit({"ok": True, "what": "industry", "as_of": now_iso(), "source": "eastmoney_push2ex",
          "data": {"basis": "limit_pool_by_industry",
                   "note": "按涨停/跌停池里的行业字段聚合，不是板块涨跌幅",
                   "limit_up_total": len(up_pool), "limit_down_total": len(down_pool),
                   "up_industries": up[:10], "down_industries": down[:10]}})


# ---------------------------------------------------------------- kline
def do_kline(args):
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    out = {}
    for raw in args.codes:
        code = norm_code(raw)
        p = {"secid": secid(code), "ut": UT, "klt": 101, "fqt": 1,
             "fields1": "f1,f2,f3,f4,f5,f6",
             "fields2": "f51,f52,f53,f54,f55,f56,f57",
             "beg": 0, "end": 20500101, "lmt": args.days}
        try:
            j = get_json(url, p)
        except Exception as exc:  # noqa: BLE001
            out[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
            continue
        d = j.get("data")
        if not d or not d.get("klines"):
            out[code] = {"status": "empty"}
            continue
        bars = []
        for line in d["klines"]:
            f = line.split(",")
            if len(f) < 6:
                continue
            bars.append({"d": f[0], "o": float(f[1]), "c": float(f[2]),
                         "h": float(f[3]), "l": float(f[4]), "v": float(f[5])})
        bars = bars[-args.days:]
        out[code] = {"status": "ok", "name": d.get("name"), "rows": len(bars), "bars": bars}
        time.sleep(0.1)
    emit({"ok": True, "what": "kline", "as_of": now_iso(), "source": SOURCE, "data": out})


# ---------------------------------------------------------------- intraday
def do_intraday(args):
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    klt = {1: 1, 5: 5, 15: 15, 30: 30, 60: 60}.get(int(args.scale), 5)
    out = {}
    for raw in args.codes:
        code = norm_code(raw)
        p = {"secid": secid(code), "ut": UT, "klt": klt, "fqt": 1,
             "fields1": "f1,f2,f3,f4,f5,f6",
             "fields2": "f51,f52,f53,f54,f55,f56,f57",
             "beg": 0, "end": 20500101, "lmt": args.bars}
        try:
            j = get_json(url, p)
        except Exception as exc:  # noqa: BLE001
            out[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
            continue
        d = j.get("data")
        if not d or not d.get("klines"):
            out[code] = {"status": "empty"}
            continue
        bars = []
        for line in d["klines"]:
            f = line.split(",")
            if len(f) < 6:
                continue
            bars.append({"t": f[0], "o": float(f[1]), "c": float(f[2]),
                         "h": float(f[3]), "l": float(f[4]), "v": float(f[5])})
        bars = bars[-args.bars:]
        out[code] = {"status": "ok", "name": d.get("name"), "rows": len(bars),
                     "scale": klt, "bars": bars}
        time.sleep(0.1)
    emit({"ok": True, "what": "intraday", "as_of": now_iso(), "source": SOURCE, "data": out})


# ---------------------------------------------------------------- 公告
def do_disclosures(args):
    """个股公告。走 np-anotice-stock.eastmoney.com（和 push2 不是同一族，不被那波限流影响）。"""
    url = "https://np-anotice-stock.eastmoney.com/api/security/ann"
    out = {}
    for raw in args.codes:
        code = norm_code(raw)
        p = {"sr": -1, "page_size": args.limit, "page_index": 1,
             "ann_type": "A", "client_source": "web", "stock_list": code}
        try:
            j = get_json(url, p)
        except Exception as exc:  # noqa: BLE001
            out[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
            continue
        d = j.get("data") or {}
        lst = d.get("list") or []
        if not lst:
            out[code] = {"status": "empty"}
            continue
        items = []
        for x in lst[: args.limit]:
            col = x.get("art_code") or ""
            items.append({"title": str(x.get("title") or "")[:120],
                          "date": str(x.get("notice_date") or "")[:10],
                          "type": (x.get("columns") or [{}])[0].get("column_name") if x.get("columns") else None,
                          "url": f"https://data.eastmoney.com/notices/detail/{code}/{col}.html" if col else None})
        out[code] = {"status": "ok", "count": len(lst), "items": items}
        time.sleep(0.3)
    emit({"ok": True, "what": "disclosures", "as_of": now_iso(), "source": SOURCE, "data": out})


# ---------------------------------------------------------------- 新闻
def do_news(args):
    """个股新闻/舆情。走 search-api-web.eastmoney.com（JSONP）。"""
    url = "https://search-api-web.eastmoney.com/search/jsonp"
    out = {}
    for raw in args.codes:
        code = norm_code(raw)
        inner = {"uid": "", "keyword": code, "type": ["cmsArticleWebOld"],
                 "client": "web", "clientType": "web", "clientVersion": "curr",
                 "param": {"cmsArticleWebOld": {"searchScope": "default", "sort": "default",
                                                "pageIndex": 1, "pageSize": args.limit,
                                                "preTag": "<em>", "postTag": "</em>"}}}
        p = {"cb": "jQuery", "param": json.dumps(inner, ensure_ascii=False)}
        try:
            s = session()
            _throttle()
            r = s.get(url, params=p, timeout=20)
            r.raise_for_status()
            txt = r.text
            i, j2 = txt.find("("), txt.rfind(")")
            payload = txt[i + 1:j2] if i >= 0 and j2 > i else txt
            d = json.loads(payload)
        except Exception as exc:  # noqa: BLE001
            out[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
            continue
        res = ((d.get("result") or {}).get("cmsArticleWebOld")) or []
        if not res:
            out[code] = {"status": "empty"}
            continue
        items = []
        for x in res[: args.limit]:
            title = str(x.get("title") or "").replace("<em>", "").replace("</em>", "")
            items.append({"title": title[:120], "date": str(x.get("date") or "")[:16],
                          "url": x.get("url")})
        out[code] = {"status": "ok", "count": len(res), "items": items}
        time.sleep(0.3)
    emit({"ok": True, "what": "news", "as_of": now_iso(), "source": SOURCE, "data": out})


# ---------------------------------------------------------------- 技术指标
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
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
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
    return {"dif": round(dif[-1], 3), "dea": round(dea[-1], 3),
            "hist": round(hist[-1], 3),
            "cross": "golden" if dif[-1] > dea[-1] else "dead"}


def do_technical(args):
    """技术指标：日线算中长期，5 分钟算盘中。

    注意「实时」的边界：
      - 日线指标用当日收盘（或盘中最后一根未走完的日线），盘中会变
      - 5 分钟指标最后一根是「正在走的那根」，收线前后会跳
      - 数据源是东财分钟线（约秒级到十秒级延迟），不是逐笔
    """
    out = {}
    daily, e1 = None, None
    if args.codes:
        try:
            day_url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            for raw in args.codes:
                code = norm_code(raw)
                p = {"secid": secid(code), "ut": UT, "klt": 101, "fqt": 1,
                     "fields1": "f1,f2,f3,f4,f5,f6",
                     "fields2": "f51,f52,f53,f54,f55,f56,f57",
                     "beg": 0, "end": 20500101, "lmt": 120}
                try:
                    j = get_json(day_url, p)
                except Exception as exc:  # noqa: BLE001
                    out[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
                    continue
                d = j.get("data") or {}
                rows = [ln.split(",") for ln in (d.get("klines") or []) if ln.count(",") >= 5]
                if len(rows) < 30:
                    out[code] = {"status": "empty", "rows": len(rows)}
                    continue
                closes = [float(r[2]) for r in rows]
                highs = [float(r[3]) for r in rows]
                lows = [float(r[4]) for r in rows]
                vols = [float(r[5]) for r in rows]
                last = closes[-1]
                digits = 3 if code.startswith(("5", "15", "16")) else 2
                ma = {f"ma{n}": round(sum(closes[-n:]) / n, digits)
                      for n in (5, 10, 20, 60) if len(closes) >= n}
                vol_ma5 = sum(vols[-6:-1]) / 5 if len(vols) >= 6 else None
                out[code] = {
                    "status": "ok",
                    "name": d.get("name"),
                    "bars": len(rows),
                    "last_bar": rows[-1][0],
                    "close": last,
                    "ma": ma,
                    "above_ma": {k: (last > v) for k, v in ma.items()},
                    "rsi14": _rsi(closes),
                    "macd": _macd(closes),
                    "hi20": round(max(highs[-20:]), digits),
                    "lo20": round(min(lows[-20:]), digits),
                    "dist_hi20_pct": round((last / max(highs[-20:]) - 1) * 100, 2),
                    "volume_ratio_vs_ma5": round(vols[-1] / vol_ma5, 2) if vol_ma5 else None,
                    "amplitude_pct": round((highs[-1] - lows[-1]) / closes[-2] * 100, 2) if len(closes) > 1 else None,
                }
                time.sleep(0.25)
        except Exception as exc:  # noqa: BLE001
            e1 = f"{type(exc).__name__}: {exc}"

    # 盘中：5 分钟最近 24 根，给出方向判读
    intraday = {}
    if args.codes:
        url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
        for raw in args.codes:
            code = norm_code(raw)
            p = {"secid": secid(code), "ut": UT, "klt": 5, "fqt": 1,
                 "fields1": "f1,f2,f3,f4,f5,f6",
                 "fields2": "f51,f52,f53,f54,f55,f56,f57",
                 "beg": 0, "end": 20500101, "lmt": 60}
            try:
                j = get_json(url, p)
            except Exception as exc:  # noqa: BLE001
                intraday[code] = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
                continue
            d = j.get("data") or {}
            rows = [ln.split(",") for ln in (d.get("klines") or []) if ln.count(",") >= 5]
            if not rows:
                intraday[code] = {"status": "empty"}
                continue
            bars = [{"t": r[0], "c": float(r[2]), "h": float(r[3]), "l": float(r[4]),
                     "v": float(r[5])} for r in rows]
            tail = bars[-12:]
            digits = 3 if code.startswith(("5", "15", "16")) else 2
            up = sum(1 for i in range(1, len(tail)) if tail[i]["c"] >= tail[i - 1]["c"])
            intraday[code] = {
                "status": "ok",
                "last_bar": bars[-1]["t"],
                "last_close": bars[-1]["c"],
                "bars_in_scope": len(bars),
                "last_12_up_bars": up,
                "last_12_bars": len(tail) - 1,
                "recent_high": round(max(b["h"] for b in tail), digits),
                "recent_low": round(min(b["l"] for b in tail), digits),
            }
            time.sleep(0.25)

    if e1:
        fail("technical", "fetch_failed", e1)
    emit({"ok": True, "what": "technical", "as_of": now_iso(),
          "source": "eastmoney", "data": {"daily": out, "intraday_5min": intraday}})


ACTIONS = {
    "technical": do_technical,
    "disclosures": do_disclosures,
    "news": do_news,
    "breadth": do_breadth,
    "zhangting": do_zhangting,
    "industry": do_industry,
    "kline": do_kline,
    "intraday": do_intraday,
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--what", required=True, choices=sorted(ACTIONS))
    p.add_argument("--codes", default="")
    p.add_argument("--days", type=int, default=60)
    p.add_argument("--scale", type=int, default=5)
    p.add_argument("--bars", type=int, default=120)
    p.add_argument("--limit", type=int, default=10)
    args = p.parse_args()
    args.codes = [c.strip() for c in (args.codes or "").replace("；", ",").split(",") if c.strip()]

    # 缓存键：同一天的全市场快照只拉一次
    day = datetime.now().strftime("%Y%m%d")
    if args.what in ("breadth", "zhangting", "industry"):
        key = day
    else:
        key = day + "-" + "_".join(args.codes) + f"-{args.days}-{args.scale}-{args.bars}"
    _CTX.key = key
    cached = cache_get(args.what, key)
    if cached is not None:
        cached["cached"] = True
        emit(cached)
        return

    started = time.monotonic()
    try:
        ACTIONS[args.what](args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        fail(args.what, "unexpected", f"{type(exc).__name__}: {exc}")
    finally:
        sys.stderr.write(f"[dsa_data] {args.what} {time.monotonic()-started:.1f}s\n")


if __name__ == "__main__":
    main()
