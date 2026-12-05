"""Fundamentals: latest reported key figures per stock.

AKShare's abstract endpoint returns one row per indicator with the reporting
periods as columns. We keep a small, explicit set and never invent a value: a
missing indicator stays None and the period is reported alongside.
"""

KEYWORDS = (
    ("revenue", "营业总收入"),
    ("net_profit", "净利润"),
    ("eps", "每股收益"),
    ("roe", "净资产收益率"),
    ("debt_ratio", "资产负债率"),
    ("gross_margin", "销售毛利率"),
    ("net_margin", "销售净利率"),
)


def _fetch_abstract(code):
    import akshare as ak
    return ak.stock_financial_abstract(symbol=str(code))


def _to_number(text):
    try:
        value = float(str(text).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    return value if value == value else None


def parse(df, *, periods=1):
    """Return {"period": ..., "values": {...}} from the abstract dataframe."""
    rows = df.to_dict("records")
    if not rows:
        return {"period": None, "values": {}}
    columns = [c for c in df.columns if str(c).isdigit() and len(str(c)) == 8]
    columns.sort(reverse=True)
    if not columns:
        return {"period": None, "values": {}}
    latest = columns[:periods]
    values = {}
    for key, needle in KEYWORDS:
        for row in rows:
            indicator = str(row.get("指标") or "")
            if needle in indicator:
                values[key] = {
                    "indicator": indicator[:40],
                    "series": [{"period": p, "value": _to_number(row.get(p))} for p in latest],
                }
                break
    return {"period": latest[0], "values": values}


def fetch(code):
    """Fetch and parse; raises ValueError('fundamentals_unavailable') on failure."""
    try:
        df = _fetch_abstract(code)
    except Exception as exc:
        raise ValueError("fundamentals_unavailable:" + type(exc).__name__)
    parsed = parse(df)
    if not parsed["period"] or not parsed["values"]:
        raise ValueError("fundamentals_empty")
    return parsed


def summary_line(parsed):
    """One short, factual line for prompts; says so when a figure is missing."""
    values = (parsed or {}).get("values") or {}
    parts = []
    for key, label in (("revenue", "营收"), ("net_profit", "净利"), ("roe", "ROE"), ("debt_ratio", "负债率")):
        entry = values.get(key) or {}
        series = entry.get("series") or []
        value = series[0].get("value") if series else None
        parts.append("%s %s" % (label, "—" if value is None else round(value, 2)))
    return "%s：%s" % ((parsed or {}).get("period") or "未知期", "，".join(parts))
