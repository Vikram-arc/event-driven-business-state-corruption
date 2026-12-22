import argparse
import json

from decimal import Decimal
from pathlib import Path


def evaluate(request, state, events):

    try:
        expected = {
            item["productId"]: (
                int(item["quantity"]),
                Decimal(str(item["unitPrice"]))
            )
            for item in request["items"]
        }

        expected_amount = sum(
            quantity * price
            for quantity, price in expected.values()
        )

        def single(records):
            if len(records) != 1:
                raise ValueError("Expected one record")
            return records[0]

        def item_map(items, product, price):
            if not items:
                raise ValueError("Missing items")

            result = {
                item[product]: (
                    int(item["quantity"]),
                    Decimal(str(item[price]))
                )
                for item in items
            }

            if len(result) != len(items):
                raise ValueError("Duplicate products")

            return result

        order = single(state["orders"])
        payment = single(state["payments"])

        if order["status"] != "CONFIRMED":
            raise ValueError("Workflow not confirmed")

        if payment["status"] != "AUTHORIZED":
            raise ValueError("Payment not authorized")

        def event(event_type):
            return single([
                e["payload"]
                for e in events
                if e.get("order_id") == state["order_id"]
                and e.get("event_type") == event_type
            ])

        created = event("OrderCreated")
        authorized = event("PaymentAuthorized")

        if order["customer_id"] != request["customerId"]:
            raise ValueError("Request correlation mismatch")

        checks = {
            "order_amount_matches_request":
                Decimal(str(order["total_amount"]))
                == expected_amount,

            "payment_amount_matches_request":
                Decimal(str(payment["amount"]))
                == expected_amount,

            "database_items_match_request":
                item_map(
                    state["order_items"],
                    "product_id", "unit_price"
                ) == expected,

            "order_event_amount_matches_request":
                Decimal(str(created["totalAmount"]))
                == expected_amount,

            "payment_event_amount_matches_request":
                Decimal(str(authorized["amount"]))
                == expected_amount,

            "order_event_items_match_request":
                item_map(
                    created["items"],
                    "productId", "unitPrice"
                ) == expected,

            "payment_event_items_match_request":
                item_map(
                    authorized["items"],
                    "productId", "unitPrice"
                ) == expected
        }

        return {
            "detector": "D5_INTENT_AWARE",
            "verdict": (
                "NO_ALERT" if all(checks.values())
                else "ALERT"
            ),
            "checks": checks
        }

    except (KeyError, ValueError, TypeError, ArithmeticError) as error:
        return {
            "detector": "D5_INTENT_AWARE",
            "verdict": "INCONCLUSIVE",
            "reason": str(error)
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

    result = evaluate(
        intent["request"], state, events
    )

    output = json.dumps(result, indent=2)

    with Path(args.output).open("x") as file:
        file.write(output + "\n")

    print(output)


if __name__ == "__main__":
    main()
