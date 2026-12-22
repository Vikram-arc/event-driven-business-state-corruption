import copy
import unittest
import uuid

from oracle.business_oracle import evaluate


class BusinessOracleTests(unittest.TestCase):

    def setUp(self):

        self.order_id = str(uuid.uuid4())

        self.items = [{
            "productId": "P100",
            "quantity": 2,
            "unitPrice": "50.00"
        }]

        self.intent = {
            "request": {
                "customerId": "test-customer",
                "items": copy.deepcopy(self.items)
            }
        }

        self.state = {
            "order_id": self.order_id,
            "orders": [{
                "id": self.order_id,
                "customer_id": "test-customer",
                "status": "CONFIRMED",
                "total_amount": "100.00"
            }],
            "order_items": [{
                "product_id": "P100",
                "quantity": 2,
                "unit_price": "50.00"
            }],
            "payments": [{
                "id": "payment-1",
                "status": "AUTHORIZED",
                "amount": "100.00"
            }],
            "reservations": [{
                "product_id": "P100",
                "quantity": 2
            }],
            "shipments": [{
                "id": "shipment-1",
                "status": "CREATED"
            }]
        }

        self.events = [
            self.event(
                "OrderCreated",
                customerId="test-customer",
                items=copy.deepcopy(self.items),
                totalAmount="100.00"
            ),
            self.event(
                "PaymentAuthorized",
                paymentId="payment-1",
                amount="100.00",
                items=copy.deepcopy(self.items)
            ),
            self.event("InventoryReserved"),
            self.event(
                "OrderShipped",
                shipmentId="shipment-1"
            )
        ]

        self.quality = {
            "state_ready": True,
            "events_ready": True
        }

        self.observation = {
            "final_evaluation_due": True
        }

        self.stock_before = {"P100": 10}
        self.stock_after = {"P100": 8}
        self.stock_isolated = True
        self.outcome = "SUCCESS"

    def event(self, name, **fields):

        return {
            "order_id": self.order_id,
            "event_type": name,
            "payload": {
                "eventId": str(uuid.uuid4()),
                "orderId": self.order_id,
                **fields
            }
        }

    def result(self):

        return evaluate(
            self.intent,
            self.outcome,
            self.state,
            self.events,
            self.quality,
            self.observation,
            self.stock_before,
            self.stock_after,
            self.stock_isolated
        )

    def failed_ids(self):

        return {
            check["id"]
            for check in self.result()["checks"]
            if check["verdict"] == "FAIL"
        }

    def shipment_failure(self):

        self.outcome = "SHIPMENT_FAILED"

        self.state["orders"][0]["status"] = "CANCELLED"
        self.state["payments"][0]["status"] = "REFUNDED"
        self.state["shipments"][0]["status"] = "FAILED"
        self.state["reservations"] = []

        self.events = self.events[:3] + [
            self.event("ShipmentFailed"),
            self.event(
                "PaymentRefunded",
                paymentId="payment-1"
            ),
            self.event("InventoryReleased")
        ]

        self.stock_after = {"P100": 10}

    def test_correct_success(self):

        self.assertEqual(
            self.result()["verdict"], "CORRECT"
        )

    def test_wrong_order_total(self):

        self.state["orders"][0]["total_amount"] = "110"

        self.assertIn("B05", self.failed_ids())

    def test_wrong_original_price(self):

        self.state["order_items"][0]["unit_price"] = "55"

        self.assertIn("B04", self.failed_ids())

    def test_wrong_payment_amount(self):

        self.state["payments"][0]["amount"] = "110"

        self.assertIn("B07", self.failed_ids())

    def test_wrong_reservation_quantity(self):

        self.state["reservations"][0]["quantity"] = 3

        self.assertIn("B09", self.failed_ids())

    def test_wrong_stock_movement(self):

        self.stock_after = {"P100": 7}

        self.assertIn("S01", self.failed_ids())

    def test_missing_payment(self):

        self.state["payments"] = []

        self.assertEqual(
            self.result()["verdict"], "CORRUPTED"
        )

        self.assertIn("B06", self.failed_ids())

    def test_missing_business_event(self):

        self.events.pop()

        self.assertIn(
            "E_COUNT_OrderShipped",
            self.failed_ids()
        )

    def test_identical_event_redelivery(self):

        self.events.append(
            copy.deepcopy(self.events[0])
        )

        self.assertEqual(
            self.result()["verdict"], "CORRECT"
        )

    def test_duplicate_logical_event(self):

        self.events.append(
            self.event("InventoryReserved")
        )

        self.assertIn(
            "E_COUNT_InventoryReserved",
            self.failed_ids()
        )

    def test_correct_shipment_compensation(self):

        self.shipment_failure()

        self.assertEqual(
            self.result()["verdict"], "CORRECT"
        )

    def test_missing_inventory_compensation(self):

        self.shipment_failure()

        self.state["reservations"] = [{
            "product_id": "P100",
            "quantity": 2
        }]

        self.stock_after = {"P100": 8}

        self.events = [
            event for event in self.events
            if event["event_type"] != "InventoryReleased"
        ]

        self.assertTrue({
            "B09",
            "S01",
            "E_COUNT_InventoryReleased"
        }.issubset(self.failed_ids()))

    def test_missing_payment_compensation(self):

        self.shipment_failure()

        self.state["payments"][0]["status"] = "AUTHORIZED"

        self.assertIn("B08", self.failed_ids())

    def test_legitimate_payment_decline(self):

        self.outcome = "PAYMENT_DECLINED"

        self.state["orders"][0]["status"] = "CANCELLED"
        self.state["payments"][0]["status"] = "FAILED"
        self.state["reservations"] = []
        self.state["shipments"] = []

        self.events = [
            self.events[0],
            self.event("PaymentFailed")
        ]

        self.stock_after = {"P100": 10}

        self.assertEqual(
            self.result()["verdict"], "CORRECT"
        )

    def test_legitimate_out_of_stock(self):

        self.outcome = "OUT_OF_STOCK"

        self.stock_before = {"P100": 1}
        self.stock_after = {"P100": 1}

        self.state["orders"][0]["status"] = "CANCELLED"
        self.state["payments"][0]["status"] = "REFUNDED"
        self.state["reservations"] = []
        self.state["shipments"] = []

        self.events = self.events[:2] + [
            self.event("OutOfStock"),
            self.event(
                "PaymentRefunded",
                paymentId="payment-1"
            )
        ]

        self.assertEqual(
            self.result()["verdict"], "CORRECT"
        )

    def test_pending_before_deadline(self):

        self.state["orders"][0]["status"] = "PAID"
        self.observation["final_evaluation_due"] = False

        self.assertEqual(
            self.result()["verdict"], "INCONCLUSIVE"
        )

        self.assertFalse(self.failed_ids())

    def test_unavailable_database(self):

        self.quality["state_ready"] = False

        self.assertEqual(
            self.result()["verdict"], "INCONCLUSIVE"
        )

    def test_unavailable_events(self):

        self.quality["events_ready"] = False

        self.assertEqual(
            self.result()["verdict"], "INCONCLUSIVE"
        )

    def test_unverified_stock_isolation(self):

        self.stock_isolated = False

        self.assertEqual(
            self.result()["verdict"], "INCONCLUSIVE"
        )

    def test_verified_failure_with_partial_evidence(self):

        self.quality["events_ready"] = False

        self.state["payments"][0]["amount"] = "110"

        self.assertEqual(
            self.result()["verdict"], "CORRUPTED"
        )


if __name__ == "__main__":
    unittest.main()
