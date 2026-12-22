from detectors.common import (
    Evaluation,
    amount,
    items,
    total,
    event_records
)


VALID_EVENT_SETS = {
    "SUCCESS": {
        "OrderCreated",
        "PaymentAuthorized",
        "InventoryReserved",
        "OrderShipped"
    },
    "PAYMENT_DECLINED": {
        "OrderCreated",
        "PaymentFailed"
    },
    "OUT_OF_STOCK": {
        "OrderCreated",
        "PaymentAuthorized",
        "OutOfStock",
        "PaymentRefunded"
    },
    "SHIPMENT_FAILED": {
        "OrderCreated",
        "PaymentAuthorized",
        "InventoryReserved",
        "ShipmentFailed",
        "PaymentRefunded",
        "InventoryReleased"
    }
}


def evaluate(events, order_id, events_ready, final_due):

    result = Evaluation("D3")

    if not events_ready:

        result.unknown(
            "D3_EVIDENCE",
            "Event evidence unavailable"
        )

        return result.result()

    if not final_due:

        result.unknown(
            "D3_OBSERVATION",
            "Observation deadline not reached"
        )

        return result.result()

    try:

        grouped = event_records(events, order_id)

    except (ValueError, KeyError, TypeError):

        result.unknown(
            "D3_EVENT_IDENTITY",
            "Invalid or conflicting event identity"
        )

        return result.result()

    observed_types = set(grouped)

    for event_type, records in sorted(grouped.items()):

        result.compare(
            f"D3_COUNT_{event_type}",
            1,
            len(records)
        )

    valid_outcomes = [
        outcome
        for outcome, required in VALID_EVENT_SETS.items()
        if observed_types == required
    ]

    result.compare(
        "D3_VALID_WORKFLOW",
        True,
        len(valid_outcomes) == 1
    )

    def single(event_type):

        records = grouped.get(event_type, [])

        return records[0] if len(records) == 1 else None

    created = single("OrderCreated")
    authorized = single("PaymentAuthorized")
    refunded = single("PaymentRefunded")

    created_items = None
    created_amount = None

    if created is not None:

        try:

            created_items = items(
                created["items"],
                event_format=True
            )

            created_amount = amount(
                created["totalAmount"]
            )

            result.compare(
                "D3_CREATED_ARITHMETIC",
                total(created_items),
                created_amount
            )

        except (
            ValueError, KeyError,
            TypeError, ArithmeticError
        ):

            result.compare(
                "D3_CREATED_DATA_VALID",
                True, False
            )

    if authorized is not None:

        try:

            authorized_items = items(
                authorized["items"],
                event_format=True
            )

            authorized_amount = amount(
                authorized["amount"]
            )

            result.compare(
                "D3_AUTHORIZED_ARITHMETIC",
                total(authorized_items),
                authorized_amount
            )

            if created_amount is not None:

                result.compare(
                    "D3_PAYMENT_AMOUNT_AGREEMENT",
                    created_amount,
                    authorized_amount
                )

            if created_items is not None:

                result.compare(
                    "D3_ITEM_AGREEMENT",
                    created_items,
                    authorized_items
                )

        except (
            ValueError, KeyError,
            TypeError, ArithmeticError
        ):

            result.compare(
                "D3_AUTHORIZED_DATA_VALID",
                True, False
            )

    if authorized is not None:

        payment_id = authorized.get("paymentId")

        result.compare(
            "D3_AUTHORIZATION_ID_PRESENT",
            True,
            isinstance(payment_id, str) and bool(payment_id)
        )

    if authorized is not None and refunded is not None:

        result.compare(
            "D3_REFUND_PAYMENT_ID",
            authorized.get("paymentId"),
            refunded.get("paymentId")
        )

    shipped = single("OrderShipped")

    if shipped is not None:

        shipment_id = shipped.get("shipmentId")

        result.compare(
            "D3_SHIPMENT_ID_PRESENT",
            True,
            isinstance(shipment_id, str) and bool(shipment_id)
        )

    output = result.result()

    output["inferred_outcome"] = (
        valid_outcomes[0]
        if len(valid_outcomes) == 1
        else None
    )

    return output
