import unittest

from uuid import uuid4

from experiments.evaluation_v3 import evaluate_inputs


class MissingEventEvidenceTests(unittest.TestCase):

    def setUp(self):

        self.order_id = str(uuid4())

        self.summary = {
            "complete": True,
            "decode_errors": 0,
            "collection_errors": [],
            "incomplete_partitions": [],
            "partitions_inspected": 12
        }

    def evaluate(self, events, summary):

        return evaluate_inputs(
            order_id=self.order_id,
            intent=None,
            intent_verified=False,
            expected_outcome="SUCCESS",
            state=None,
            events=events,
            kafka_summary=summary,
            operational_before=None,
            operational_after=None,
            trace=None,
            observation={
                "final_evaluation_due": True
            },
            stock_isolated=False
        )

    def test_missing_events_with_complete_summary(self):

        result = self.evaluate(None, self.summary)

        self.assertFalse(
            result["evidence_readiness"]["events"]
        )

        self.assertEqual(
            result["detector_verdicts"]["D3"],
            "INCONCLUSIVE"
        )

        self.assertEqual(
            result["oracle_verdict"],
            "INCONCLUSIVE"
        )

    def test_malformed_event_collection(self):

        result = self.evaluate(
            {"invalid": "structure"},
            self.summary
        )

        self.assertFalse(
            result["evidence_readiness"]["events"]
        )

    def test_valid_empty_event_collection(self):

        result = self.evaluate([], self.summary)

        self.assertTrue(
            result["evidence_readiness"]["events"]
        )

    def test_missing_collection_summary(self):

        result = self.evaluate([], None)

        self.assertFalse(
            result["evidence_readiness"]["events"]
        )

    def test_malformed_collection_summary(self):

        result = self.evaluate([], "invalid")

        self.assertFalse(
            result["evidence_readiness"]["events"]
        )

    def test_incomplete_collection(self):

        summary = {
            **self.summary,
            "complete": False
        }

        result = self.evaluate([], summary)

        self.assertFalse(
            result["evidence_readiness"]["events"]
        )

    def test_missing_events_detector_eligibility(self):

        result = self.evaluate(None, self.summary)

        for detector in ("D3", "D4", "D5"):

            self.assertFalse(
                result["detector_eligibility"][detector]
                ["complete_evidence_eligible"]
            )


if __name__ == "__main__":
    unittest.main()
