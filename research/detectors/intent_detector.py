from decimal import Decimal, ROUND_HALF_UP

from detectors.common import (
    Evaluation,
    amount,
    items,
    total,
    quantities,
    reservations,
    event_records
)

from detectors.combined_detector import evaluate as d4


def evaluate(
    request,
    state,
    events,
    order_id,
    state_ready,
    events_ready,
    intent_ready,
    final_due
):

    result = Evaluation("D5")

    combined = d4(
        state,
        events,
        order_id,
        state_ready,
        events_ready,
        final_due
    )

    result.checks.extend(combined["checks"])

    if not intent_ready:

        result.unknown(
            "D5_INTENT",
            "Original request unavailable or unverified"
        )

        return result.result()

    if not final_due:

        result.unknown(
            "D5_OBSERVATION",
            "Observation deadline not reached"
        )

        return result.result()

    try:

        expected_customer = request["customerId"]

        expected_items = items(
            request["items"],
            event_format=True
        )

        # Match the application's accepted price
        # normalization for original request values.
        expected_items = {
            product: (
                quantity,
                price.quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP
                )
            )
            for product, (quantity, price)
            in expected_items.items()
        }

        expected_total = total(expected_items)

    except (
        ValueError, KeyError,
        TypeError, ArithmeticError
    ):

        result.unknown(
            "D5_INTENT_VALIDITY",
            "Invalid original request evidence"
        )

        return result.result()

    def compare_observed(identifier, expected, reader):

        try:

            result.compare(
                identifier, expected, reader()
            )

        except (
            ValueError, KeyError,
            TypeError, ArithmeticError
        ):

            result.compare(
                identifier + "_VALID",
                True, False
            )

    if state_ready:

        orders = state["orders"]
        payments = state["payments"]

        if len(orders) == 1:

            order = orders[0]

            compare_observed(
                "D5_ORIGINAL_CUSTOMER",
                expected_customer,
                lambda: order["customer_id"]
            )

            compare_observed(
                "D5_ORIGINAL_ORDER_ITEMS",
                expected_items,
                lambda: items(state["order_items"])
            )

            compare_observed(
                "D5_ORIGINAL_ORDER_TOTAL",
                expected_total,
                lambda: amount(order["total_amount"])
            )

            if order.get("status") == "CONFIRMED":

                compare_observed(
                    "D5_ORIGINAL_RESERVATION",
                    quantities(expected_items),
                    lambda: reservations(
                        state["reservations"]
                    )
                )

        if len(payments) == 1:

            compare_observed(
                "D5_ORIGINAL_PAYMENT_AMOUNT",
                expected_total,
                lambda: amount(payments[0]["amount"])
            )

    if events_ready:

        try:

            grouped = event_records(
                events, order_id
            )

        except (ValueError, KeyError, TypeError):

            result.unknown(
                "D5_EVENT_IDENTITY",
                "Invalid or conflicting event identity"
            )

            return result.result()

        created = grouped.get("OrderCreated", [])

        if len(created) == 1:

            payload = created[0]

            compare_observed(
                "D5_CREATED_CUSTOMER",
                expected_customer,
                lambda: payload["customerId"]
            )

            compare_observed(
                "D5_CREATED_ITEMS",
                expected_items,
                lambda: items(
                    payload["items"],
                    event_format=True
                )
            )

            compare_observed(
                "D5_CREATED_TOTAL",
                expected_total,
                lambda: amount(payload["totalAmount"])
            )

        authorized = grouped.get(
            "PaymentAuthorized", []
        )

        if len(authorized) == 1:

            payload = authorized[0]

            compare_observed(
                "D5_AUTHORIZED_AMOUNT",
                expected_total,
                lambda: amount(payload["amount"])
            )

            compare_observed(
                "D5_AUTHORIZED_ITEMS",
                expected_items,
                lambda: items(
                    payload["items"],
                    event_format=True
                )
            )

    return result.result()
