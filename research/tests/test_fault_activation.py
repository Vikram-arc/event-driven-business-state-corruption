import unittest

from experiments.fault_activation import evaluate


ORDER = "12345678-1234-4234-8234-123456789abc"
OTHER = "87654321-4321-4321-8321-987654321abc"


def marker(scenario, field, before, after, order_id=ORDER):
    return (
        f"RESEARCH_FAULT_ACTIVATED scenario={scenario} "
        f"orderId={order_id} field={field} "
        f"before={before} after={after}"
    )


class FaultActivationTests(unittest.TestCase):

    def test_order_total(self):
        result = evaluate(
            "PAY-01", ORDER,
            marker("PAY-01", "orderTotal", "100", "125"),
            monetary_delta="25"
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_unit_price(self):
        result = evaluate(
            "PAY-02", ORDER,
            marker("PAY-02", "unitPrice", "75.25", "76.25"),
            monetary_delta="1"
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_payment_amount(self):
        result = evaluate(
            "PAY-03", ORDER,
            marker("PAY-03", "paymentAmount", "100", "110")
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_inventory_quantity(self):
        result = evaluate(
            "INV-01", ORDER,
            marker("INV-01", "reservationQuantity", 5, 7),
            quantity=5,
            quantity_delta=2
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_propagated_quantity(self):
        result = evaluate(
            "INV-02", ORDER,
            marker("INV-02", "quantity", 3, 4),
            quantity=3
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_compensation(self):
        result = evaluate(
            "CMP-01", ORDER,
            marker("CMP-01", "inventoryRelease", 4, 0),
            quantity=4
        )
        self.assertEqual(result["status"], "ACTIVATED")

    def test_wrong_magnitude(self):
        result = evaluate(
            "PAY-03", ORDER,
            marker("PAY-03", "paymentAmount", 100, 115)
        )
        self.assertEqual(result["status"], "UNKNOWN")

    def test_unrelated_order_ignored(self):
        result = evaluate(
            "PAY-03", ORDER,
            marker("PAY-03", "paymentAmount", 100, 110, OTHER)
        )
        self.assertEqual(result["status"], "NOT_ACTIVATED")

    def test_missing_activation(self):
        result = evaluate("PAY-01", ORDER, "")
        self.assertEqual(result["status"], "NOT_ACTIVATED")

    def test_incomplete_collection(self):
        result = evaluate(
            "PAY-01", ORDER, "",
            collection_complete=False
        )
        self.assertEqual(result["status"], "UNKNOWN")

    def test_controls(self):
        for scenario in ["PAY-00", "CTRL-01", "CTRL-02"]:
            with self.subTest(scenario=scenario):
                result = evaluate(scenario, ORDER, "")
                self.assertEqual(
                    result["status"], "NOT_APPLICABLE"
                )

    def test_unexpected_control_activation(self):
        result = evaluate(
            "PAY-00", ORDER,
            marker("PAY-01", "orderTotal", 100, 110)
        )
        self.assertEqual(result["status"], "UNKNOWN")

    def test_unexpected_scenario(self):
        result = evaluate(
            "PAY-01", ORDER,
            marker("PAY-03", "paymentAmount", 100, 110)
        )
        self.assertEqual(result["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
