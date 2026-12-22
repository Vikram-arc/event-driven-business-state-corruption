import copy
import json
import unittest

import test_business_oracle


class OracleRobustnessTests(unittest.TestCase):

    def setUp(self):

        self.fixture = test_business_oracle.BusinessOracleTests()
        self.fixture.setUp()

    def assert_failure(self, identifier):

        result = self.fixture.result()

        self.assertEqual(
            result["verdict"], "CORRUPTED"
        )

        failures = {
            check["id"]
            for check in result["checks"]
            if check["verdict"] == "FAIL"
        }

        self.assertIn(identifier, failures)

    def test_malformed_payment_amount(self):

        self.fixture.state["payments"][0]["amount"] = (
            "invalid"
        )

        self.assert_failure("B07")

    def test_nonfinite_payment_amount(self):

        for amount in ["NaN", "Infinity", "-Infinity"]:

            with self.subTest(amount=amount):

                self.fixture.state["payments"][0][
                    "amount"
                ] = amount

                self.assert_failure("B07")

    def test_missing_authorization_amount(self):

        del self.fixture.events[1]["payload"]["amount"]

        self.assert_failure("E04")

    def test_missing_order_created_total(self):

        del self.fixture.events[0]["payload"][
            "totalAmount"
        ]

        self.assert_failure("E03")

    def test_malformed_order_total(self):

        self.fixture.state["orders"][0][
            "total_amount"
        ] = "invalid"

        self.assert_failure("B05")

    def test_conflicting_event_identity(self):

        duplicate = copy.deepcopy(
            self.fixture.events[1]
        )

        duplicate["payload"]["amount"] = "110.00"

        self.fixture.events.append(duplicate)

        self.assertEqual(
            self.fixture.result()["verdict"],
            "INCONCLUSIVE"
        )

    def test_invalid_reservation_quantities(self):

        for quantity in [True, False, 0, -1, 1.5, "2"]:

            with self.subTest(quantity=quantity):

                self.fixture.state["reservations"][0][
                    "quantity"
                ] = quantity

                self.assert_failure("B09")

    def test_boolean_quantity_equal_to_one(self):

        self.fixture.intent["request"]["items"][0][
            "quantity"
        ] = 1

        self.fixture.state["reservations"][0][
            "quantity"
        ] = True

        self.assert_failure("B09")

    def test_missing_order(self):

        self.fixture.state["orders"] = []

        self.assert_failure("B01")

    def test_nonterminal_at_deadline(self):

        self.fixture.state["orders"][0]["status"] = (
            "PAID"
        )

        self.assert_failure("B03")

    def test_correct_result_json_serialization(self):

        result = self.fixture.result()

        encoded = json.dumps(
            result,
            allow_nan=False
        )

        decoded = json.loads(encoded)

        self.assertEqual(
            decoded["verdict"], "CORRECT"
        )

        self.assertEqual(
            decoded["oracle_version"], "2.1"
        )

    def test_corrupted_result_json_serialization(self):

        self.fixture.state["payments"][0]["amount"] = (
            "110.00"
        )

        result = self.fixture.result()

        decoded = json.loads(
            json.dumps(result, allow_nan=False)
        )

        self.assertEqual(
            decoded["verdict"], "CORRUPTED"
        )

        check = next(
            item for item in decoded["checks"]
            if item["id"] == "B07"
        )

        self.assertEqual(check["expected"], "100.00")
        self.assertEqual(check["observed"], "110.00")


