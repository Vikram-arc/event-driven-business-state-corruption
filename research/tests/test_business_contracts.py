import unittest

from oracle.business_contracts import (
    get_contract,
    expected_reservations,
    expected_stock,
    expected_event_counts
)


class BusinessContractTests(unittest.TestCase):

    def setUp(self):

        self.stock = {
            "P100": 78,
            "P200": 5
        }

        self.quantities = {
            "P100": 2
        }

    def test_success_contract(self):

        contract = get_contract("SUCCESS")

        self.assertEqual(
            contract.order_status, "CONFIRMED"
        )

        self.assertEqual(
            contract.payment_status, "AUTHORIZED"
        )

        self.assertEqual(
            contract.shipment_status, "CREATED"
        )

        self.assertEqual(
            expected_reservations(
                contract, self.quantities
            ),
            {"P100": 2}
        )

    def test_success_stock(self):

        result = expected_stock(
            get_contract("SUCCESS"),
            self.stock,
            self.quantities
        )

        self.assertEqual(
            result,
            {"P100": 76, "P200": 5}
        )

    def test_payment_declined(self):

        contract = get_contract("PAYMENT_DECLINED")

        self.assertEqual(
            contract.order_status, "CANCELLED"
        )

        self.assertEqual(
            contract.payment_status, "FAILED"
        )

        self.assertIsNone(contract.shipment_status)

        self.assertEqual(
            expected_reservations(
                contract, self.quantities
            ),
            {}
        )

        self.assertEqual(
            expected_stock(
                contract, self.stock, self.quantities
            ),
            self.stock
        )

    def test_out_of_stock(self):

        contract = get_contract("OUT_OF_STOCK")

        self.assertEqual(
            contract.payment_status, "REFUNDED"
        )

        self.assertIsNone(contract.shipment_status)

        self.assertEqual(
            expected_stock(
                contract,
                self.stock,
                {"P200": 50}
            ),
            self.stock
        )

    def test_shipment_failure(self):

        contract = get_contract("SHIPMENT_FAILED")

        self.assertEqual(
            contract.order_status, "CANCELLED"
        )

        self.assertEqual(
            contract.payment_status, "REFUNDED"
        )

        self.assertEqual(
            contract.shipment_status, "FAILED"
        )

        self.assertEqual(
            expected_reservations(
                contract, self.quantities
            ),
            {}
        )

        self.assertEqual(
            expected_stock(
                contract, self.stock, self.quantities
            ),
            self.stock
        )

    def test_success_event_counts(self):

        counts = expected_event_counts(
            get_contract("SUCCESS")
        )

        self.assertEqual(counts["OrderCreated"], 1)
        self.assertEqual(counts["OrderShipped"], 1)
        self.assertEqual(counts["PaymentRefunded"], 0)
        self.assertEqual(counts["InventoryReleased"], 0)

    def test_declined_event_counts(self):

        counts = expected_event_counts(
            get_contract("PAYMENT_DECLINED")
        )

        self.assertEqual(counts["PaymentFailed"], 1)
        self.assertEqual(counts["PaymentAuthorized"], 0)
        self.assertEqual(counts["InventoryReserved"], 0)

    def test_out_of_stock_event_counts(self):

        counts = expected_event_counts(
            get_contract("OUT_OF_STOCK")
        )

        self.assertEqual(counts["OutOfStock"], 1)
        self.assertEqual(counts["PaymentRefunded"], 1)
        self.assertEqual(counts["InventoryReserved"], 0)
        self.assertEqual(counts["InventoryReleased"], 0)

    def test_shipment_failure_event_counts(self):

        counts = expected_event_counts(
            get_contract("SHIPMENT_FAILED")
        )

        self.assertEqual(counts["ShipmentFailed"], 1)
        self.assertEqual(counts["PaymentRefunded"], 1)
        self.assertEqual(counts["InventoryReleased"], 1)
        self.assertEqual(counts["OrderShipped"], 0)

    def test_multiple_products(self):

        result = expected_stock(
            get_contract("SUCCESS"),
            self.stock,
            {"P100": 2, "P200": 3}
        )

        self.assertEqual(
            result,
            {"P100": 76, "P200": 2}
        )

    def test_missing_initial_stock(self):

        with self.assertRaises(ValueError):

            expected_stock(
                get_contract("SUCCESS"),
                self.stock,
                {"P999": 1}
            )

    def test_invalid_quantity(self):

        for quantity in [0, -1, 1.5, True]:

            with self.subTest(quantity=quantity):

                with self.assertRaises(ValueError):

                    expected_stock(
                        get_contract("SUCCESS"),
                        self.stock,
                        {"P100": quantity}
                    )

    def test_insufficient_stock_for_success(self):

        with self.assertRaises(ValueError):

            expected_stock(
                get_contract("SUCCESS"),
                self.stock,
                {"P200": 50}
            )

    def test_unknown_outcome(self):

        with self.assertRaises(ValueError):

            get_contract("UNKNOWN")

    def test_inputs_not_modified(self):

        before = dict(self.stock)
        quantities = dict(self.quantities)

        expected_stock(
            get_contract("SUCCESS"),
            self.stock,
            self.quantities
        )

        self.assertEqual(self.stock, before)
        self.assertEqual(self.quantities, quantities)


if __name__ == "__main__":
    unittest.main()
