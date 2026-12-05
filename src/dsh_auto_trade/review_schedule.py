"""Durable review time keys using the same exchange clock as the trading gates."""

from datetime import datetime, time, timedelta

from . import schedule

MIDDAY = (12, 0)
CLOSE = (22, 0)
KIND_MIDDAY = "midday"
KIND_CLOSE = "close"
KIND_WEEKLY = "weekly"
GRACE_SECONDS = {KIND_MIDDAY: 1800, KIND_CLOSE: 5400, KIND_WEEKLY: 7200}


def _slots(day):
    if day.weekday() == 6:
        choices = ((KIND_WEEKLY, CLOSE),)
    elif schedule.is_trading_day(datetime.combine(day, time(), schedule.EXCHANGE).timestamp()):
        choices = ((KIND_MIDDAY, MIDDAY), (KIND_CLOSE, CLOSE))
    else:
        choices = ()
    return tuple(
        (kind, int(datetime.combine(day, time(*clock), schedule.EXCHANGE).timestamp()))
        for kind, clock in choices
    )


def _slot(kind, when):
    stamp = schedule.local_time(when)
    return {"key": "review-" + stamp.strftime("%Y%m%d-%H%M-") + kind,
            "kind": kind, "due_at": when, "expires_at": when + GRACE_SECONDS[kind]}


def kind_for(now):
    """Return the exact clock-minute kind for legacy read-only callers."""
    for kind, when in _slots(schedule.local_time(now).date()):
        if when <= now < when + 60:
            return kind
    return None


def due_slot(now):
    """A process that briefly misses the minute can resume the same slot."""
    for kind, when in _slots(schedule.local_time(now).date()):
        if when <= now < when + GRACE_SECONDS[kind]:
            return _slot(kind, when)
    return None


def next_slot(now):
    day = schedule.local_time(now).date()
    for offset in range(9):
        for kind, when in _slots(day + timedelta(days=offset)):
            if when > now:
                return {"in_seconds": int(when - now), "kind": kind,
                        "at": schedule.local_time(when).strftime("%Y-%m-%d %H:%M")}
    return {"in_seconds": None, "kind": None, "at": None}


def due(now, *, last_run=None, kind=None):
    slot = due_slot(now)
    if slot is None:
        return {"due": False, "reason": "no_slot"}
    current = slot["kind"]
    if kind is not None and current != kind:
        return {"due": False, "reason": "other_slot", "kind": current}
    if isinstance(last_run, (int, float)) and last_run >= slot["due_at"] - 60:
        return {"due": False, "reason": "already_ran", "kind": current}
    return {"due": True, "kind": current}
