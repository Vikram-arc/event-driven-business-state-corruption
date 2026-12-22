import copy
import unittest

import test_business_oracle

from detectors.state_detector import evaluate as d2
from detectors.event_detector import evaluate as d3


class SemanticBaselineTests(unittest.TestCase):

    def setUp(self):

        self.fixture = (
            test_business_oracle.BusinessOracleTests()
        )

        self.fixture.setUp()

    def state_verdict(self, ready=True, final=True):

        return d2(
            self.fixture.state,
            ready,
            final
        )["verdict"]

    def event_verdict(self, ready=True, final=True):

        return d3(
            self.fixture.events,
            self.fixture.order_id,
            ready,
            final
        )["verdict"]

    def test_correct_success(self):

        self.assertEqual(
            self.state_verdict(), "NO_ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_pay01_inconsistent_total(self):

        self.fixture.state["orders"][0][
            "total_amount"
        ] = "110.00"

        self.fixture.state["payments"][0][
            "amount"
        ] = "110.00"

        self.fixture.events[0]["payload"][
            "totalAmount"
        ] = "110.00"

        self.fixture.events[1]["payload"][
            "amount"
        ] = "110.00"

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_pay02_consistently_propagated_price(self):

        self.fixture.state["order_items"][0][
            "unit_price"
        ] = "55.00"

        self.fixture.state["orders"][0][
            "total_amount"
        ] = "110.00"

        self.fixture.state["payments"][0][
            "amount"
        ] = "110.00"

        for event in self.fixture.events[:2]:

            event["payload"]["items"][0][
                "unitPrice"
            ] = "55.00"

        self.fixture.events[0]["payload"][
            "totalAmount"
        ] = "110.00"

        self.fixture.events[1]["payload"][
            "amount"
        ] = "110.00"

        self.assertEqual(
            self.state_verdict(), "NO_ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_pay03_payment_mismatch(self):

        self.fixture.state["payments"][0][
            "amount"
        ] = "110.00"

        self.fixture.events[1]["payload"][
            "amount"
        ] = "110.00"

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_wrong_reservation_quantity(self):

        self.fixture.state["reservations"][0][
            "quantity"
        ] = 3

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_correct_shipment_compensation(self):

        self.fixture.shipment_failure()

        self.assertEqual(
            self.state_verdict(), "NO_ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_missing_inventory_compensation(self):

        self.fixture.shipment_failure()

        self.fixture.state["reservations"] = [{
            "product_id": "P100",
            "quantity": 2
        }]

        self.fixture.events = [
            event
            for event in self.fixture.events
            if event["event_type"] != "InventoryReleased"
        ]

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_missing_payment_compensation(self):

        self.fixture.shipment_failure()

        self.fixture.state["payments"][0][
            "status"
        ] = "AUTHORIZED"

        self.fixture.events = [
            event
            for event in self.fixture.events
            if event["event_type"] != "PaymentRefunded"
        ]

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_legitimate_payment_decline(self):

        state = self.fixture.state

        state["orders"][0]["status"] = "CANCELLED"
        state["payments"][0]["status"] = "FAILED"
        state["reservations"] = []
        state["shipments"] = []

        self.fixture.events = [
            self.fixture.events[0],
            self.fixture.event("PaymentFailed")
        ]

        self.assertEqual(
            self.state_verdict(), "NO_ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_legitimate_out_of_stock(self):

        state = self.fixture.state

        state["orders"][0]["status"] = "CANCELLED"
        state["payments"][0]["status"] = "REFUNDED"
        state["reservations"] = []
        state["shipments"] = []

        self.fixture.events = self.fixture.events[:2] + [
            self.fixture.event("OutOfStock"),
            self.fixture.event(
                "PaymentRefunded",
                paymentId="payment-1"
            )
        ]

        self.assertEqual(
            self.state_verdict(), "NO_ALERT"
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_missing_order(self):

        self.fixture.state["orders"] = []

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

    def test_missing_shipment_event(self):

        self.fixture.events.pop()

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_identical_event_redelivery(self):

        self.fixture.events.append(
            copy.deepcopy(self.fixture.events[0])
        )

        self.assertEqual(
            self.event_verdict(), "NO_ALERT"
        )

    def test_duplicate_logical_event(self):

        self.fixture.events.append(
            self.fixture.event("InventoryReserved")
        )

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )

    def test_conflicting_event_identity(self):

        duplicate = copy.deepcopy(
            self.fixture.events[1]
        )

        duplicate["payload"]["amount"] = "110.00"

        self.fixture.events.append(duplicate)

        self.assertEqual(
            self.event_verdict(), "INCONCLUSIVE"
        )

    def test_legitimate_processing_delay(self):

        self.fixture.state["orders"][0][
            "status"
        ] = "PAID"

        self.fixture.events = self.fixture.events[:2]

        self.assertEqual(
            self.state_verdict(final=False),
            "INCONCLUSIVE"
        )

        self.assertEqual(
            self.event_verdict(final=False),
            "INCONCLUSIVE"
        )

    def test_unavailable_state(self):

        self.assertEqual(
            self.state_verdict(ready=False),
            "INCONCLUSIVE"
        )

    def test_unavailable_events(self):

        self.assertEqual(
            self.event_verdict(ready=False),
            "INCONCLUSIVE"
        )

    def test_malformed_payment_amount(self):

        self.fixture.state["payments"][0][
            "amount"
        ] = "invalid"

        self.assertEqual(
            self.state_verdict(), "ALERT"
        )

    def test_missing_authorization_amount(self):

        del self.fixture.events[1]["payload"]["amount"]

        self.assertEqual(
            self.event_verdict(), "ALERT"
        )


if __name__ == "__main__":
    unittest.main()
