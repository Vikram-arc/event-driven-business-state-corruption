import unittest

from experiments.detector_eligibility import (
    evaluate,
    REQUIREMENTS
)


class DetectorEligibilityTests(unittest.TestCase):

    def setUp(self):

        self.evidence = {
            "operational": True,
            "state": True,
            "events": True,
            "intent": True
        }

    def test_complete_evidence_all_detectors(self):

        for detector in REQUIREMENTS:

            result = evaluate(
                detector,
                self.evidence,
                True,
                "NO_ALERT"
            )

            self.assertEqual(
                result["classification"],
                "COMPLETE"
            )

            self.assertTrue(
                result["complete_evidence_eligible"]
            )

    def test_d2_does_not_require_events(self):

        result = evaluate(
            "D2",
            {"state": True},
            True,
            "NO_ALERT"
        )

        self.assertTrue(
            result["complete_evidence_eligible"]
        )

    def test_d3_does_not_require_state(self):

        result = evaluate(
            "D3",
            {"events": True},
            True,
            "NO_ALERT"
        )

        self.assertTrue(
            result["complete_evidence_eligible"]
        )

    def test_d4_does_not_require_intent(self):

        result = evaluate(
            "D4",
            {"state": True, "events": True},
            True,
            "NO_ALERT"
        )

        self.assertTrue(
            result["complete_evidence_eligible"]
        )

    def test_d5_requires_intent(self):

        result = evaluate(
            "D5",
            {"state": True, "events": True},
            True,
            "INCONCLUSIVE"
        )

        self.assertEqual(
            result["classification"],
            "PARTIAL"
        )

        self.assertEqual(
            result["missing_evidence"],
            ["intent"]
        )

    def test_partial_evidence_alert_preserved(self):

        result = evaluate(
            "D4",
            {"state": True},
            True,
            "ALERT"
        )

        self.assertEqual(
            result["effective_verdict"],
            "ALERT"
        )

        self.assertFalse(
            result["complete_evidence_eligible"]
        )

        self.assertFalse(
            result["policy_violation"]
        )

    def test_partial_evidence_no_alert_rejected(self):

        result = evaluate(
            "D4",
            {"state": True},
            True,
            "NO_ALERT"
        )

        self.assertTrue(
            result["policy_violation"]
        )

        self.assertEqual(
            result["effective_verdict"],
            "INCONCLUSIVE"
        )

    def test_unavailable_evidence(self):

        result = evaluate(
            "D2",
            {},
            True,
            "INCONCLUSIVE"
        )

        self.assertEqual(
            result["classification"],
            "UNAVAILABLE"
        )

    def test_alert_without_evidence_rejected(self):

        result = evaluate(
            "D2",
            {},
            True,
            "ALERT"
        )

        self.assertTrue(
            result["policy_violation"]
        )

    def test_before_deadline(self):

        result = evaluate(
            "D5",
            self.evidence,
            False,
            "INCONCLUSIVE"
        )

        self.assertEqual(
            result["classification"],
            "NOT_DUE"
        )

    def test_premature_verdict_rejected(self):

        for verdict in ["ALERT", "NO_ALERT"]:

            result = evaluate(
                "D5",
                self.evidence,
                False,
                verdict
            )

            self.assertTrue(
                result["policy_violation"]
            )

    def test_complete_but_inconclusive(self):

        result = evaluate(
            "D3",
            self.evidence,
            True,
            "INCONCLUSIVE"
        )

        self.assertEqual(
            result["classification"],
            "COMPLETE"
        )

        self.assertEqual(
            result["effective_verdict"],
            "INCONCLUSIVE"
        )

    def test_invalid_detector(self):

        with self.assertRaises(ValueError):

            evaluate(
                "D6",
                self.evidence,
                True,
                "ALERT"
            )

    def test_invalid_verdict(self):

        with self.assertRaises(ValueError):

            evaluate(
                "D2",
                self.evidence,
                True,
                "CORRECT"
            )

    def test_d1_independent_evidence(self):

        result = evaluate(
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
