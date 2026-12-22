from collections import Counter


def evaluate(state, events, collection_summary):

    reasons = []

    if collection_summary.get("complete") is not True:
        reasons.append("Kafka collection incomplete")

    order_id = state["order_id"]

    orders = state.get("orders", [])

    if len(orders) != 1:
        reasons.append("Expected exactly one order")
    elif orders[0].get("status") != "CONFIRMED":
        reasons.append("Successful workflow not confirmed")

    required_tables = [
        "order_items",
        "payments",
        "reservations",
        "shipments"
    ]

    for table in required_tables:
        if not state.get(table):
            reasons.append(f"Missing records: {table}")

    counts = Counter(
        event.get("event_type")
        for event in events
        if event.get("order_id") == order_id
    )

    required_events = [
        "OrderCreated",
        "PaymentAuthorized",
        "InventoryReserved",
        "OrderShipped"
    ]

    for event_type in required_events:
        if counts[event_type] == 0:
            reasons.append(f"Missing event: {event_type}")

    return {
        "order_id": order_id,
        "verdict": (
            "INCONCLUSIVE" if reasons else "READY"
        ),
        "reasons": reasons,
        "event_counts": dict(counts)
    }
