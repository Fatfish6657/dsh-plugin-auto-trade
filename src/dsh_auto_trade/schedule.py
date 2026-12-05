"""Trading-session clock for the pinned mainland exchange calendar."""

from datetime import datetime, time, timedelta, timezone
import json
from pathlib import Path

from . import runtime_dir

EXCHANGE = timezone(timedelta(hours=8))
OPEN_AM = 9 * 60 + 30
CLOSE_AM = 11 * 60 + 30
OPEN_PM = 13 * 60
CLOSE_PM = 14 * 60 + 57
DEFAULT_MIN_INTERVAL = 900
# SSE 2026 holiday notice. Additional years can be added in runtime/exchange-calendar.json.
CLOSED_2026 = {
    (1, 1), (1, 2),
    (2, 16), (2, 17), (2, 18), (2, 19), (2, 20), (2, 23),
    (4, 6), (5, 1), (5, 4), (5, 5), (6, 19), (9, 25),
    (10, 1), (10, 2), (10, 5), (10, 6), (10, 7),
}


def _holiday_map(runtime=None):
    table = {2026: set(CLOSED_2026)}
    cal_file = (Path(runtime) if runtime is not None else runtime_dir()) / "exchange-calendar.json"
    try:
        raw = json.loads(cal_file.read_text(encoding="utf-8-sig"))
        for y_str, items in (raw.get("year_holidays") or {}).items():
            y = int(y_str)
            days = set()
            for item in items or ():
                if isinstance(item, str) and "-" in item:
                    m, d = item.split("-", 1)
                    days.add((int(m), int(d)))
            table[y] = days
        for item in raw.get("holidays") or ():
            if isinstance(item, str) and len(item) == 10 and item[4] == "-" and item[7] == "-":
                y, m, d = int(item[:4]), int(item[5:7]), int(item[8:10])
                table.setdefault(y, set()).add((m, d))
    except (OSError, ValueError, TypeError):
        pass
    return table


def load_holidays(runtime=None):
    """Return sorted ISO date strings (YYYY-MM-DD) for all configured exchange holidays."""
    table = _holiday_map(runtime)
    out = []
    for y in sorted(table):
        for m, d in sorted(table[y]):
            out.append(f"{y:04d}-{m:02d}-{d:02d}")
    return out


def local_time(now):
    return datetime.fromtimestamp(now, EXCHANGE)


def day_start(now):
    return local_time(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _minute_of_day(now):
    local = local_time(now)
    return local.hour * 60 + local.minute


def is_trading_day(now):
    local = local_time(now)
    holidays = _holiday_map()
    if local.year not in holidays:
        return False
    return local.weekday() < 5 and (local.month, local.day) not in holidays[local.year]


def is_open(now):
    if not is_trading_day(now):
        return False
    minute = _minute_of_day(now)
    return OPEN_AM <= minute < CLOSE_AM or OPEN_PM <= minute < CLOSE_PM


def next_open(now):
    """Seconds to the next confirmed calendar opening, or None outside coverage."""
    if is_open(now):
        return 0
    local = local_time(now)
    holidays = _holiday_map()
    max_year = max(holidays)
    if local.year not in holidays:
        return None
    day = local.date()
    while day.year <= max_year:
        for hour, minute in ((9, 30), (13, 0)):
            candidate = datetime.combine(day, time(hour, minute), EXCHANGE).timestamp()
            if candidate > now and is_trading_day(candidate):
                return int(candidate - now)
        day += timedelta(days=1)
    return None


def seconds_to_close(now):
    if not is_open(now):
        return 0
    local = local_time(now)
    end = CLOSE_AM if _minute_of_day(now) < CLOSE_AM else CLOSE_PM
    return int(local.replace(hour=end // 60, minute=end % 60, second=0, microsecond=0).timestamp() - now)


def plan(now, *, enabled, last_wakeup=None, min_interval=DEFAULT_MIN_INTERVAL,
         require_owner_intent=True, owner_intent=False):
    if not enabled:
        return {"wake": False, "reason": "disabled", "in_seconds": None}
    if require_owner_intent and not owner_intent:
        return {"wake": False, "reason": "no_owner_intent", "in_seconds": None}
    if not is_trading_day(now):
        reason = "calendar_unavailable" if local_time(now).year != 2026 else "not_a_trading_day"
        return {"wake": False, "reason": reason, "in_seconds": next_open(now)}
    if not is_open(now):
        reason = "before_session" if _minute_of_day(now) < OPEN_AM - 5 else "between_sessions"
        return {"wake": False, "reason": reason, "in_seconds": next_open(now)}
    if last_wakeup is not None and now - last_wakeup < min_interval:
        return {"wake": False, "reason": "interval_not_elapsed", "in_seconds": None}
    return {"wake": True, "reason": "market_open", "in_seconds": 0}
