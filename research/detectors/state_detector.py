from detectors.common import (
    Evaluation,
    amount,
    items,
    total,
    quantities,
    reservations
)


def evaluate(state, state_ready, final_due):

    result = Evaluation("D2")

    if not state_ready:
        result.unknown(
            "D2_EVIDENCE",
            "Database evidence unavailable"
        )
        return result.result()

    if not final_due:
        result.unknown(
            "D2_OBSERVATION",
            "Observation deadline not reached"
        )
        return result.result()

    orders = state["orders"]
    payments = state["payments"]
    shipments = state["shipments"]

    result.compare(
        "D2_ORDER_COUNT", 1, len(orders)
    )

    result.compare(
        "D2_PAYMENT_COUNT", 1, len(payments)
    )

    if len(orders) != 1:
        return result.result()

    order = orders[0]
    status = order.get("status")

    result.compare(
        "D2_TERMINAL_STATUS",
        True,
        status in {"CONFIRMED", "CANCELLED"}
    )

    order_items = None
    order_amount = None

    try:

        order_items = items(state["order_items"])
        order_amount = amount(order["total_amount"])

        result.compare(
            "D2_ORDER_ARITHMETIC",
            total(order_items),
            order_amount
        )

    except (ValueError, KeyError, TypeError, ArithmeticError):

        result.compare(
            "D2_ORDER_DATA_VALID", True, False
        )

    payment = payments[0] if len(payments) == 1 else {}

    if payment and order_amount is not None:

        try:

            result.compare(
                "D2_PAYMENT_AMOUNT",
                order_amount,
                amount(payment["amount"])
            )

        except (
            ValueError, KeyError,
            TypeError, ArithmeticError
        ):

            result.compare(
                "D2_PAYMENT_DATA_VALID",
                True, False
            )

    try:

        reserved = reservations(
            state["reservations"]
        )

    except (ValueError, KeyError, TypeError):

        reserved = None

        result.compare(
            "D2_RESERVATION_DATA_VALID",
            True, False
        )

    shipment_statuses = [
        row.get("status")
        for row in shipments
    ]

    if status == "CONFIRMED":

        result.compare(
            "D2_CONFIRMED_PAYMENT",
            "AUTHORIZED",
            payment.get("status")
        )

        result.compare(
            "D2_CONFIRMED_SHIPMENT",
            ["CREATED"],
            shipment_statuses
        )

        if order_items is not None and reserved is not None:

            result.compare(
                "D2_RESERVATION_QUANTITY",
                quantities(order_items),
                reserved
            )

    elif status == "CANCELLED":

        payment_status = payment.get("status")

        result.compare(
            "D2_CANCELLED_PAYMENT",
            True,
            payment_status in {"FAILED", "REFUNDED"}
        )

        if reserved is not None:

            result.compare(
                "D2_CANCELLED_RESERVATIONS",
                {},
                reserved
            )

        result.compare(
            "D2_CANCELLED_SHIPMENT",
            True,
            shipment_statuses in ([], ["FAILED"])
        )

        if payment_status == "FAILED":

            result.compare(
                "D2_DECLINED_NO_SHIPMENT",
                [],
                shipment_statuses
            )

        if shipment_statuses == ["FAILED"]:

            result.compare(
                "D2_FAILED_SHIPMENT_REFUND",
                "REFUNDED",
                payment_status
            )

    return result.result()
