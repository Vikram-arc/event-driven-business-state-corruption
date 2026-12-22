from dataclasses import dataclass


@dataclass(frozen=True)
class BusinessContract:

    outcome: str
    order_status: str
    payment_status: str
    reservation_required: bool
    shipment_status: str | None
    stock_consumed: bool
    required_events: frozenset[str]


CONTRACTS = {

    "SUCCESS": BusinessContract(
        outcome="SUCCESS",
        order_status="CONFIRMED",
        payment_status="AUTHORIZED",
        reservation_required=True,
        shipment_status="CREATED",
        stock_consumed=True,
        required_events=frozenset({
            "OrderCreated",
            "PaymentAuthorized",
            "InventoryReserved",
            "OrderShipped"
        })
    ),

    "PAYMENT_DECLINED": BusinessContract(
        outcome="PAYMENT_DECLINED",
        order_status="CANCELLED",
        payment_status="FAILED",
        reservation_required=False,
        shipment_status=None,
        stock_consumed=False,
        required_events=frozenset({
            "OrderCreated",
            "PaymentFailed"
        })
    ),

    "OUT_OF_STOCK": BusinessContract(
        outcome="OUT_OF_STOCK",
        order_status="CANCELLED",
        payment_status="REFUNDED",
        reservation_required=False,
        shipment_status=None,
        stock_consumed=False,
        required_events=frozenset({
            "OrderCreated",
            "PaymentAuthorized",
            "OutOfStock",
            "PaymentRefunded"
        })
    ),

    "SHIPMENT_FAILED": BusinessContract(
        outcome="SHIPMENT_FAILED",
        order_status="CANCELLED",
        payment_status="REFUNDED",
        reservation_required=False,
        shipment_status="FAILED",
        stock_consumed=False,
        required_events=frozenset({
            "OrderCreated",
            "PaymentAuthorized",
            "InventoryReserved",
            "ShipmentFailed",
            "PaymentRefunded",
            "InventoryReleased"
        })
    )
}


BUSINESS_EVENTS = frozenset().union(
    *(contract.required_events
      for contract in CONTRACTS.values())
)


def get_contract(outcome):

    if outcome not in CONTRACTS:
        raise ValueError(
            f"Unsupported expected outcome: {outcome}"
        )

    return CONTRACTS[outcome]


def expected_reservations(contract, quantities):

    if not contract.reservation_required:
        return {}

    return dict(quantities)


def expected_stock(contract, stock_before, quantities):

    result = dict(stock_before)

    for product, quantity in quantities.items():

        if product not in result:
            raise ValueError(
                f"Missing initial stock: {product}"
            )

        if type(quantity) is not int or quantity <= 0:
            raise ValueError(
                f"Invalid requested quantity: {product}"
            )

        if (
            type(result[product]) is not int
            or result[product] < 0
        ):
            raise ValueError(
                f"Invalid initial stock: {product}"
            )

        if contract.stock_consumed:

            if result[product] < quantity:
                raise ValueError(
                    f"Insufficient initial stock: {product}"
                )

            result[product] -= quantity

    return result


def expected_event_counts(contract):

    return {
        event: int(event in contract.required_events)
        for event in sorted(BUSINESS_EVENTS)
    }
