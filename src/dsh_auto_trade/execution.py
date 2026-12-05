"""Claim and verify owner-authorized writes to the simulated platform."""

from hashlib import sha256
import json
from pathlib import Path
import re
import time

from . import guardrails, schedule
from .store import IntentStore, new_intent_id

DEFAULT_MANDATE = "trade-mandate.local.json"
KILL_SWITCH = "TRADE_STOP"
DEFAULT_DAILY_CAP = 6
ORDER_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class ExecutionDisabled(RuntimeError):
    pass


def _read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _id(value):
    if isinstance(value, str) and ORDER_ID.fullmatch(value):
        return value
    if type(value) is int and 0 < value < 10**24:
        return str(value)
    return None


class ExecutionAdapter:
    def __init__(self, runtime_dir, *, clock=time.time, sender=None):
        self.runtime = Path(runtime_dir)
        self.clock = clock
        self.sender = sender or self._port_sender
        self.external = sender is None
        self.store = IntentStore(self.runtime / "trade-intents.sqlite3")

    def _port_sender(self, tool, arguments, **_kw):
        from .brokers import LocalPaperBroker, PortBroker, load_entry_config

        cfg = load_entry_config(self.runtime)
        mode = cfg["mode"]
        if mode == "port_http":
            broker = PortBroker(cfg["host"], cfg["port"], cfg["timeout_s"])
            if tool == "place_order":
                return broker.place(
                    side=arguments["direction"],
                    code=arguments["stock_code"],
                    quantity=arguments["quantity"],
                    dry_run=False,
                )
            if tool == "cancel_order":
                return broker.cancel(order_id=arguments["order_id"], dry_run=False)
            return {"ok": False, "error": "unsupported_tool", "not_dispatched": True}
        if mode == "local_paper":
            broker = LocalPaperBroker(self.runtime)
            if tool == "place_order":
                res = broker.place(
                    side=arguments["direction"],
                    code=arguments["stock_code"],
                    quantity=arguments["quantity"],
                    dry_run=False,
                )
                if res.get("ok"):
                    return {"ok": True, "data": {"success": True, "order_id": f"PAPER-{int(time.time()*1000)}"}}
                return res
            return {"ok": False, "error": "local_paper_cancel_unsupported", "not_dispatched": True}
        return {"ok": False, "error": "entry_mode_requires_port_or_paper", "not_dispatched": True}

    def close(self):
        self.store.close()

    def mandate(self):
        return _read_json(self.runtime / DEFAULT_MANDATE)

    def stopped(self):
        return (self.runtime / KILL_SWITCH).exists() or (
            self.runtime.name == "trade" and (self.runtime.parent / "STOP").exists()
        )

    def _check_mandate(self, account):
        value = self.mandate()
        if not value or value.get("enabled") is not True:
            raise ExecutionDisabled("trade_mandate_missing")
        if not isinstance(account, str) or not account or value.get("account") != account:
            raise ExecutionDisabled("trade_mandate_account_mismatch")
        if value.get("allow_write") is not True:
            raise ExecutionDisabled("trade_write_not_granted")
        return value

    def _check_page(self, snapshot, mandate):
        marker = mandate.get("account_marker")
        guardrails.check_simulated_account(snapshot)
        raw = str(snapshot.get("raw") or "")
        if marker and (not isinstance(marker, str) or (raw and marker not in raw)):
            raise ExecutionDisabled("account_marker_mismatch")
        return None

    def _claim(self, *, account, side, stock_code, quantity, note, now, mandate, request_key):
        cap = mandate.get("max_orders_per_day", DEFAULT_DAILY_CAP)
        if type(cap) is not int or not 1 <= cap <= 100:
            raise ExecutionDisabled("daily_order_cap_invalid")
        intent_id = new_intent_id(now, nonce=stock_code[-4:])
        if request_key is not None:
            if not isinstance(request_key, str) or not 1 <= len(request_key) <= 128:
                raise ValueError("request_key_invalid")
            identity = json.dumps([account, request_key], ensure_ascii=False).encode("utf-8")
            intent_id = "fe-request-" + sha256(identity).hexdigest()
        try:
            return self.store.reserve_submission(
                intent_id=intent_id, account=account, side=side, stock_code=stock_code, quantity=quantity,
                note=note, now=now, day_start=schedule.day_start(now), daily_cap=cap,
            )
        except ValueError as exc:
            raise ExecutionDisabled(str(exc)) from None

    def _write(self, *, tool, arguments, account, snapshot, side, code, quantity, note, now, request_key):
        mandate = self._check_mandate(account)
        if not schedule.is_open(now):
            raise ExecutionDisabled("outside_trading_session")
        pin = self._check_page(snapshot, mandate)
        row, claimed = self._claim(account=account, side=side, stock_code=code, quantity=quantity,
                                   note=note, now=now, mandate=mandate, request_key=request_key)
        if not claimed:
            return row
        intent_id = row["intent_id"]
        # A claimed row remains evidence even if a gate closes before transport.
        if self.stopped() or self.mandate() != mandate or not schedule.is_open(self.clock()):
            return self.store.transition(intent_id, "rejected", detail="gate_closed_before_dispatch")
        try:
            if self.external:
                result = self.sender(tool, arguments, target=self.runtime / "account-target.local.json",
                                     expected_pin=pin)
            else:
                result = self.sender(tool, arguments)
        except Exception:
            return self.store.transition(intent_id, "unknown", detail="transport_exception")
        return self._settle(intent_id, result, cancel_id=arguments.get("order_id"))

    def place(self, *, account, account_snapshot, side, stock_code, quantity,
              now=None, note=None, dry_run=False, request_key=None):
        now = self.clock() if now is None else now
        if self.stopped():
            raise ExecutionDisabled("trade_stop_present")
        if side not in ("buy", "sell"):
            raise ValueError("side_invalid")
        guardrails.check_stock_code(stock_code)
        guardrails.check_quantity(quantity)
        if type(dry_run) is not bool:
            raise ValueError("dry_run_invalid")
        if dry_run:
            guardrails.check_simulated_account(account_snapshot)
            intent_id = new_intent_id(now)
            self.store.create(intent_id=intent_id, account=account, side=side,
                              stock_code=stock_code, quantity=quantity, note=note)
            return self.store.transition(intent_id, "shadowed", detail="dry_run_no_dispatch")
        return self._write(tool="place_order",
                           arguments={"direction": side, "stock_code": stock_code, "quantity": quantity},
                           account=account, snapshot=account_snapshot, side=side, code=stock_code,
                           quantity=quantity, note=note, now=now, request_key=request_key)

    def cancel(self, *, order_id, now=None, dry_run=False, account_snapshot=None):
        if self.stopped():
            raise ExecutionDisabled("trade_stop_present")
        order_id = _id(order_id)
        if order_id is None:
            raise ValueError("order_id_invalid")
        if type(dry_run) is not bool:
            raise ValueError("dry_run_invalid")
        account = (self.mandate() or {}).get("account")
        self._check_mandate(account)
        matches = self.store.db.execute(
            "SELECT stock_code, quantity, side FROM intents WHERE account=? AND platform_order_id=? "
            "AND state IN ('accepted','partial') AND COALESCE(note,'') NOT LIKE 'cancel:%'",
            (account, order_id),
        ).fetchall()
        if len(matches) != 1:
            raise ExecutionDisabled("cancel_target_unproven")
        code, quantity, side = matches[0]
        now = self.clock() if now is None else now
        note = "cancel:" + order_id
        if dry_run:
            intent_id = new_intent_id(now, nonce="cancel")
            self.store.create(intent_id=intent_id, account=account, side=side, stock_code=code,
                              quantity=quantity, note=note)
            return self.store.transition(intent_id, "shadowed", detail="dry_run_no_dispatch")
        return self._write(tool="cancel_order", arguments={"order_id": order_id},
                           account=account, snapshot=account_snapshot, side=side, code=code,
                           quantity=quantity, note=note, now=now, request_key=note)

    def _settle(self, intent_id, result, *, cancel_id=None):
        if (self.external and isinstance(result, dict)
                and result.get("ok") is False and result.get("not_dispatched") is True):
            return self.store.transition(intent_id, "rejected", detail="verified_no_dispatch",
                                         evidence={"reason": result.get("error")})
        data = result.get("data") if isinstance(result, dict) and result.get("ok") is True else None
        if isinstance(data, dict) and data.get("success", True) is True:
            platform_id = _id(data.get("order_id") or data.get("委托号"))
            if platform_id and (cancel_id is None or platform_id == cancel_id):
                return self.store.transition(intent_id, "accepted", detail="platform_ack",
                                             platform_order_id=platform_id)
        return self.store.transition(intent_id, "unknown", detail="dispatch_unproven")

    def status(self):
        return {"stopped": self.stopped(), "mandate": bool(self.mandate()),
                "counts": self.store.counts(),
                "open": [row["intent_id"] for row in self.store.open_intents()]}
