import unittest

from copy import deepcopy
from uuid import uuid4

from experiments.stock_isolation import evaluate


class StockIsolationTests(unittest.TestCase):

    def setUp(self):

        self.existing = str(uuid4())
        self.target = str(uuid4())
        self.unrelated = str(uuid4())

        self.before = {
            "orders": [
                {
                    "id": self.existing,
                    "status": "CONFIRMED"
                }
            ],
            "reservations": [
                {
                    "order_id": self.existing,
                    "product_id": "P100",
                    "quantity": 2
                }
            ]
        }

        self.after = deepcopy(self.before)

        self.after["orders"].append({
            "id": self.target,
            "status": "CONFIRMED"
        })

        self.after["reservations"].append({
            "order_id": self.target,
            "product_id": "P100",
            "quantity": 4
        })

    def verify(self):

        return evaluate(
            self.before,
            self.after,
            self.target
        )["verified"]

    def test_isolated_transaction(self):
        self.assertTrue(self.verify())

    def test_corrupted_target_quantity(self):

        self.after["reservations"][-1]["quantity"] = 6

        # Corruption must not invalidate isolation.
        self.assertTrue(self.verify())

    def test_missing_target_reservation(self):

        self.after["reservations"].pop()

        self.assertTrue(self.verify())

    def test_cancelled_target(self):

        self.after["orders"][-1]["status"] = "CANCELLED"
        self.after["reservations"].pop()

        self.assertTrue(self.verify())

    def test_unrelated_new_order(self):

        self.after["orders"].append({
            "id": self.unrelated,
            "status": "CONFIRMED"
        })

        self.assertFalse(self.verify())

    def test_unrelated_reservation_change(self):

        self.after["reservations"][0]["quantity"] = 5

        self.assertFalse(self.verify())

    def test_existing_order_removed(self):

        self.after["orders"].pop(0)

        self.assertFalse(self.verify())

    def test_existing_order_status_changed(self):

        self.after["orders"][0]["status"] = "CANCELLED"

        self.assertFalse(self.verify())

    def test_preexisting_pending_order(self):

        self.before["orders"][0]["status"] = "RESERVED"
        self.after["orders"][0]["status"] = "RESERVED"

        self.assertFalse(self.verify())

    def test_missing_snapshot(self):

        self.before = None

        self.assertFalse(self.verify())

    def test_target_missing(self):

        self.after["orders"].pop()

        self.assertFalse(self.verify())

    def test_duplicate_order(self):

        self.after["orders"].append(
            deepcopy(self.after["orders"][0])
        )

        self.assertFalse(self.verify())


if __name__ == "__main__":
    unittest.main()
