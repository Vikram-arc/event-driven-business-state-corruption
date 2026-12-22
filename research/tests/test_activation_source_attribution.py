import unittest

from uuid import uuid4

from experiments.fault_activation import evaluate


class ActivationSourceTests(unittest.TestCase):

    def setUp(self):

        self.order_id = str(uuid4())

        self.marker = (
            "RESEARCH_FAULT_ACTIVATED "
            "scenario=PAY-02 "
            f"orderId={self.order_id} "
            "field=unitPrice "
            "before=75.25 after=85.25"
        )

    def evaluate_logs(self, logs):

        return evaluate(
            "PAY-02",
            self.order_id,
            logs,
            monetary_delta="10.00"
        )

    def test_expected_service(self):

        result = self.evaluate_logs({
            "order-service": self.marker
        })

        self.assertEqual(
            result["status"], "ACTIVATED"
        )

        self.assertTrue(
            result["source_attribution_available"]
        )

    def test_wrong_service(self):

        result = self.evaluate_logs({
            "payment-service": self.marker
        })

        self.assertEqual(
            result["status"], "UNKNOWN"
        )

    def test_conflicting_service_attribution(self):

        result = self.evaluate_logs({
            "order-service": self.marker,
            "inventory-service": self.marker
        })

        self.assertEqual(
            result["status"], "UNKNOWN"
        )

    def test_matching_record_retains_source(self):

        result = self.evaluate_logs({
            "order-service": self.marker
        })

        self.assertEqual(
            result["matching_records"][0]["service"],
            "order-service"
        )

    def test_unrelated_order_ignored(self):

        unrelated = self.marker.replace(
            self.order_id, str(uuid4())
        )

        result = self.evaluate_logs({
            "order-service": self.marker,
            "payment-service": unrelated
        })

        self.assertEqual(
            result["status"], "ACTIVATED"
        )

    def test_legacy_input_identified(self):

        result = self.evaluate_logs(self.marker)

        self.assertFalse(
            result["source_attribution_available"]
        )


if __name__ == "__main__":
    unittest.main()
