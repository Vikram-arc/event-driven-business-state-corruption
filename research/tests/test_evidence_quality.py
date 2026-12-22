import unittest
import uuid

from experiments.evidence_quality import evaluate


class EvidenceQualityTests(unittest.TestCase):

    def setUp(self):

        self.order_id = str(uuid.uuid4())

        self.state = {
            "order_id": self.order_id,
            "collection_started_at":
                "2026-12-15T22:00:00+00:00",
            "collection_finished_at":
                "2026-12-15T22:00:01+00:00",
            "orders": [{
                "id": self.order_id,
                "status": "CONFIRMED"
            }],
            "order_items": [{
                "order_id": self.order_id
            }],
            "payments": [{
                "order_id": self.order_id
            }],
            "reservations": [{
                "order_id": self.order_id
            }],
            "shipments": [{
                "order_id": self.order_id
            }]
        }

        self.events = [{
            "order_id": self.order_id,
            "event_type": "OrderCreated",
            "payload": {}
        }]

        self.summary = {
            "complete": True,
            "decode_errors": 0,
            "collection_errors": [],
            "partitions_inspected": 12,
            "incomplete_partitions": []
        }

    def result(self):
        return evaluate(
            self.state,
            self.events,
            self.summary
        )

    def test_successful_workflow(self):
        self.assertEqual(
            self.result()["verdict"], "READY"
        )

    def test_cancelled_workflow(self):
        self.state["orders"][0]["status"] = "CANCELLED"
        self.state["reservations"] = []
        self.state["shipments"] = []

        self.assertEqual(
            self.result()["verdict"], "READY"
        )

    def test_pending_workflow(self):
        self.state["orders"][0]["status"] = "PENDING"

        self.assertEqual(
            self.result()["verdict"], "READY"
        )

    def test_missing_business_record(self):
        self.state["payments"] = []

        result = self.result()

        self.assertEqual(result["verdict"], "READY")
        self.assertEqual(
            result["record_counts"]["payments"], 0
        )

    def test_missing_order_record(self):
        self.state["orders"] = []

        self.assertEqual(
            self.result()["verdict"], "READY"
        )

    def test_duplicate_business_records(self):
        self.state["payments"].append({
            "order_id": self.order_id
        })

        result = self.result()

        self.assertEqual(result["verdict"], "READY")
        self.assertEqual(
            result["record_counts"]["payments"], 2
        )

    def test_missing_table_evidence(self):
        del self.state["payments"]

        result = self.result()

        self.assertFalse(result["state_ready"])
        self.assertTrue(result["events_ready"])
        self.assertEqual(
            result["verdict"], "INCONCLUSIVE"
        )

    def test_null_table_evidence(self):
        self.state["payments"] = None

        self.assertFalse(
            self.result()["state_ready"]
        )

    def test_missing_business_event(self):
        self.events = []

        self.assertEqual(
            self.result()["verdict"], "READY"
        )

    def test_incomplete_kafka_collection(self):
        self.summary["complete"] = False

        result = self.result()

        self.assertTrue(result["state_ready"])
        self.assertFalse(result["events_ready"])

    def test_kafka_decode_error(self):
        self.summary["decode_errors"] = 1

        self.assertFalse(
            self.result()["events_ready"]
        )

    def test_partition_coverage_gap(self):
        self.summary["partitions_inspected"] = 11

        self.assertFalse(
            self.result()["events_ready"]
        )

    def test_record_correlation_mismatch(self):
        self.state["payments"][0]["order_id"] = (
            str(uuid.uuid4())
        )

        self.assertFalse(
            self.result()["state_ready"]
        )

    def test_unrelated_events_excluded(self):
        self.events.append({
            "order_id": str(uuid.uuid4()),
            "event_type": "PaymentAuthorized",
            "payload": {}
        })

        result = self.result()

        self.assertEqual(
            result["event_counts"],
            {"OrderCreated": 1}
        )

    def test_missing_collection_metadata(self):
        del self.state["collection_finished_at"]

        self.assertFalse(
            self.result()["state_ready"]
        )


if __name__ == "__main__":
    unittest.main()
