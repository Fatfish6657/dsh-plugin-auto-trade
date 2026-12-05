"""Industry board review: strength ranking with provider fallback and cache.

Sina is tried first because Eastmoney's push2 endpoints throttle this host.
Rows are normalised to {name, change_pct, leader, leader_pct} and never guessed.
"""

import json
import time
from pathlib import Path

CACHE_TTL_SECONDS = 3600
INDUSTRY = "\u884c\u4e1a"
CONCEPT = "\u6982\u5ff5"


def _sina(indicator=INDUSTRY):
    import akshare as ak
    df = ak.stock_sector_spot(indicator=indicator)
    rows = []
    for row in df.to_dict("records"):
        rows.append({
            "name": str(row.get("板块") or row.get("label") or ""),
            "change_pct": _num(row.get("涨跌幅") or row.get("changepercent")),
            "leader": str(row.get("领涨股票") or row.get("symbol") or ""),
            "leader_pct": _num(row.get("领涨股票-涨跌幅") or row.get("changepercent")),
        })
    return rows


def _eastmoney(indicator=INDUSTRY):
    import akshare as ak
    df = (ak.stock_board_concept_name_em() if indicator == CONCEPT
          else ak.stock_board_industry_name_em())
    rows = []
    for row in df.to_dict("records"):
        rows.append({
            "name": str(row.get("板块名称") or ""),
            "change_pct": _num(row.get("涨跌幅")),
            "leader": str(row.get("领涨股票") or ""),
            "leader_pct": _num(row.get("领涨股票-涨跌幅")),
        })
    return rows


PROVIDERS = (("sina", _sina), ("eastmoney", _eastmoney))


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def clean(rows):
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        out.append({"name": name, "change_pct": _num(row.get("change_pct")),
                    "leader": str(row.get("leader") or "").strip(),
                    "leader_pct": _num(row.get("leader_pct"))})
    return out


def rank(rows, *, limit=8):
    """Split into strongest / weakest by change_pct; rows without a number are dropped."""
    usable = [row for row in rows or [] if isinstance(row.get("change_pct"), (int, float))]
    usable.sort(key=lambda row: row["change_pct"], reverse=True)
    return {"strong": usable[:limit], "weak": usable[-limit:][::-1]}


def overview(rows):
    values = [row["change_pct"] for row in rows or []
              if isinstance(row.get("change_pct"), (int, float))]
    if not values:
        return {"boards": 0, "up": 0, "down": 0, "avg": None}
    return {"boards": len(values),
            "up": sum(1 for v in values if v > 0),
            "down": sum(1 for v in values if v < 0),
            "avg": round(sum(values) / len(values), 2)}


class SectorBoard:
    def __init__(self, cache_dir, *, board=INDUSTRY, clock=time.time, providers=PROVIDERS):
        self.board = board
        self.cache_dir = Path(cache_dir)
        self.clock = clock
        self.providers = providers
        self.last_provider = None

    def _path(self):
        return self.cache_dir / ("boards-%s.json" % ("concept" if self.board == CONCEPT else "industry"))

    def _cached(self):
        try:
            value = json.loads(self._path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(value, dict) or not isinstance(value.get("rows"), list):
            return None
        if self.clock() - float(value.get("at") or 0) > CACHE_TTL_SECONDS:
            return None
        return value["rows"]

    def rows(self, *, refresh=False):
        if not refresh:
            cached = self._cached()
            if cached:
                self.last_provider = "cache"
                return cached
        errors = []
        for name, fetch in self.providers:
            try:
                value = clean(fetch(self.board))
            except Exception as exc:
                errors.append("%s:%s" % (name, type(exc).__name__))
                continue
            if value:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                self._path().write_text(json.dumps(
                    {"at": self.clock(), "provider": name, "rows": value},
                    ensure_ascii=False), encoding="utf-8")
                self.last_provider = name
                return value
            errors.append("%s:empty" % name)
        raise ValueError("sector_data_unavailable:" + ",".join(errors))

    def review(self, *, limit=8, refresh=False):
        rows = self.rows(refresh=refresh)
        return {"provider": self.last_provider, "overview": overview(rows),
                **rank(rows, limit=limit)}


def _ths_concepts():
    import akshare as ak
    df = ak.stock_board_concept_summary_ths()
    rows = []
    for row in df.to_dict("records"):
        rows.append({"name": str(row.get("概念名称") or ""),
                     "driver": str(row.get("驱动事件") or "")[:80],
                     "leader": str(row.get("龙头股") or ""),
                     "members": row.get("成分股数量")})
    return rows


def concept_catalysts(limit=15):
    """Concept names with their driver and leader. No strength numbers here:
    per-concept change requires the Eastmoney board API, which throttles."""
    try:
        rows = [row for row in _ths_concepts() if row.get("name")]
    except Exception as exc:
        raise ValueError("concept_data_unavailable:" + type(exc).__name__)
    return rows[:limit]
