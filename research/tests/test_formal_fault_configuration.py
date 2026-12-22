
import json
import tempfile
import unittest
import uuid

from pathlib import Path
from unittest.mock import patch

from experiments import environment


class FormalFaultConfigurationTest(unittest.TestCase):

    def setUp(self):
        self.customer = str(uuid.uuid4())

    def configure(self, scenario, **parameters):

        with tempfile.TemporaryDirectory() as tmp:

            directory = Path(tmp)
            configurations = {}

            def fake_compose(*args, **kwargs):
                override = kwargs.get("override")

                if override:
                    document = json.loads(
                        Path(override).read_text()
                    )

                    for service, config in document["services"].items():
                        configurations[service] = json.loads(
                            config["environment"][
                                "SPRING_APPLICATION_JSON"
                            ]
                        )

                return ""

            with (
                patch.object(
                    environment,
                    "verify_clean_configuration"
                ),
                patch.object(
                    environment,
                    "wait_healthy"
                ),
                patch.object(
                    environment,
                    "compose",
                    side_effect=fake_compose
                ),
                patch.object(
                    environment,
                    "spring_config",
                    side_effect=lambda service:
                        configurations[service]
                )
            ):

                if scenario in environment.CANCELLATION_SCENARIOS:
                    environment.configure_cancellation(
                        scenario, directory, **parameters
                    )
                else:
                    environment.configure_fault(
                        scenario,
                        self.customer,
                        directory,
                        **parameters
                    )

            return configurations

    def test_pay00_control(self):
        config = self.configure("PAY-00")
        fault = config["payment-service"]["research"]["payment-fault"]
        self.assertFalse(fault["enabled"])

    def test_pay01_total_delta(self):
        config = self.configure(
            "PAY-01", quantity=5, monetary_delta="25.00"
        )
        fault = config["order-service"]["research"]["fault"]
        self.assertEqual(fault["total-delta"], "25.00")
        self.assertEqual(fault["customer-id"], self.customer)

    def test_pay02_price_delta(self):
        config = self.configure(
            "PAY-02", quantity=3, monetary_delta="1.00"
        )
        fault = config["order-service"]["research"]["fault"]
        self.assertEqual(fault["unit-price-delta"], "1.00")

    def test_pay03_payment_delta(self):
        config = self.configure(
            "PAY-03", quantity=4, monetary_delta="5.00"
        )
        fault = config["payment-service"]["research"]["payment-fault"]
        self.assertTrue(fault["enabled"])
        self.assertEqual(fault["amount-delta"], "5.00")
        self.assertEqual(fault["customer-id"], self.customer)

    def test_inv01_reservation_delta(self):
        config = self.configure(
            "INV-01", quantity=5, quantity_delta=2
        )
        fault = config["inventory-service"]["research"]["inventory-fault"]
        self.assertEqual(fault["target-quantity"], 5)
        self.assertEqual(fault["quantity-delta"], 2)

    def test_inv02_propagated_quantity(self):
        config = self.configure(
            "INV-02", quantity=4, quantity_delta=2
        )
        fault = config["order-service"]["research"]["fault"]
        self.assertEqual(fault["quantity-delta"], 2)
        self.assertEqual(fault["customer-id"], self.customer)

    def test_cmp01_compensation(self):
        config = self.configure("CMP-01", quantity=5)
        fault = config["inventory-service"]["research"]["inventory-fault"]
        self.assertTrue(fault["enabled"])
        self.assertEqual(fault["target-quantity"], 5)
        self.assertEqual(
            config["shipping-service"]["shipping"]["failure-rate"],
            1.0
        )

    def test_ctrl01_legitimate_cancellation(self):
        config = self.configure("CTRL-01", quantity=4)
        fault = config["inventory-service"]["research"]["inventory-fault"]
        self.assertFalse(fault["enabled"])
        self.assertEqual(
            config["shipping-service"]["shipping"]["failure-rate"],
            1.0
        )

    def test_ctrl02_legitimate_delay(self):
        config = self.configure("CTRL-02", quantity=5)
        self.assertEqual(
            config["shipping-service"]["research"]["shipping-delay-ms"],
            25000
        )
        self.assertEqual(
            config["shipping-service"]["shipping"]["failure-rate"],
            0.0
        )

    def test_invalid_target_quantity(self):
        for quantity in (0, 1, 6, -1, True):
            with self.subTest(quantity=quantity):
                with self.assertRaises(ValueError):
                    environment.validate_fault_parameters(
                        quantity, "10.00", 1
                    )

    def test_invalid_monetary_delta(self):
        for delta in ("0", "-1", "1.001", "100"):
            with self.subTest(delta=delta):
                with self.assertRaises(ValueError):
                    environment.validate_fault_parameters(
                        2, delta, 1
                    )

    def test_invalid_quantity_delta(self):
        for delta in (-1, 0, 3, True):
            with self.subTest(delta=delta):
                with self.assertRaises(ValueError):
                    environment.validate_fault_parameters(
                        2, "10.00", delta
                    )

    def test_pilot_defaults_preserved(self):
        cases = [
            ("PAY-01", "order-service", "fault",
             "total-delta", "10.00"),
            ("PAY-02", "order-service", "fault",
             "unit-price-delta", "5.00"),
            ("PAY-03", "payment-service", "payment-fault",
             "amount-delta", "10.00"),
            ("INV-01", "inventory-service", "inventory-fault",
             "target-quantity", 2),
            ("INV-02", "order-service", "fault",
             "quantity-delta", 1)
        ]

        for scenario, service, group, key, expected in cases:
            with self.subTest(scenario=scenario):
                config = self.configure(scenario)
                self.assertEqual(
                    config[service]["research"][group][key],
                    expected
                )


if __name__ == "__main__":
    unittest.main()
