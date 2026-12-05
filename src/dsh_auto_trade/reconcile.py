"""Reconcile by exact platform ID and independently observed order fields."""

from collections import Counter

from .store import IntentStore


def _norm(value):
    return str(value or "").strip()


def _quantity(value):
    if type(value) is int:
        return value if value >= 0 else None
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 12:
        return int(value)
    return None


def _side(row):
    value = _norm(row.get("买卖") or row.get("direction")).lower()
    return {"买": "buy", "买入": "buy", "buy": "buy",
            "卖": "sell", "卖出": "sell", "sell": "sell"}.get(value)


def _key(row):
    code = _norm(row.get("证券代码") or row.get("stock_code"))
    quantity = _quantity(row.get("委托数量") or row.get("quantity"))
    return code, _side(row), quantity


def index_orders(payload):
    """Ambiguous IDs and shapes are excluded from their respective indexes."""
    orders = payload.get("orders") if isinstance(payload, dict) else None
    if not isinstance(orders, list):
        return {}, {}
    by_id, by_key = {}, {}
    for row in orders:
        if not isinstance(row, dict):
            continue
        order_id = _norm(row.get("委托号") or row.get("order_id") or row.get("合同编号"))
        key = _key(row)
        if order_id:
            by_id[order_id] = None if order_id in by_id else row
        if all(key):
            by_key[key] = None if key in by_key else row
    return ({k: v for k, v in by_id.items() if v is not None},
            {k: v for k, v in by_key.items() if v is not None})


def index_deals(payload):
    deals = payload.get("deals") if isinstance(payload, dict) else None
    if not isinstance(deals, list):
        return {}
    unique, ambiguous = {}, set()
    for row in deals:
        if not isinstance(row, dict):
            continue
        order = _norm(row.get("委托号") or row.get("order_id") or row.get("合同编号"))
        trade = _norm(row.get("成交编号") or row.get("deal_id"))
        quantity = _quantity(row.get("成交数量") or row.get("quantity"))
        if not order or not trade or not quantity:
            continue
        key = (order, trade)
        if key in unique and unique[key] != quantity:
            ambiguous.add(order)
        unique[key] = quantity
    totals = {}
    for (order, _), quantity in unique.items():
        if order not in ambiguous:
            totals[order] = totals.get(order, 0) + quantity
    return totals


CANCELLED = {"已撤", "已撤单", "全部撤单", "部分撤单", "部成部撤", "cancelled", "canceled"}


def reconcile(store: IntentStore, orders_payload, deals_payload=None, *, account=None):
    by_id, _ = index_orders(orders_payload)
    filled = index_deals(deals_payload)
    rows = store.open_intents()
    accounts = {row["account"] for row in rows}
    if account is None and len(accounts) == 1:
        account = next(iter(accounts))
    claimed_ids = Counter(_norm(row["platform_order_id"]) for row in rows
                          if row["account"] == account and not (row["note"] or "").startswith("cancel:"))
    report = []
    for row in rows:
        intent_id, current = row["intent_id"], row["state"]
        outcome = {"intent_id": intent_id, "state": current, "match": "none"}
        report.append(outcome)
        if account is None or row["account"] != account or current == "unknown":
            continue
        if (row["note"] or "").startswith("cancel:"):
            continue
        order_id = _norm(row["platform_order_id"])
        order = by_id.get(order_id) if claimed_ids[order_id] == 1 else None
        if not order or _key(order) != (row["stock_code"], row["side"], row["quantity"]):
            continue
        status = _norm(order.get("状态") or order.get("委托状态") or order.get("status")).lower()
        order_quantity = _quantity(order.get("成交数量", order.get("filled_quantity")))
        dealt = filled.get(order_id, 0) if order_quantity is None else order_quantity
        if dealt > row["quantity"]:
            outcome["reason"] = "filled_quantity_exceeds_order"
            continue
        evidence = {"platform_status": status[:48], "filled": dealt}
        if current == "submitted":
            store.transition(intent_id, "accepted", detail="reconciled_accepted", evidence=evidence)
            current = "accepted"
        if dealt == row["quantity"]:
            current = "filled"
        elif status in CANCELLED:
            current = "cancelled"
        elif dealt:
            current = "partial"
        store.transition(intent_id, current, detail="reconciled_" + current, evidence=evidence)
        outcome.update(state=current, match="order:" + order_id)
    return report


def snapshot(account_payload):
    """Bounded, prompt-safe account summary (no account numbers)."""
    if not isinstance(account_payload, dict) or account_payload.get("ok") is not True:
        return {"ok": False, "error": "account_unavailable"}
    data = account_payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("account"), dict):
        return {"ok": False, "error": "account_unavailable"}
    account = data["account"]
    positions = data.get("positions", [])
    if not isinstance(positions, list):
        return {"ok": False, "error": "account_unavailable"}
    return {
        "ok": True,
        "total_assets": account.get("总资产"),
        "cash": account.get("可用余额"),
        "market_value": account.get("证券市值"),
        "positions": [
            {"code": row.get("证券代码"), "name": row.get("证券名称"),
             "quantity": row.get("证券余额"), "cost": row.get("成本价"),
             "price": row.get("市价"), "pnl": row.get("浮动盈亏"),
             "pnl_pct": row.get("盈亏比例(%)")}
            for row in positions[:50] if isinstance(row, dict)
        ],
    }
