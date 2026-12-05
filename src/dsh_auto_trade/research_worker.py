"""Run scheduled owner simulation research outside the conversation dispatch loop."""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Thread
import time

from . import research, review_schedule, schedule
from .execution import DEFAULT_MANDATE, KILL_SWITCH
from .feed import Feed
from .guardrails import check_stock_code
from .portfolio import competition_context, configured_strategy

SHADOW_POLICY_FILE = "shadow-policy.local.json"
POLICY_FILE = "research-policy.local.json"
DB_NAME = "research.sqlite3"
COLLECTION_TIMEOUT = 75
INTERVAL = 300
WATCH_PM_END = 15 * 60
MAX_UNIVERSE = 24
MAX_COLLECTOR_BYTES = 262144
SCHEMA = """
CREATE TABLE IF NOT EXISTS research_slots (
  account TEXT NOT NULL, slot TEXT NOT NULL, kind TEXT NOT NULL,
  due_at INTEGER NOT NULL, state TEXT NOT NULL, evidence TEXT, analysis TEXT,
  PRIMARY KEY(account, slot)
)
"""


def stopped(live):
    return (live / "STOP").exists() or (live / "trade" / KILL_SWITCH).exists()


def approved(live):
    runtime = live / "trade"
    policy = research._read_local(runtime / POLICY_FILE)
    if policy.get("enabled") is not True or policy.get("approved_weights_sha256") != research.WEIGHT_REVIEW_HASH:
        return None
    shadow = research._read_local(runtime / SHADOW_POLICY_FILE)
    mandate = research._read_local(runtime / DEFAULT_MANDATE)
    try:
        strategy = configured_strategy(shadow, mandate)
        if policy.get("account") != mandate["account"] or mandate.get("enabled") is not True:
            return None
        competition = competition_context(shadow)
        not_before = policy.get("not_before", 0)
        if type(not_before) is not int or not_before < 0:
            return None
        values = policy.get("universe", shadow.get("universe"))
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_UNIVERSE:
            return None
        symbols = tuple(sorted({check_stock_code(code) for code in values}))
        if len(symbols) != len(values):
            return None
    except (ValueError, KeyError):
        return None
    return policy["account"], strategy, symbols, not_before, competition


def slot_at(now):
    slot = review_schedule.due_slot(now)
    if slot or not schedule.is_trading_day(now):
        return slot
    due = int(now) // INTERVAL * INTERVAL
    local = schedule.local_time(due)
    minute = local.hour * 60 + local.minute
    if not (schedule.OPEN_AM < minute <= schedule.CLOSE_AM or schedule.OPEN_PM < minute <= WATCH_PM_END):
        return None
    return {"key": "watch-" + str(due), "kind": "watch", "due_at": due, "expires_at": due + INTERVAL}


def _intraday_view(row, now, market_open):
    if row.get("status") != "observed":
        return {"status": "intraday_unavailable"}
    try:
        sample = datetime.fromisoformat(row["as_of"])
        if sample.tzinfo is None:
            sample = sample.replace(tzinfo=schedule.EXCHANGE)
        age = now - sample.timestamp()
    except (ValueError, TypeError, KeyError):
        return {"status": "intraday_unavailable"}
    freshness = "current" if 0 <= age < 3 * INTERVAL else "stale"
    return {**row, "freshness": freshness if market_open else "historical"}


def latest_watch(live, *, now=None):
    """Return the configured account's last watch sample without fetching or mutating data."""
    live = Path(live)
    now = time.time() if now is None else now
    market_open = schedule.is_open(now)
    result = {"status": "watch_not_configured", "market_open": market_open, "watchlist": []}
    config = approved(live)
    if config is None:
        return result
    account, _, codes, not_before, _ = config
    items = [{"code": code, "daily_status": "unavailable", "intraday": {"status": "intraday_unavailable"}}
             for code in codes]
    result.update(status="awaiting_data", watchlist=items)
    trade = live / "trade"
    path = trade / DB_NAME
    if not path.is_file():
        return result
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            row = db.execute(
                "SELECT slot,due_at,state,evidence FROM research_slots WHERE account=? AND kind='watch' "
                "AND due_at>=? AND due_at<=? AND state<>'claimed' ORDER BY due_at DESC LIMIT 1",
                (account, not_before, now),
            ).fetchone()
        if row is None:
            return result
        slot, due, state, payload = row
        evidence = json.loads(payload) if payload else {}
        if not isinstance(evidence, dict) or not isinstance(evidence.get("groups", {}), dict):
            raise ValueError("watch_evidence_invalid")
        if not all(isinstance(rows, list) for rows in (evidence.get("groups", {}).get("technical", []),
                                                      evidence.get("intraday_5min", []),
                                                      evidence.get("order_book", []))):
            raise ValueError("watch_evidence_invalid")
    except (OSError, ValueError, sqlite3.Error):
        result["status"] = "watch_ledger_unavailable"
        return result
    result.update(slot=slot, sampled_at=evidence.get("at") or schedule.local_time(due).isoformat(),
                  slot_state=state, coverage_total=evidence.get("coverage_total"))
    if state != "watch_collected" or evidence.get("error"):
        result["status"] = "sample_unavailable"
        return result
    result["status"] = "historical" if not market_open else "current" if now - due < 2 * INTERVAL else "stale"
    groups = evidence.get("groups", {})
    daily = {row["code"]: row for row in groups.get("technical", [])
             if isinstance(row, dict) and row.get("code") in codes}
    intraday = {row["code"]: row for row in evidence.get("intraday_5min", [])
                if isinstance(row, dict) and row.get("code") in codes}
    books = {row["code"]: row for row in evidence.get("order_book", [])
             if isinstance(row, dict) and row.get("code") in codes}
    through = research.last_complete_day(now)
    feed = Feed(trade / "market-cache")
    for item in items:
        code = item["code"]
        observed = daily.get(code, {})
        date = observed.get("as_of")
        status = observed.get("status", "unavailable")
        if status == "ok" and date != through:
            status = "stale_or_short"
        closes = observed.get("closes")
        if not isinstance(closes, list):
            closes = feed.cached_closes(code, through=date) if isinstance(date, str) else []
        item.update(technical=observed.get("indicators") or {}, closes=closes,
                    daily_status=status, daily_as_of=date, daily_source=observed.get("source"),
                    intraday=_intraday_view(intraday.get(code, {}), now, market_open),
                    order_book=books.get(code, {"status": "order_book_unavailable"}))
    return result


def collect_child(runtime, symbols, *, kind, now):
    args = [sys.executable, "-B", "-X", "utf8", "-m", "dsh_auto_trade.cli", "_collect",
            "--runtime", str(runtime), "--kind", kind, "--at", str(int(now)),
            "--symbols", *symbols]
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    detail = "collector_unavailable"
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=COLLECTION_TIMEOUT, check=False, **options)
        raw = result.stdout or b""
        if result.returncode != 0:
            detail = f"collector_rc_{result.returncode}"
            raise ValueError(detail)
        if not raw:
            detail = "collector_empty_stdout"
            raise ValueError(detail)
        if len(raw) > MAX_COLLECTOR_BYTES:
            detail = f"collector_too_large_{len(raw)}"
            raise ValueError(detail)
        output = json.loads(raw.decode("utf-8"))
        if not isinstance(output, dict) or output.get("kind") != kind:
            detail = "collector_invalid_packet"
            raise ValueError(detail)
        return output
    except subprocess.TimeoutExpired:
        return {"kind": kind, "coverage_total": 0, "analysis_mode": "conditional",
                "groups": {}, "error": "collector_unavailable", "detail": f"collector_timeout_{COLLECTION_TIMEOUT}s"}
    except (OSError, ValueError):
        return {"kind": kind, "coverage_total": 0, "analysis_mode": "conditional",
                "groups": {}, "error": "collector_unavailable", "detail": detail}


def run_slot(live, slot, *, clock=time.time, collector=collect_child):
    live = Path(live)
    now = clock()
    config = approved(live)
    if config is None or stopped(live) or not slot["due_at"] <= now < slot["expires_at"]:
        return "blocked"
    account, strategy, symbols, not_before, competition = config
    if slot["due_at"] < not_before:
        return "before_activation"
    path = live / "trade" / DB_NAME
    with closing(sqlite3.connect(path, timeout=3)) as db:
        with db:
            db.execute(SCHEMA)
            claimed = db.execute(
                "INSERT OR IGNORE INTO research_slots(account,slot,kind,due_at,state) VALUES (?,?,?,?,'claimed')",
                (account, slot["key"], slot["kind"], slot["due_at"]),
            ).rowcount
        if not claimed:
            return "already_recorded"
        evidence = None
        try:
            evidence = collector(live / "trade", symbols, kind=slot["kind"], now=now)
            evidence["strategy"] = strategy
            if competition is not None:
                evidence["competition"] = competition
            if stopped(live) or approved(live) != config or clock() >= slot["expires_at"]:
                state = "held_after_collection"
            elif slot["kind"] == "watch":
                state = "watch_collected"
            else:
                state = "evidence_ready"
        except Exception:
            state = "research_failed_no_replay"
        with db:
            db.execute("UPDATE research_slots SET state=?, evidence=? WHERE account=? AND slot=?",
                       (state, json.dumps(evidence, ensure_ascii=False) if evidence is not None else None,
                        account, slot["key"]))
    return state


class Worker:
    """Collect in a child process and enqueue ready evidence on the owner route."""

    def __init__(self, live, *, clock=time.time):
        self.live, self.clock = Path(live), clock
        self.thread = None
        self.last_key = None
        self.forwarded_key = None
        self.state = None

    def tick(self):
        if self.thread and self.thread.is_alive():
            return self.state
        slot = slot_at(self.clock())
        if slot is None or slot["key"] == self.last_key or stopped(self.live):
            return self.state
        config = approved(self.live)
        if config is None or slot["due_at"] < config[3]:
            return self.state
        self.last_key = slot["key"]
        self.state = "research_claiming"

        def run():
            try:
                self.state = run_slot(self.live, slot, clock=self.clock)
            except Exception:
                self.state = "research_ledger_unavailable"

        self.thread = Thread(target=run, name="owner-trading-research", daemon=True)
        self.thread.start()
        return self.state

    def forward_to_owner(self, spine):
        """Forward only the current slot, with a stable ID across host restarts."""
        now = self.clock()
        slot = slot_at(now)
        if (slot is None or slot["key"] != self.last_key or slot["key"] == self.forwarded_key
                or self.state not in ("watch_collected", "evidence_ready", "already_recorded")
                or stopped(self.live)):
            return False
        config = approved(self.live)
        if config is None or slot["due_at"] < config[3]:
            return False
        account, _, codes, _, _ = config
        path = self.live / "trade" / DB_NAME
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            row = db.execute(
                "SELECT evidence FROM research_slots WHERE account=? AND slot=? "
                "AND state IN ('watch_collected','evidence_ready')",
                (account, slot["key"]),
            ).fetchone()
        if row is None or row[0] is None:
            return False
        evidence = json.loads(row[0])
        groups = evidence.get("groups") or {}
        groups["technical"] = [{key: value for key, value in item.items() if key != "closes"}
                               for item in groups.get("technical", []) if item.get("code") in codes]
        evidence["groups"] = groups
        for key in ("intraday_5min", "order_book"):
            if key in evidence:
                evidence[key] = [item for item in evidence[key] if item.get("code") in codes]
        evidence["slot"] = slot["key"]
        packet = json.dumps(evidence, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if stopped(self.live) or self.clock() >= slot["expires_at"] or approved(self.live) != config:
            return False
        if not spine.record([("trade-research-" + slot["key"], packet)], kind="trade_research"):
            return False
        self.forwarded_key = slot["key"]
        return True
