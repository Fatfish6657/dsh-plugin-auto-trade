"""Deterministic portfolio proposals for research and the shadow trading loop."""

from decimal import Decimal, InvalidOperation

from .guardrails import LOT, check_stock_code

BPS = Decimal(10000)
PROFILES = {"defensive": 3000, "balanced": 6000, "growth": 8000}
DEFAULT_STRATEGY = "growth"
MAX_QUOTE_AGE = 120
MAX_SPREAD_BPS = 50
MAX_ORDER_BPS = 500
BAND_BPS = 500


def configured_strategy(settings, mandate):
    """Resolve the same local preference for the shadow runner and owner persona."""
    if not isinstance(settings, dict):
        raise ValueError("shadow_policy_invalid")
    strategy = settings.get("strategy")
    if not isinstance(strategy, str) or strategy not in PROFILES:
        raise ValueError("shadow_policy_invalid")
    account = settings.get("account")
    if not isinstance(mandate, dict) or not isinstance(account, str) or not account or account != mandate.get("account"):
        raise ValueError("shadow_policy_account_mismatch")
    return strategy


def competition_context(settings):
    """Validate descriptive simulator metadata, never a current balance."""
    value = settings.get("competition")
    if value is None:
        return None
    keys = {"name", "phase", "nominal_initial_capital_cny"}
    if not isinstance(value, dict) or value.keys() != keys:
        raise ValueError("competition_context_invalid")
    name, phase, capital = value["name"], value["phase"], value["nominal_initial_capital_cny"]
    if (
        not isinstance(name, str) or not 1 <= len(name) <= 80 or not all(c.isprintable() for c in name)
        or phase not in ("warmup", "official")
        or type(capital) is not int or not 1 <= capital <= 10**10
    ):
        raise ValueError("competition_context_invalid")
    return dict(value)


def number(value, field, *, positive=False):
    try:
        if type(value) not in (int, float, str, Decimal):
            raise ValueError(field)
        parsed = Decimal(str(value))
        if not parsed.is_finite() or not 0 <= parsed <= 10**14 or (positive and parsed < Decimal("0.0001")):
            raise ValueError(field)
        return parsed
    except InvalidOperation:
        raise ValueError(field) from None


def whole(value, field):
    if type(value) is not int or not 0 <= value <= 10**9:
        raise ValueError(field)
    return value


def indexed(rows, field):
    if not isinstance(rows, list) or len(rows) > 32:
        raise ValueError(field)
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(field)
        code = check_stock_code(row.get("code"))
        if code in result:
            raise ValueError(field + "_duplicate")
        result[code] = row
    return result


def _book(data, now):
    if not isinstance(data, dict):
        raise ValueError("portfolio_invalid")
    universe = data.get("universe")
    if not isinstance(universe, list) or not 1 <= len(universe) <= 16:
        raise ValueError("universe_invalid")
    symbols = {check_stock_code(code) for code in universe}
    if len(symbols) != len(universe):
        raise ValueError("universe_duplicate")
    positions = indexed(data.get("positions"), "positions_invalid")
    quotes = indexed(data.get("quotes"), "quotes_invalid")
    if positions.keys() - symbols or quotes.keys() != symbols:
        raise ValueError("portfolio_scope_mismatch")

    prices, holdings = {}, {}
    for code in sorted(symbols):
        quote = quotes[code]
        age = now - number(quote.get("at"), "quote_time_invalid", positive=True)
        if not 0 <= age <= MAX_QUOTE_AGE:
            raise ValueError("quote_stale_or_future")
        bid = number(quote.get("bid"), "bid_invalid", positive=True)
        ask = number(quote.get("ask"), "ask_invalid", positive=True)
        mid = (bid + ask) / 2
        tradable = quote.get("tradable")
        if bid > ask or type(tradable) is not bool:
            raise ValueError("quote_invalid")
        prices[code] = (bid, ask, mid, tradable and (ask - bid) * BPS <= MAX_SPREAD_BPS * mid)
        row = positions.get(code)
        quantity = whole(row.get("quantity"), "quantity_invalid") if row else 0
        sellable = whole(row.get("sellable"), "sellable_invalid") if row else 0
        if sellable > quantity:
            raise ValueError("sellable_exceeds_position")
        holdings[code] = (quantity, sellable)
    return prices, holdings


def plan(data, strategy, *, now):
    """Return one next proposal using current cash and currently sellable units."""
    if not isinstance(strategy, str) or strategy not in PROFILES:
        raise ValueError("strategy_unknown")
    now = number(now, "evaluation_time_invalid", positive=True)
    prices, holdings = _book(data, now)
    cash = number(data.get("cash"), "cash_invalid")
    costs = number(data.get("cost_bps"), "cost_bps_invalid") / BPS
    if costs > Decimal("0.02"):
        raise ValueError("cost_bps_invalid")
    nav = cash + sum(holdings[code][0] * quote[2] for code, quote in prices.items())
    if not nav:
        raise ValueError("nav_zero")
    equity = PROFILES[strategy]
    per_asset = nav * equity / BPS / len(prices)
    threshold = nav * BAND_BPS / BPS / len(prices)
    reserve = nav * (10000 - equity) / BPS
    cap = nav * MAX_ORDER_BPS / BPS
    result = {
        "strategy": strategy, "target_equity_bps": equity, "target_cash_bps": 10000 - equity,
        "nav": str(nav.quantize(Decimal("0.01"))), "action": "hold", "reason": "within_band",
    }
    candidates = []
    for code, (bid, ask, mid, tradable) in prices.items():
        quantity, sellable = holdings[code]
        gap = per_asset - mid * quantity
        if abs(gap) <= threshold:
            continue
        result["reason"] = "lot_or_risk_budget"
        if not tradable:
            continue
        if gap < 0:
            side, price = "sell", bid
            maximum = min(sellable, int(min(-gap, cap) / price))
        else:
            side, price = "buy", ask
            budget = min(gap, cap, max(Decimal(0), cash - reserve))
            maximum = int(budget / (price * (1 + costs)))
        units = maximum // LOT * LOT
        if units:
            candidates.append((side == "buy", -abs(gap), code, side, units, price))
    if not candidates:
        return result
    _, _, code, side, quantity, price = min(candidates)
    gross = price * quantity
    return {
        **result, "action": side, "code": code, "quantity": quantity,
        "reason": "rebalance_toward_target", "reference_price": str(price),
        "estimated_cost": str((gross * costs).quantize(Decimal("0.01"))),
        "estimated_notional": str(gross.quantize(Decimal("0.01"))),
    }
