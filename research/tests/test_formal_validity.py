import unittest

from dataclasses import replace

from experiments.formal_validity import (
    TrialValidity,
    classify
)


class FormalValidityTests(unittest.TestCase):

    def setUp(self):
        self.base = TrialValidity(
            environment_valid=True,
            intent_verified=True,
            submission_outcome="ACCEPTED",
            observation_completed=True,
            fault_activation="ACTIVATED",
            oracle_verdict="CORRUPTED",
            detector_evidence_complete=True
        )

    def evaluate(self, **changes):
        result = classify(replace(self.base, **changes))
        self.assertTrue(result["retain_attempt"])
        return result

    def test_valid_corrupted_transaction(self):
        result = self.evaluate()
        self.assertTrue(result["execution_valid"])
        self.assertTrue(result["ground_truth_eligible"])
        self.assertEqual(
            result["disposition"], "VALID_CORRUPTED"
        )

    def test_activated_fault_without_corruption(self):
        result = self.evaluate(oracle_verdict="CORRECT")
        self.assertTrue(result["execution_valid"])
        self.assertEqual(
            result["disposition"], "VALID_CORRECT"
        )

    def test_corrupted_control_is_retained(self):
        result = self.evaluate(
            fault_activation="NOT_APPLICABLE"
        )
        self.assertTrue(result["ground_truth_eligible"])

    def test_fault_not_activated(self):
        result = self.evaluate(
            fault_activation="NOT_ACTIVATED",
            oracle_verdict="CORRECT"
        )
        self.assertTrue(result["execution_valid"])
        self.assertIn(
            "FAULT_NOT_ACTIVATED", result["flags"]
        )

    def test_unknown_activation(self):
        result = self.evaluate(
            fault_activation="UNKNOWN"
        )
        self.assertTrue(result["execution_valid"])
        self.assertIn(
            "FAULT_ACTIVATION_UNKNOWN", result["flags"]
        )

    def test_inconclusive_oracle(self):
        result = self.evaluate(
            oracle_verdict="INCONCLUSIVE"
        )
        self.assertTrue(result["execution_valid"])
        self.assertFalse(result["ground_truth_eligible"])
        self.assertEqual(
            result["disposition"],
            "VALID_ORACLE_INCONCLUSIVE"
        )

    def test_partial_detector_evidence(self):
        result = self.evaluate(
            detector_evidence_complete=False
        )
        self.assertTrue(result["execution_valid"])
        self.assertTrue(result["ground_truth_eligible"])
        self.assertEqual(
            result["disposition"],
            "VALID_PARTIAL_DETECTOR_EVIDENCE"
        )

    def test_unknown_submission(self):
        result = self.evaluate(
            submission_outcome="UNKNOWN"
        )
        self.assertFalse(result["execution_valid"])
        self.assertIn(
            "SUBMISSION_UNKNOWN", result["flags"]
        )

    def test_not_submitted(self):
        result = self.evaluate(
            submission_outcome="NOT_SUBMITTED"
        )
        self.assertFalse(result["execution_valid"])

    def test_invalid_environment(self):
        result = self.evaluate(environment_valid=False)
        self.assertFalse(result["execution_valid"])

    def test_unverified_intent(self):
        result = self.evaluate(intent_verified=False)
        self.assertFalse(result["execution_valid"])

    def test_incomplete_observation(self):
        result = self.evaluate(
            observation_completed=False
        )
        self.assertFalse(result["execution_valid"])

    def test_protocol_deviation(self):
        result = self.evaluate(protocol_deviation=True)
        self.assertFalse(result["execution_valid"])

    def test_multiple_failure_flags_preserved(self):
        result = self.evaluate(
            environment_valid=False,
            submission_outcome="UNKNOWN",
            oracle_verdict="NOT_EVALUATED",
            detector_evidence_complete=False
        )

        for flag in (
            "INVALID_ENVIRONMENT",
            "SUBMISSION_UNKNOWN",
            "ORACLE_UNRESOLVED",
            "PARTIAL_DETECTOR_EVIDENCE"
        ):
            self.assertIn(flag, result["flags"])

    def test_invalid_enum_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate(oracle_verdict="INVALID")


if __name__ == "__main__":
    unittest.main()
