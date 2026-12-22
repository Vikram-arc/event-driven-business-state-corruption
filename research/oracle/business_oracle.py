from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from oracle.business_contracts import (
    get_contract,
    expected_reservations,
    expected_stock,
    expected_event_counts
)


def money(value):
    result = Decimal(str(value))

    if not result.is_finite():
        raise ValueError("Invalid monetary value")

    return result.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )


def observed_money(value):

    if value is None:
        return "MISSING_AMOUNT"

    try:
        return money(value)
    except (ValueError, TypeError, ArithmeticError):
        return "INVALID_AMOUNT"


def json_safe(value):

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, dict):
        return {
            key: json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]

    return value


def item_map(rows, event_format=False):

    result = {}

    for row in rows:

        product = row[
            "productId" if event_format else "product_id"
        ]

        price = row[
            "unitPrice" if event_format else "unit_price"
        ]

        quantity = row["quantity"]

        if product in result:
            raise ValueError("Duplicate product")

        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Invalid quantity")

        result[product] = (
            quantity,
            money(price)
        )

    return result


def reservation_map(rows):

    result = {}

    for row in rows:

        product = row["product_id"]

        if product in result:
            raise ValueError("Duplicate reservation")

        quantity = row["quantity"]

        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Invalid reservation quantity")

        result[product] = quantity

    return result


def logical_events(events, order_id):

    unique = {}

    for event in events:

        if event.get("order_id") != order_id:
            continue

        payload = event["payload"]
        event_id = payload["eventId"]

        if payload["orderId"] != order_id:
            raise ValueError("Event correlation mismatch")

        record = (
            event["event_type"],
            payload
        )

        if event_id in unique:

            if unique[event_id] != record:
                raise ValueError(
                    "Conflicting payloads for same event ID"
                )

        else:
            unique[event_id] = record

    return list(unique.values())


def evaluate(
    intent,
    expected_outcome,
    state,
    events,
    quality,
    observation,
    stock_before=None,
    stock_after=None,
    stock_isolated=False
):

    contract = get_contract(expected_outcome)

    request = intent["request"]

    requested_items = item_map(
        request["items"],
        event_format=True
    )

    quantities = {
        product: values[0]
        for product, values in requested_items.items()
    }

    total = money(sum(
        quantity * price
        for quantity, price in requested_items.values()
    ))

    checks = []

    final_due = (
        observation.get("final_evaluation_due") is True
    )

    state_ready = quality.get("state_ready") is True
    events_ready = quality.get("events_ready") is True

    def check(identifier, description, expected,
              observed=None, available=True):

        if not available or not final_due:
            verdict = "UNKNOWN"

        elif expected == observed:
            verdict = "PASS"

        else:
            verdict = "FAIL"

        checks.append({
            "id": identifier,
            "description": description,
            "expected": json_safe(expected),
            "observed": json_safe(observed),
            "verdict": verdict
        })

    def single(rows):
        return rows[0] if len(rows) == 1 else {}

    # ------------------------------------------
    # Database obligations
    # ------------------------------------------

    if state_ready:

        orders = state["orders"]
        payments = state["payments"]
        shipments = state["shipments"]

        order = single(orders)
        payment = single(payments)
        shipment = single(shipments)

        check(
            "B01", "Exactly one order",
            1, len(orders)
        )

        check(
            "B02", "Original customer preserved",
            request["customerId"],
            order.get("customer_id")
        )

        check(
            "B03", "Expected order status",
            contract.order_status,
            order.get("status")
        )

        try:
            observed_items = item_map(
                state["order_items"]
            )
        except (ValueError, KeyError, ArithmeticError):
            observed_items = "INVALID_ITEMS"

        check(
            "B04", "Original order items preserved",
            requested_items, observed_items
        )

        check(
            "B05", "Order total matches original request",
            total,
            observed_money(order.get("total_amount"))
        )

        check(
            "B06", "Exactly one payment record",
            1, len(payments)
        )

        check(
            "B07", "Recorded payment amount",
            total,
            observed_money(payment.get("amount"))
        )

        check(
            "B08", "Expected payment status",
            contract.payment_status,
            payment.get("status")
        )

        try:
            observed_reservations = reservation_map(
                state["reservations"]
            )
        except (ValueError, KeyError):
            observed_reservations = "INVALID_RESERVATIONS"

        check(
            "B09", "Expected reservation quantities",
            expected_reservations(
                contract, quantities
            ),
            observed_reservations
        )

        check(
            "B10", "Expected shipment count",
            int(contract.shipment_status is not None),
            len(shipments)
        )

        check(
            "B11", "Expected shipment status",
            contract.shipment_status,
            shipment.get("status")
        )

    else:

        check(
            "B00", "Database evidence available",
            True, available=False
        )

    # ------------------------------------------
    # Event obligations
    # ------------------------------------------

    if events_ready:

        try:
            records = logical_events(
                events,
                quality.get("order_id", state.get("order_id"))
            )
        except (ValueError, KeyError, TypeError):
            records = None

        if records is None:

            check(
                "E00", "Consistent event identity",
                True, available=False
            )

        else:

            counts = Counter(
                event_type
                for event_type, payload in records
            )

            for event_type, expected in (
                expected_event_counts(contract).items()
            ):

                check(
                    f"E_COUNT_{event_type}",
                    f"Logical count of {event_type}",
                    expected,
                    counts[event_type]
                )

            for event_type, payload in records:

                if event_type == "OrderCreated":

                    check(
                        "E01",
                        "OrderCreated customer",
                        request["customerId"],
                        payload.get("customerId")
                    )

                    try:
                        observed_items = item_map(
                            payload["items"],
                            event_format=True
                        )
                    except (
                        ValueError, KeyError,
                        ArithmeticError
                    ):
                        observed_items = "INVALID_ITEMS"

                    check(
                        "E02",
                        "OrderCreated original items",
                        requested_items,
                        observed_items
                    )

                    check(
                        "E03",
                        "OrderCreated original total",
                        total,
                        observed_money(payload.get("totalAmount"))
                    )

                elif event_type == "PaymentAuthorized":

                    check(
                        "E04",
                        "Authorized payment amount",
                        total,
                        observed_money(payload.get("amount"))
                    )

                    try:
                        observed_items = item_map(
                            payload["items"],
                            event_format=True
                        )
                    except (
                        ValueError, KeyError,
                        ArithmeticError
                    ):
                        observed_items = "INVALID_ITEMS"

                    check(
                        "E05",
                        "PaymentAuthorized original items",
                        requested_items,
                        observed_items
                    )

                    if state_ready:

                        check(
                            "E06",
                            "Authorization payment identity",
                            payment.get("id"),
                            payload.get("paymentId")
                        )

                elif event_type == "PaymentRefunded":

                    if state_ready:

                        check(
                            "E07",
                            "Refund payment identity",
                            payment.get("id"),
                            payload.get("paymentId")
                        )

                elif event_type == "OrderShipped":

                    if state_ready:

                        check(
                            "E08",
                            "Shipment identity",
                            shipment.get("id"),
                            payload.get("shipmentId")
                        )

    else:

        check(
            "E00", "Kafka evidence available",
            True, available=False
        )

    # ------------------------------------------
    # Stock conservation
    # ------------------------------------------

    if (
        stock_isolated
        and stock_before is not None
        and stock_after is not None
    ):

        check(
            "S01",
            "Expected final stock",
            expected_stock(
                contract,
                stock_before,
                quantities
            ),
            stock_after
        )

    else:

        check(
            "S01",
            "Stock conservation evidence",
            True,
            available=False
        )

    # ------------------------------------------
    # Final ground truth
    # ------------------------------------------

    counts = Counter(
        item["verdict"] for item in checks
    )

    if counts["FAIL"]:
        verdict = "CORRUPTED"

    elif counts["UNKNOWN"]:
        verdict = "INCONCLUSIVE"

    else:
        verdict = "CORRECT"

    return {
        "oracle_version": "2.1",
        "expected_outcome": expected_outcome,
        "final_evaluation_due": final_due,
        "verdict": verdict,
        "counts": {
            name: counts[name]
            for name in ("PASS", "FAIL", "UNKNOWN")
        },
        "checks": checks,
        "scope": (
            "Recorded business-state correctness; "
            "not actual monetary settlement"
        )
    }
