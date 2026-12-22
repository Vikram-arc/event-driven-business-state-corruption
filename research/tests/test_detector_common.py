import copy
import json
import unittest
from decimal import Decimal

from detectors.common import (
    amount,
    items,
    total,
    quantities,
    reservations,
    event_records,
    Evaluation
)


class DetectorCommonTests(unittest.TestCase):

    def setUp(self):

        self.rows = [{
            "product_id": "P100",
            "quantity": 2,
            "unit_price": "50.00"
        }]

        self.event = {
            "order_id": "order-1",
            "event_type": "OrderCreated",
            "payload": {
                "eventId": "event-1",
                "orderId": "order-1",
                "totalAmount": "100.00"
            }
        }

    def test_exact_decimal_arithmetic(self):

        self.assertEqual(
            total(items(self.rows)),
            Decimal("100.00")
        )

    def test_fractional_amount_preserved(self):

        self.assertEqual(
            amount("100.001"),
            Decimal("100.001")
        )

    def test_nonfinite_amount_rejected(self):

        for value in ["NaN", "Infinity"]:

            with self.assertRaises(ValueError):

                amount(value)

    def test_event_item_format(self):

        result = items([{
            "productId": "P100",
            "quantity": 2,
            "unitPrice": "50.00"
        }], event_format=True)

        self.assertEqual(
            result, items(self.rows)
        )

    def test_duplicate_items_rejected(self):

        with self.assertRaises(ValueError):

            items(self.rows + self.rows)

    def test_invalid_quantity_rejected(self):

        for value in [True, 0, -1, "2", 1.5]:

            rows = copy.deepcopy(self.rows)
            rows[0]["quantity"] = value

            with self.assertRaises(ValueError):

                items(rows)

    def test_quantity_projection(self):

        self.assertEqual(
            quantities(items(self.rows)),
            {"P100": 2}
        )

    def test_reservation_validation(self):

        self.assertEqual(
            reservations([{
                "product_id": "P100",
                "quantity": 2
            }]),
            {"P100": 2}
        )

    def test_boolean_reservation_rejected(self):

        with self.assertRaises(ValueError):

            reservations([{
                "product_id": "P100",
                "quantity": True
            }])

    def test_identical_event_redelivery(self):

        grouped = event_records(
            [
                self.event,
                copy.deepcopy(self.event)
            ],
            "order-1"
        )

        self.assertEqual(
            len(grouped["OrderCreated"]), 1
        )

    def test_conflicting_event_identity(self):

        duplicate = copy.deepcopy(self.event)

        duplicate["payload"]["totalAmount"] = "110"

        with self.assertRaises(ValueError):

            event_records(
                [self.event, duplicate],
                "order-1"
            )

    def test_distinct_logical_events_preserved(self):

        duplicate = copy.deepcopy(self.event)

        duplicate["payload"]["eventId"] = "event-2"

        grouped = event_records(
            [self.event, duplicate],
            "order-1"
        )

        self.assertEqual(
            len(grouped["OrderCreated"]), 2
        )

    def test_no_alert(self):

        result = Evaluation("D2")
        result.compare("amount", 100, 100)

        self.assertEqual(
            result.result()["verdict"],
            "NO_ALERT"
        )

    def test_alert(self):

        result = Evaluation("D2")
        result.compare("amount", 100, 110)

        self.assertEqual(
            result.result()["verdict"],
            "ALERT"
        )

    def test_inconclusive(self):

        result = Evaluation("D2")
        result.unknown("state", "Unavailable")

        self.assertEqual(
            result.result()["verdict"],
            "INCONCLUSIVE"
        )

    def test_alert_with_partial_evidence(self):

        result = Evaluation("D4")

        result.compare("amount", 100, 110)
        result.unknown("events", "Unavailable")

        self.assertEqual(
            result.result()["verdict"],
            "ALERT"
        )

    def test_empty_evaluation_inconclusive(self):

        self.assertEqual(
            Evaluation("D3").result()["verdict"],
            "INCONCLUSIVE"
        )

    def test_json_serialization(self):

        result = Evaluation("D2")

        result.compare(
            "amount",
            Decimal("100.00"),
            Decimal("110.00")
        )

        decoded = json.loads(
            json.dumps(
                result.result(),
                allow_nan=False
            )
        )

        self.assertEqual(
            decoded["checks"][0]["observed"],
            "110.00"
        )


if __name__ == "__main__":
    unittest.main()
