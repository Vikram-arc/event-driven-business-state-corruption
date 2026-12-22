from detectors.common import (
    Evaluation,
    amount,
    items,
    event_records
)

from detectors.state_detector import evaluate as d2
from detectors.event_detector import evaluate as d3


OBSERVED_OUTCOMES = {
    "SUCCESS": ("CONFIRMED", "AUTHORIZED"),
    "PAYMENT_DECLINED": ("CANCELLED", "FAILED"),
    "OUT_OF_STOCK": ("CANCELLED", "REFUNDED"),
    "SHIPMENT_FAILED": ("CANCELLED", "REFUNDED")
}


def evaluate(
    state,
    events,
    order_id,
    state_ready,
    events_ready,
    final_due
):

    result = Evaluation("D4")

    state_result = d2(
        state, state_ready, final_due
    )

    event_result = d3(
        events, order_id,
        events_ready, final_due
    )

    result.checks.extend(state_result["checks"])
    result.checks.extend(event_result["checks"])

    if not (
        state_ready and events_ready and final_due
    ):

        result.unknown(
            "D4_CROSS_SOURCE",
            "Cross-source evidence not ready"
        )

        return result.result()

    try:

        grouped = event_records(events, order_id)

    except (ValueError, KeyError, TypeError):

        result.unknown(
            "D4_EVENT_IDENTITY",
            "Invalid or conflicting event identity"
        )

        return result.result()

    def single(rows):

        return rows[0] if len(rows) == 1 else None

    order = single(state["orders"])
    payment = single(state["payments"])
    shipment = single(state["shipments"])

    created = single(grouped.get("OrderCreated", []))

    authorized = single(
        grouped.get("PaymentAuthorized", [])
    )

    refunded = single(
        grouped.get("PaymentRefunded", [])
    )

    shipped = single(
        grouped.get("OrderShipped", [])
    )

    def compare_fields(identifier, left, right):

        try:

            result.compare(
                identifier, left(), right()
            )

        except (
            ValueError, KeyError,
            TypeError, ArithmeticError
        ):

            result.compare(
                identifier + "_VALID",
                True, False
            )

    if order is not None and created is not None:

        compare_fields(
            "D4_ORDER_CUSTOMER",
            lambda: order["customer_id"],
            lambda: created["customerId"]
        )

        compare_fields(
            "D4_ORDER_AMOUNT",
            lambda: amount(order["total_amount"]),
            lambda: amount(created["totalAmount"])
        )

        compare_fields(
            "D4_ORDER_ITEMS",
            lambda: items(state["order_items"]),
            lambda: items(
                created["items"],
                event_format=True
            )
        )

    if payment is not None and authorized is not None:

        compare_fields(
            "D4_PAYMENT_AMOUNT",
            lambda: amount(payment["amount"]),
            lambda: amount(authorized["amount"])
        )

        compare_fields(
            "D4_PAYMENT_ID",
            lambda: payment["id"],
            lambda: authorized["paymentId"]
        )

        compare_fields(
            "D4_AUTHORIZED_ITEMS",
            lambda: items(state["order_items"]),
            lambda: items(
                authorized["items"],
                event_format=True
            )
        )

    if payment is not None and refunded is not None:

        compare_fields(
            "D4_REFUND_ID",
            lambda: payment["id"],
            lambda: refunded["paymentId"]
        )

    if shipment is not None and shipped is not None:

        compare_fields(
            "D4_SHIPMENT_ID",
            lambda: shipment["id"],
            lambda: shipped["shipmentId"]
        )

    outcome = event_result.get("inferred_outcome")

    if outcome in OBSERVED_OUTCOMES:

        order_status, payment_status = (
            OBSERVED_OUTCOMES[outcome]
        )

        if order is not None:

            result.compare(
                "D4_ORDER_OUTCOME",
                order_status,
                order.get("status")
            )

        if payment is not None:

            result.compare(
                "D4_PAYMENT_OUTCOME",
                payment_status,
                payment.get("status")
            )

        expected_shipments = {
            "SUCCESS": ["CREATED"],
            "PAYMENT_DECLINED": [],
            "OUT_OF_STOCK": [],
            "SHIPMENT_FAILED": ["FAILED"]
        }[outcome]

        result.compare(
            "D4_SHIPMENT_OUTCOME",
            expected_shipments,
            [
                row.get("status")
                for row in state["shipments"]
            ]
        )

    output = result.result()

    output["inferred_outcome"] = outcome

    return output
