"""Pre-trade guardrails. Pure functions: no network, no browser, no side effects.

Every write intent must pass all of these before an adapter may see it. The
simulated-account identity check is deliberately a required argument: a caller
cannot "forget" to verify, it must pass the observed account snapshot.
"""

import re

from . import schedule

LOT = 100
MARKET_OPEN = (schedule.OPEN_AM, schedule.CLOSE_AM)
MARKET_AFTERNOON = (schedule.OPEN_PM, schedule.CLOSE_PM)
SIM_MARKERS = ("模拟", "模拟炒股", "模拟交易", "paper", "sim")


def check_quantity(quantity):
    if type(quantity) is not int or quantity <= 0:
        raise ValueError("quantity_invalid")
    if quantity % LOT:
        raise ValueError("quantity_not_lot_multiple")
    return quantity


def check_stock_code(code):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("stock_code_invalid")
    if code.startswith(("0", "1", "3", "4", "5", "6", "8", "92")):
        return code
    raise ValueError("stock_code_unsupported_board")


def check_session(minute_of_day):
    """A-share continuous auction windows; anything else is not tradable now."""
    if type(minute_of_day) is not int or not 0 <= minute_of_day < 24 * 60:
        raise ValueError("time_invalid")
    open_am, close_am = MARKET_OPEN
    open_pm, close_pm = MARKET_AFTERNOON
    if open_am <= minute_of_day < close_am or open_pm <= minute_of_day < close_pm:
        return True
    raise ValueError("outside_trading_session")


def check_simulated_account(account_snapshot):
    """Require explicit simulated-account proof on the observed snapshot."""
    if not isinstance(account_snapshot, dict):
        raise ValueError("account_snapshot_required")
    if account_snapshot.get("simulated") is True:
        return True
    text = " ".join(str(account_snapshot.get(key) or "") for key in
                    ("account_type", "account_name", "page_title", "raw"))
    lowered = text.lower()
    if any(marker in text or marker in lowered for marker in SIM_MARKERS):
        return True
    raise ValueError("not_a_simulated_account")


def check_price_limit(side, price, limit_up, limit_down):
    if type(price) not in (int, float) or price <= 0:
        raise ValueError("price_invalid")
    if side == "buy" and price > limit_up:
        raise ValueError("above_limit_up")
    if side == "sell" and price < limit_down:
        raise ValueError("below_limit_down")
    return price


def check_sellable(quantity, sellable):
    if type(sellable) is not int or sellable < 0:
        raise ValueError("sellable_unknown")
    if quantity > sellable:
        raise ValueError("t1_not_sellable")
    return quantity
