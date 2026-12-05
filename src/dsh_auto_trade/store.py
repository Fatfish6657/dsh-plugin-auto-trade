"""Durable intent ledger for simulated orders.

One row per client_intent_id. States are a closed set; a write intent can only
advance forward. `unknown` is terminal for automatic handling: it may be read and
reconciled by the owner, never replayed.
"""

import json
import sqlite3
import uuid
import time

STATES = (
    "draft",       # built locally, nothing sent
    "validated",   # guardrails passed
    "submitted",   # handed to the execution adapter
    "accepted",    # platform acknowledged the order
    "partial",     # partially filled
    "filled",      # fully filled
    "cancelled",   # cancelled before fill
    "rejected",    # platform refused
    "unknown",     # no provable outcome; never replayed
    "shadowed",    # shadow mode: recorded only, never sent
)

FORWARD = {
    "draft": ("validated", "shadowed", "rejected"),
    "validated": ("submitted", "shadowed", "rejected"),
    "submitted": ("accepted", "unknown", "rejected"),
    "accepted": ("partial", "filled", "cancelled", "unknown", "rejected"),
    "partial": ("filled", "cancelled", "unknown"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS intents(
  intent_id TEXT PRIMARY KEY,
  created REAL NOT NULL,
  updated REAL NOT NULL,
  account TEXT NOT NULL,
  side TEXT NOT NULL,
  stock_code TEXT NOT NULL,
  quantity INTEGER NOT NULL,
  price REAL,
  state TEXT NOT NULL,
  note TEXT,
  platform_order_id TEXT,
  evidence TEXT
);
CREATE INDEX IF NOT EXISTS intents_state ON intents(state, created);
CREATE TABLE IF NOT EXISTS shadow_cycles (
  account TEXT NOT NULL,
  slot INTEGER NOT NULL,
  PRIMARY KEY(account, slot)
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  intent_id TEXT NOT NULL,
  at REAL NOT NULL,
  from_state TEXT,
  to_state TEXT NOT NULL,
  detail TEXT
);
"""


def new_intent_id(now=None, *, nonce=None):
    """Unique per call, even when two orders share a second."""
    stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime(time.time() if now is None else now))
    suffix = (nonce or "")[:6]
    return "fe-%s-%s-%s" % (stamp, suffix, uuid.uuid4().hex)


class IntentStore:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path), timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def _insert(self, intent_id, account, side, stock_code, quantity, price, note, now):
        self.db.execute(
            "INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (intent_id, now, now, account, side, stock_code, quantity, price,
             "draft", note, None, None),
        )
        self._event(intent_id, now, None, "draft", "created")

    def _event(self, intent_id, now, previous, state, detail):
        self.db.execute(
            "INSERT INTO events(intent_id,at,from_state,to_state,detail) VALUES(?,?,?,?,?)",
            (intent_id, now, previous, state, detail),
        )

    def create(self, *, intent_id, account, side, stock_code, quantity, price=None, note=None):
        if side not in ("buy", "sell"):
            raise ValueError("side_invalid")
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("quantity_invalid")
        if price is not None and (type(price) not in (int, float) or price <= 0):
            raise ValueError("price_invalid")
        with self.db:
            self._insert(intent_id, account, side, stock_code, quantity, price, note, time.time())
        return self.get(intent_id)

    def reserve_submission(self, *, intent_id, account, side, stock_code, quantity, note,
                           now, day_start, daily_cap):
        """Atomically reserve the only unresolved write and consume its daily quota."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            existing = self.get(intent_id)
            if existing:
                payload = tuple(existing[key] for key in ("account", "side", "stock_code", "quantity"))
                if payload != (account, side, stock_code, quantity):
                    raise ValueError("intent_key_conflict")
                return existing, False
            submitted_today = self.db.execute(
                "SELECT COUNT(*) FROM intents i WHERE account=? AND EXISTS "
                "(SELECT 1 FROM events e WHERE e.intent_id=i.intent_id "
                "AND e.to_state='submitted' AND e.at>=? AND e.at<?)",
                (account, day_start, day_start + 86400),
            ).fetchone()[0]
            if submitted_today >= daily_cap:
                raise ValueError("daily_order_cap_reached")
            unresolved = self.db.execute(
                "SELECT 1 FROM intents WHERE account=? AND (state IN ('submitted','unknown') "
                "OR (state IN ('accepted','partial') AND COALESCE(platform_order_id,'')='')) LIMIT 1",
                (account,),
            ).fetchone()
            if unresolved:
                raise ValueError("trade_reconciliation_required")
            self._insert(intent_id, account, side, stock_code, quantity, None, note, now)
            self._event(intent_id, now, "draft", "validated", "guardrails_passed")
            self._event(intent_id, now, "validated", "submitted", "reserved_before_dispatch")
            self.db.execute("UPDATE intents SET state='submitted' WHERE intent_id=?", (intent_id,))
            return self.get(intent_id), True

    def claim_shadow_slot(self, account, slot):
        """Reserve a shadow cycle before reading data or requesting a decision."""
        with self.db:
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO shadow_cycles(account, slot) VALUES (?, ?)", (account, slot)
            )
            return cursor.rowcount == 1

    def get(self, intent_id):
        row = self.db.execute("SELECT * FROM intents WHERE intent_id=?", (intent_id,)).fetchone()
        return dict(row) if row else None

    def transition(self, intent_id, to_state, *, detail=None, platform_order_id=None, evidence=None):
        if to_state not in STATES:
            raise ValueError("state_invalid")
        row = self.get(intent_id)
        if row is None:
            raise ValueError("intent_missing")
        current = row["state"]
        if current == to_state:
            return row
        if to_state not in FORWARD.get(current, ()):
            raise ValueError("illegal_transition:%s->%s" % (current, to_state))
        now = time.time()
        with self.db:
            cursor = self.db.execute(
                "UPDATE intents SET state=?,updated=?,platform_order_id=COALESCE(?,platform_order_id),"
                "evidence=COALESCE(?,evidence) WHERE intent_id=? AND state=?",
                (to_state, now, platform_order_id,
                 json.dumps(evidence, ensure_ascii=False) if evidence else None, intent_id, current),
            )
            if cursor.rowcount != 1:
                raise ValueError("intent_state_changed")
            self._event(intent_id, now, current, to_state, detail)
        return self.get(intent_id)

    def open_intents(self):
        rows = self.db.execute(
            "SELECT * FROM intents WHERE state IN ('submitted','accepted','partial','unknown')"
            " ORDER BY created"
        ).fetchall()
        return [dict(row) for row in rows]

    def counts(self):
        rows = self.db.execute("SELECT state, COUNT(*) FROM intents GROUP BY state").fetchall()
        return {state: count for state, count in rows}
