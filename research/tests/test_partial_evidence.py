import unittest

from experiments.evidence_quality import evaluate as quality
from experiments.detector_eligibility import evaluate as eligibility


ORDER = "12345678-1234-4234-8234-123456789abc"
OTHER = "87654321-4321-4321-8321-987654321abc"


def complete_state():
    return {
        "order_id": ORDER,
        "orders": [{"id": ORDER}],
        "order_items": [],
        "payments": [],
        "reservations": [],
        "shipments": [],
        "collection_started_at": "2026-12-17T12:00:00Z",
        "collection_finished_at": "2026-12-17T12:00:01Z"
    }


def complete_kafka():
    return {
        "complete": True,
        "decode_errors": 0,
        "collection_errors": [],
        "incomplete_partitions": [],
        "partitions_inspected": 12
    }


def event():
    return {
        "order_id": ORDER,
        "event_type": "OrderCreated",
        "payload": {
            "orderId": ORDER,
            "eventId": "event-001"
        }
    }


class PartialEvidenceTests(unittest.TestCase):

    def test_complete_evidence(self):
        result = quality(
            complete_state(),
            [event()],
            complete_kafka(),
            expected_order_id=ORDER
        )

        self.assertTrue(result["state_ready"])
        self.assertTrue(result["events_ready"])

    def test_missing_state_preserves_events(self):
        result = quality(
            {},
            [event()],
            complete_kafka(),
            expected_order_id=ORDER
        )

        self.assertFalse(result["state_ready"])
        self.assertTrue(result["events_ready"])

        self.assertEqual(
            result["event_counts"],
            {"OrderCreated": 1}
        )

    def test_wrong_state_identity_preserves_events(self):
        state = complete_state()
        state["order_id"] = OTHER

        result = quality(
            state,
            [event()],
            complete_kafka(),
            expected_order_id=ORDER
        )

        self.assertFalse(result["state_ready"])
        self.assertTrue(result["events_ready"])

    def test_invalid_order_identity(self):
        result = quality(
            {},
            [event()],
            complete_kafka(),
            expected_order_id="invalid"
        )

        self.assertFalse(result["state_ready"])
        self.assertFalse(result["events_ready"])

    def test_missing_kafka_preserves_state(self):
        result = quality(
            complete_state(),
            [],
            {},
            expected_order_id=ORDER
        )

        self.assertTrue(result["state_ready"])
        self.assertFalse(result["events_ready"])

    def test_legacy_quality_interface(self):
        result = quality(
            complete_state(),
            [event()],
            complete_kafka()
        )

        self.assertEqual(result["verdict"], "READY")

    def test_trace_only_alert_retained(self):
        result = eligibility(
            "D1",
            {"counters": False, "traces": True},
            True,
            "ALERT",
            granular_operational=True
        )

        self.assertEqual(
            result["effective_verdict"], "ALERT"
        )

        self.assertEqual(
            result["classification"], "PARTIAL"
        )

        self.assertFalse(
            result["complete_evidence_eligible"]
        )

    def test_counter_only_alert_retained(self):
        result = eligibility(
            "D1",
            {"counters": True, "traces": False},
            True,
            "ALERT",
            granular_operational=True
        )

        self.assertEqual(
            result["effective_verdict"], "ALERT"
        )

    def test_partial_no_alert_rejected(self):
        result = eligibility(
            "D1",
            {"counters": True, "traces": False},
            True,
            "NO_ALERT",
            granular_operational=True
        )

        self.assertEqual(
            result["effective_verdict"], "INCONCLUSIVE"
        )

        self.assertTrue(result["policy_violation"])

    def test_no_evidence_alert_rejected(self):
        result = eligibility(
            "D1",
            {"counters": False, "traces": False},
            True,
            "ALERT",
            granular_operational=True
        )

        self.assertEqual(
            result["effective_verdict"], "INCONCLUSIVE"
        )

    def test_complete_operational_evidence(self):
        result = eligibility(
            "D1",
            {"counters": True, "traces": True},
            True,
            "NO_ALERT",
            granular_operational=True
        )

        self.assertTrue(
            result["complete_evidence_eligible"]
        )

    def test_legacy_operational_interface(self):
        result = eligibility(
            "D1",
            {"operational": True},
            True,
            "NO_ALERT"
        )

        self.assertTrue(
            result["complete_evidence_eligible"]
        )


if __name__ == "__main__":
    unittest.main()
