import unittest

from unittest.mock import Mock, patch

from experiments.formal_collection import collect


class FormalCollectionTests(unittest.TestCase):

    def setUp(self):
        self.trial = Mock()
        self.trial.run_id = "test-run"

    @patch("experiments.formal_collection.execute")
    def test_all_collectors_complete(self, execute):

        result = collect(self.trial, "test-order")

        self.assertTrue(
            result["all_collectors_completed"]
        )

        self.assertEqual(execute.call_count, 4)

    @patch("experiments.formal_collection.execute")
    def test_operational_failure_does_not_stop_collection(
        self, execute
    ):

        execute.side_effect = [
            RuntimeError("Prometheus unavailable"),
            None,
            None,
            None
        ]

        result = collect(self.trial, "test-order")

        self.assertFalse(
            result["all_collectors_completed"]
        )

        self.assertEqual(execute.call_count, 4)

        self.assertEqual(
            result["collectors"]["operational"]["status"],
            "FAILED"
        )

        self.assertEqual(
            result["collectors"]["state"]["status"],
            "COMPLETED"
        )

    @patch("experiments.formal_collection.execute")
    def test_kafka_failure_preserves_trace_collection(
        self, execute
    ):

        execute.side_effect = [
            None,
            None,
            RuntimeError("Kafka collection incomplete"),
            None
        ]

        result = collect(self.trial, "test-order")

        self.assertEqual(
            result["collectors"]["events"]["status"],
            "FAILED"
        )

        self.assertEqual(
            result["collectors"]["trace"]["status"],
            "COMPLETED"
        )

        self.assertEqual(execute.call_count, 4)

    @patch("experiments.formal_collection.execute")
    def test_all_failures_retained(self, execute):

        execute.side_effect = RuntimeError(
            "Infrastructure unavailable"
        )

        result = collect(self.trial, "test-order")

        self.assertEqual(execute.call_count, 4)

        for item in result["collectors"].values():
            self.assertEqual(item["status"], "FAILED")
            self.assertIsNotNone(item["error"])

    @patch("experiments.formal_collection.execute")
    def test_collection_duration_recorded(self, execute):

        result = collect(self.trial, "test-order")

        for item in result["collectors"].values():
            self.assertGreaterEqual(
                item["elapsed_seconds"], 0
            )

    @patch("experiments.formal_collection.execute")
    def test_summary_persisted(self, execute):

        result = collect(self.trial, "test-order")

        self.trial.save.assert_called_once_with(
            "formal-collection-summary.json",
            result
        )


if __name__ == "__main__":
    unittest.main()
