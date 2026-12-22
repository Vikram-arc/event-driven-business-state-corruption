import copy
import json
import unittest

import test_business_oracle

from detectors.state_detector import evaluate as d2
from detectors.event_detector import evaluate as d3
from detectors.combined_detector import evaluate as d4
from detectors.intent_detector import evaluate as d5


class CombinedDetectorTests(unittest.TestCase):

    def setUp(self):

        self.fixture = (
            test_business_oracle.BusinessOracleTests()
        )

        self.fixture.setUp()

    def combined(
        self,
        state_ready=True,
        events_ready=True,
        final_due=True
    ):

        return d4(
            self.fixture.state,
            self.fixture.events,
            self.fixture.order_id,
            state_ready,
            events_ready,
            final_due
        )

    def intent(
        self,
        state_ready=True,
        events_ready=True,
        intent_ready=True,
        final_due=True
    ):

        return d5(
            self.fixture.intent["request"],
            self.fixture.state,
            self.fixture.events,
            self.fixture.order_id,
            state_ready,
            events_ready,
            intent_ready,
            final_due
        )

    def assert_verdicts(self, combined, intent):

        self.assertEqual(
            self.combined()["verdict"],
            combined
        )

        self.assertEqual(
            self.intent()["verdict"],
            intent
        )

    def change_state_price(self):

        state = self.fixture.state

        state["order_items"][0]["unit_price"] = "55.00"
        state["orders"][0]["total_amount"] = "110.00"
        state["payments"][0]["amount"] = "110.00"

    def change_event_price(self):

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

    def test_correct_success(self):

        self.assert_verdicts(
            "NO_ALERT", "NO_ALERT"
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

        self.assert_verdicts("ALERT", "ALERT")

    def test_pay02_propagated_price(self):

        self.change_state_price()
        self.change_event_price()

        self.assert_verdicts(
            "NO_ALERT", "ALERT"
        )

    def test_pay03_payment_mismatch(self):

        self.fixture.state["payments"][0][
            "amount"
        ] = "110.00"

        self.fixture.events[1]["payload"][
            "amount"
        ] = "110.00"

        self.assert_verdicts("ALERT", "ALERT")

    def test_cross_source_disagreement(self):

        self.change_state_price()

        self.assertEqual(
            d2(
                self.fixture.state,
                True, True
            )["verdict"],
            "NO_ALERT"
        )

        self.assertEqual(
            d3(
                self.fixture.events,
                self.fixture.order_id,
                True, True
            )["verdict"],
            "NO_ALERT"
        )

        self.assert_verdicts("ALERT", "ALERT")

    def test_payment_identity_mismatch(self):

        self.fixture.events[1]["payload"][
            "paymentId"
        ] = "different-payment"

        self.assert_verdicts("ALERT", "ALERT")

    def test_shipment_identity_mismatch(self):

        self.fixture.events[-1]["payload"][
            "shipmentId"
        ] = "different-shipment"

        self.assert_verdicts("ALERT", "ALERT")

    def test_propagated_customer_corruption(self):

        self.fixture.state["orders"][0][
            "customer_id"
        ] = "different-customer"

        self.fixture.events[0]["payload"][
            "customerId"
        ] = "different-customer"

        self.assert_verdicts(
            "NO_ALERT", "ALERT"
        )

    def test_propagated_quantity_corruption(self):

        state = self.fixture.state

        state["order_items"][0]["quantity"] = 3
        state["reservations"][0]["quantity"] = 3

        state["orders"][0]["total_amount"] = "150.00"
        state["payments"][0]["amount"] = "150.00"

        for event in self.fixture.events[:2]:

            event["payload"]["items"][0][
                "quantity"
            ] = 3

        self.fixture.events[0]["payload"][
            "totalAmount"
        ] = "150.00"

        self.fixture.events[1]["payload"][
            "amount"
        ] = "150.00"

        self.assert_verdicts(
            "NO_ALERT", "ALERT"
        )

    def test_correct_shipment_compensation(self):

        self.fixture.shipment_failure()

        self.assert_verdicts(
            "NO_ALERT", "NO_ALERT"
        )

    def test_missing_inventory_compensation(self):

        self.fixture.shipment_failure()

        self.fixture.state["reservations"] = [{
            "product_id": "P100",
            "quantity": 2
        }]

        self.assert_verdicts("ALERT", "ALERT")

    def test_missing_event_evidence(self):

        self.assertEqual(
            self.combined(
                events_ready=False
            )["verdict"],
            "INCONCLUSIVE"
        )

    def test_missing_state_evidence(self):

        self.assertEqual(
            self.combined(
                state_ready=False
            )["verdict"],
            "INCONCLUSIVE"
        )

    def test_missing_intent_evidence(self):

        self.assertEqual(
            self.intent(
                intent_ready=False
            )["verdict"],
            "INCONCLUSIVE"
        )

    def test_partial_evidence_with_violation(self):

        self.fixture.state["payments"][0][
            "amount"
        ] = "110.00"

        self.assertEqual(
            self.combined(
                events_ready=False
            )["verdict"],
            "ALERT"
        )

        self.assertEqual(
            self.intent(
                events_ready=False
            )["verdict"],
            "ALERT"
        )

    def test_before_deadline(self):

        self.assertEqual(
            self.combined(
                final_due=False
            )["verdict"],
            "INCONCLUSIVE"
        )

        self.assertEqual(
            self.intent(
                final_due=False
            )["verdict"],
            "INCONCLUSIVE"
        )

    def test_inputs_not_modified(self):

        before = copy.deepcopy((
            self.fixture.intent,
            self.fixture.state,
            self.fixture.events
        ))

        self.combined()
        self.intent()

        self.assertEqual(
            before,
            (
                self.fixture.intent,
                self.fixture.state,
                self.fixture.events
            )
        )

    def test_json_serialization(self):

        for result in [
            self.combined(),
            self.intent()
        ]:

            json.dumps(result, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
