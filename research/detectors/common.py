from collections import Counter
from decimal import Decimal


def amount(value):

    result = Decimal(str(value))

    if not result.is_finite():
        raise ValueError("Nonfinite monetary amount")

    return result


def items(rows, event_format=False):

    result = {}

    for row in rows:

        product = row[
            "productId" if event_format
            else "product_id"
        ]

        price = amount(row[
            "unitPrice" if event_format
            else "unit_price"
        ])

        quantity = row["quantity"]

        if not isinstance(product, str) or not product:
            raise ValueError("Invalid product")

        if product in result:
            raise ValueError("Duplicate product")

        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Invalid quantity")

        if price <= 0:
            raise ValueError("Invalid price")

        result[product] = (quantity, price)

    if not result:
        raise ValueError("Empty items")

    return result


def total(item_values):

    return sum(
        (
            quantity * price
            for quantity, price
            in item_values.values()
        ),
        Decimal("0")
    )


def quantities(item_values):

    return {
        product: quantity
        for product, (quantity, price)
        in item_values.items()
    }


def reservations(rows):

    result = {}

    for row in rows:

        product = row["product_id"]
        quantity = row["quantity"]

        if not isinstance(product, str) or not product:
            raise ValueError("Invalid product")

        if product in result:
            raise ValueError("Duplicate reservation")

        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Invalid reservation quantity")

        result[product] = quantity

    return result


def event_records(events, order_id):

    unique = {}

    for event in events:

        if event.get("order_id") != order_id:
            continue

        payload = event["payload"]
        event_id = payload["eventId"]

        if not isinstance(event_id, str) or not event_id:
            raise ValueError("Invalid event identity")

        if payload["orderId"] != order_id:
            raise ValueError("Event correlation mismatch")

        record = (
            event["event_type"],
            payload
        )

        if event_id in unique:

            if unique[event_id] != record:
                raise ValueError(
                    "Conflicting event identity"
                )

        else:

            unique[event_id] = record

    grouped = {}

    for event_type, payload in unique.values():

        grouped.setdefault(
            event_type, []
        ).append(payload)

    return grouped


def json_safe(value):

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, dict):

        return {
            key: json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (tuple, list)):

        return [
            json_safe(item)
            for item in value
        ]

    return value


class Evaluation:

    def __init__(self, detector):

        self.detector = detector
        self.checks = []

    def compare(
        self,
        identifier,
        expected,
        observed,
        available=True
    ):

        if not available:
            verdict = "UNKNOWN"

        elif expected == observed:
            verdict = "PASS"

        else:
            verdict = "FAIL"

        self.checks.append({
            "id": identifier,
            "expected": json_safe(expected),
            "observed": json_safe(observed),
            "verdict": verdict
        })

    def unknown(self, identifier, reason):

        self.checks.append({
            "id": identifier,
            "verdict": "UNKNOWN",
            "reason": reason
        })

    def result(self):

        counts = Counter(
            check["verdict"]
            for check in self.checks
        )

        if counts["FAIL"]:
            verdict = "ALERT"

        elif counts["UNKNOWN"] or not self.checks:
            verdict = "INCONCLUSIVE"

        else:
            verdict = "NO_ALERT"

        return {
            "detector": self.detector,
            "detector_version": "2.0",
            "verdict": verdict,
            "counts": {
                key: counts[key]
                for key in (
                    "PASS", "FAIL", "UNKNOWN"
                )
            },
            "checks": self.checks
        }
