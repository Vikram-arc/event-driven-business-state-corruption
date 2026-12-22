import argparse
import json

from decimal import Decimal
from pathlib import Path


def money(value):
    return Decimal(str(value))


def total(items):
    return sum(
        int(item["quantity"]) *
        money(item.get("unitPrice", item.get("unit_price")))
        for item in items
    )


def normalize(items):
    return sorted(
        (
            item.get("productId", item.get("product_id")),
            int(item["quantity"]),
            money(item.get("unitPrice", item.get("unit_price")))
        )
        for item in items
    )


def single(rows):
    if len(rows) != 1:
        raise ValueError("Expected exactly one record")
    return rows[0]


def detector(name, evaluate):
    try:
        checks = evaluate()

        return {
            "detector": name,
            "verdict": (
                "NO_ALERT" if all(checks.values())
                else "ALERT"
            ),
            "checks": checks
        }

    except (KeyError, ValueError, TypeError, ArithmeticError) as error:
        return {
            "detector": name,
            "verdict": "INCONCLUSIVE",
            "reason": str(error)
        }


def evaluate(state, events):
    order_id = state["order_id"]

    def event(event_type):
        return single([
            e["payload"]
            for e in events
            if e.get("order_id") == order_id
            and e.get("event_type") == event_type
        ])

    def d2():
        order = single(state["orders"])
        payment = single(state["payments"])

        return {
            "order_payment_amount_agreement":
                money(order["total_amount"]) ==
                money(payment["amount"]),
            "order_confirmed":
                order["status"] == "CONFIRMED",
            "payment_authorized":
                payment["status"] == "AUTHORIZED"
        }

    def d3():
        created = event("OrderCreated")
        authorized = event("PaymentAuthorized")

        return {
            "event_amount_agreement":
                money(created["totalAmount"]) ==
                money(authorized["amount"]),
            "event_items_agreement":
                normalize(created["items"]) ==
                normalize(authorized["items"])
        }

    def d4():
        order = single(state["orders"])
        payment = single(state["payments"])
        created = event("OrderCreated")
        authorized = event("PaymentAuthorized")

        db_items = state["order_items"]

        if not db_items:
            raise ValueError("Missing order items")

        if not created["items"] or not authorized["items"]:
            raise ValueError("Missing event items")

        return {
            "database_total_recalculation":
                total(db_items) ==
                money(order["total_amount"]),

            "payment_total_recalculation":
                total(db_items) ==
                money(payment["amount"]),

            "order_event_recalculation":
                total(created["items"]) ==
                money(created["totalAmount"]),

            "payment_event_recalculation":
                total(authorized["items"]) ==
                money(authorized["amount"]),

            "cross_source_amount_agreement":
                money(order["total_amount"]) ==
                money(payment["amount"]) ==
                money(created["totalAmount"]) ==
                money(authorized["amount"]),

            "cross_source_item_agreement":
                normalize(db_items) ==
                normalize(created["items"]) ==
                normalize(authorized["items"])
        }

    return [
        detector("D2_STATE_RECONCILIATION", d2),
        detector("D3_EVENT_CONSISTENCY", d3),
        detector("D4_SEMANTIC_RECALCULATION", d4)
    ]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--state", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    state = json.loads(
        Path(args.state).read_text(),
        parse_float=str
    )

    events = [
        json.loads(line, parse_float=str)
        for line in Path(args.events).read_text().splitlines()
        if line.strip()
    ]

    result = {
        "order_id": state["order_id"],
        "detectors": evaluate(state, events)
    }

    output = json.dumps(result, indent=2)

    with Path(args.output).open("x") as file:
        file.write(output + "\n")

    print(output)


if __name__ == "__main__":
    main()
