"""Run one autonomous, auditable shadow decision without submitting an order."""

import json
from pathlib import Path
import time

from . import guardrails, portfolio, schedule
from .brokers import LocalPaperBroker
from .execution import DEFAULT_MANDATE, ExecutionAdapter, ExecutionDisabled
from .reconcile import snapshot

ACTIONS = {"hold", "buy", "sell"}
INTERVAL_SECONDS = 600
POLICY_FILE = "shadow-policy.local.json"
SNAPSHOT_FILE = "shadow-market.local.json"


def build_context(account_payload, intents, *, now=None):
    return {
        "at": schedule.local_time(time.time() if now is None else now).isoformat(),
        "account": snapshot(account_payload),
        "intent_counts": intents,
        "rules": {"lot": guardrails.LOT, "mode": "shadow", "max_orders_per_day": "see mandate"},
    }


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("decision_duplicate_field")
    return result


def parse_decision(raw):
    """Reject prose, extra fields, and quantities that would require coercion."""
    if isinstance(raw, str):
        if len(raw) > 2048:
            raise ValueError("decision_too_large")
        try:
            raw = json.loads(raw, object_pairs_hook=_unique)
        except json.JSONDecodeError:
            raise ValueError("decision_not_json") from None
    if not isinstance(raw, dict) or raw.keys() - {"action", "code", "quantity", "reason"}:
        raise ValueError("decision_invalid")
    action = raw.get("action")
    if not isinstance(action, str) or action.lower() not in ACTIONS:
        raise ValueError("decision_action_invalid")
    action = action.lower()
    reason = raw.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 200:
        raise ValueError("decision_reason_invalid")
    if action == "hold":
        return {"action": "hold", "reason": reason}
    return {"action": action, "reason": reason, "code": guardrails.check_stock_code(raw.get("code")),
            "quantity": guardrails.check_quantity(raw.get("quantity"))}


def _read(path):
    try:
        if path.stat().st_size > 65536:
            return None
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class Autopilot:
    def __init__(self, runtime, *, decider=None, clock=time.time, adapter=None, account_reader=None,
                 portfolio_reader=None, strategy=portfolio.DEFAULT_STRATEGY, expected_account=None):
        if (decider is None) == (portfolio_reader is None):
            raise ValueError("one_shadow_decision_source_required")
        self.runtime = Path(runtime)
        self.clock = clock
        self.decider = decider
        self.portfolio_reader = portfolio_reader
        self.strategy = strategy
        self.expected_account = expected_account
        self.account_reader = account_reader or (lambda: LocalPaperBroker(self.runtime).account())
        self.adapter = adapter or ExecutionAdapter(self.runtime, clock=clock)
        self.log_path = self.runtime / "cycles.jsonl"

    def close(self):
        self.adapter.close()

    def _finish(self, record, result, reason=None):
        record["result"] = result
        if reason:
            record["reason"] = reason
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def _decision(self, now):
        if self.portfolio_reader is not None:
            proposal = portfolio.plan(self.portfolio_reader(), self.strategy, now=now)
            keys = ("action", "reason") if proposal["action"] == "hold" else ("action", "reason", "code", "quantity")
            return {key: proposal[key] for key in keys}
        context = build_context(self.account_reader(), self.adapter.store.counts(), now=now)
        if not context["account"].get("ok"):
            raise ValueError("account_unreadable")
        return parse_decision(self.decider(context))

    def cycle(self):
        now = self.clock()
        record = {"at": schedule.local_time(now).isoformat(), "mode": "shadow"}
        if self.adapter.stopped():
            return {**record, "result": "skipped", "reason": "trade_stop_present"}
        if not schedule.is_open(now):
            return {**record, "result": "skipped", "reason": "market_closed"}
        mandate = self.adapter.mandate() or {}
        account = mandate.get("account")
        if mandate.get("enabled") is not True or mandate.get("autonomous") is not True or not isinstance(account, str) or not account:
            return {**record, "result": "skipped", "reason": "autonomy_not_granted"}
        if self.expected_account is not None and account != self.expected_account:
            return {**record, "result": "blocked", "reason": "shadow_policy_account_mismatch"}
        if not self.adapter.store.claim_shadow_slot(account, int(now) // INTERVAL_SECONDS):
            return {**record, "result": "skipped", "reason": "slot_already_claimed"}
        try:
            decision = self._decision(now)
        except ValueError as exc:
            return self._finish(record, "skipped", str(exc))
        except Exception:
            return self._finish(record, "skipped", "decision_source_failed")
        record["decision"] = decision
        if decision["action"] == "hold":
            return self._finish(record, "held")
        if self.adapter.mandate() != mandate:
            return self._finish(record, "blocked", "trade_mandate_changed")
        try:
            row = self.adapter.place(
                account=account, account_snapshot={"simulated": True}, side=decision["action"],
                stock_code=decision["code"], quantity=decision["quantity"], now=now, dry_run=True,
                note=decision["reason"],
            )
        except (ExecutionDisabled, ValueError) as exc:
            return self._finish(record, "blocked", str(exc))
        record.update(intent_id=row["intent_id"], state=row["state"])
        return self._finish(record, "shadowed")


def run_shadow(runtime, *, clock=time.time):
    """Host entry point. Consume only a configured local snapshot and symbol scope."""
    runtime = Path(runtime)
    settings = _read(runtime / POLICY_FILE)
    if not settings or settings.get("enabled") is not True:
        return None
    try:
        strategy = portfolio.configured_strategy(settings, _read(runtime / DEFAULT_MANDATE))
        symbols = settings.get("universe")
        if (
            not isinstance(symbols, list) or not 1 <= len(symbols) <= 16
            or len({guardrails.check_stock_code(code) for code in symbols}) != len(symbols)
        ):
            raise ValueError("shadow_policy_invalid")
    except ValueError as exc:
        reason = str(exc)
        if reason != "shadow_policy_account_mismatch":
            reason = "shadow_policy_invalid"
        return {"result": "blocked", "reason": reason}

    def read_portfolio():
        data = _read(runtime / SNAPSHOT_FILE)
        if not data:
            raise ValueError("shadow_snapshot_unavailable")
        return {**data, "universe": symbols}

    pilot = Autopilot(runtime, clock=clock, portfolio_reader=read_portfolio,
                      strategy=strategy, expected_account=settings["account"])
    try:
        return pilot.cycle()
    finally:
        pilot.close()
