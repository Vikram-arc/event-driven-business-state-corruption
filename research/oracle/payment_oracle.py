import argparse
import json

from decimal import Decimal
from pathlib import Path


def money(value):
    return Decimal(str(value))


def normalize_items(items):
    return sorted(
        (
            item.get("productId", item.get("product_id")),
            int(item["quantity"]),
            money(item.get("unitPrice", item.get("unit_price")))
        )
        for item in items
    )


def evaluate(request, state, events):
    expected_items = normalize_items(request["items"])

    expected_total = sum(
        quantity * price
        for _, quantity, price in expected_items
    )

    order_id = state["order_id"]
    checks = []

    def check(name, expected, observed):
        if observed is None:
            result = "INCONCLUSIVE"
        elif expected == observed:
            result = "PASS"
        else:
            result = "FAIL"

        checks.append({
            "property": name,
            "expected": expected,
            "observed": observed,
            "result": result
        })

    def single(rows):
        return rows[0] if len(rows) == 1 else {}

    order = single(state.get("orders", []))
    payment = single(state.get("payments", []))
    shipment = single(state.get("shipments", []))

    def event_payload(event_type):
        matches = [
            e["payload"]
            for e in events
            if e.get("order_id") == order_id
            and e.get("event_type") == event_type
        ]

        return single(matches)

    created = event_payload("OrderCreated")
    authorized = event_payload("PaymentAuthorized")

    def amount(record, field):
        value = record.get(field)
        return money(value) if value is not None else None

    def items(record, field):
        value = record.get(field)
        return normalize_items(value) if value else None

    check(
        "MC-01: Persisted order total",
        expected_total,
        amount(order, "total_amount")
    )

    check(
        "MC-02: Persisted order items",
        expected_items,
        items(state, "order_items")
    )

    check(
        "MC-03: Recorded payment amount",
        expected_total,
        amount(payment, "amount")
    )

    check(
        "MC-04: OrderCreated total",
        expected_total,
        amount(created, "totalAmount")
    )

    check(
        "MC-05: OrderCreated items",
        expected_items,
        items(created, "items")
    )

    check(
        "MC-06: PaymentAuthorized amount",
        expected_total,
        amount(authorized, "amount")
    )

    check(
        "MC-07: PaymentAuthorized items",
        expected_items,
        items(authorized, "items")
    )

    check(
        "MC-08: Customer correlation",
        request["customerId"],
        order.get("customer_id")
    )

    check(
        "MC-09: Order status",
        "CONFIRMED",
        order.get("status")
    )

    check(
        "MC-10: Payment status",
        "AUTHORIZED",
        payment.get("status")
    )

    check(
        "MC-11: Shipment status",
        "CREATED",
        shipment.get("status")
    )

    expected_reservations = sorted(
        (product, quantity)
        for product, quantity, _ in expected_items
    )

    reservations = state.get("reservations", [])

    observed_reservations = sorted(
        (r["product_id"], int(r["quantity"]))
        for r in reservations
    ) if reservations else None

    check(
        "MC-12: Inventory reservations",
        expected_reservations,
        observed_reservations
    )

    failed = sum(c["result"] == "FAIL" for c in checks)

    inconclusive = sum(
        c["result"] == "INCONCLUSIVE"
        for c in checks
    )

    if failed:
        verdict = "CORRUPTED"
    elif inconclusive:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "CORRECT"

    return {
        "order_id": order_id,
        "expected_total": expected_total,
        "verdict": verdict,
        "checks_passed": len(checks) - failed - inconclusive,
        "checks_failed": failed,
        "checks_inconclusive": inconclusive,
        "checks": checks
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--intent", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    intent = json.loads(
        Path(args.intent).read_text(),
        parse_float=str
    )

    state = json.loads(
        Path(args.state).read_text(),
        parse_float=str
    )

    events = [
        json.loads(line, parse_float=str)
        for line in Path(args.events).read_text().splitlines()
        if line.strip()
    ]

    result = evaluate(intent["request"], state, events)

    output = json.dumps(result, indent=2, default=str)

    with Path(args.output).open("x") as file:
        file.write(output + "\n")

    print(output)


if __name__ == "__main__":
    main()
