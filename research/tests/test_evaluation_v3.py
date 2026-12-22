import unittest

from unittest.mock import patch

from experiments.evaluation_v3 import evaluate_inputs


ORDER = "12345678-1234-4234-8234-123456789abc"


def inputs():

    return {
        "order_id": ORDER,
        "intent": None,
        "intent_verified": False,
        "expected_outcome": "SUCCESS",
        "state": None,
        "events": None,
        "kafka_summary": None,
        "operational_before": None,
        "operational_after": None,
        "trace": None,
        "observation": {
            "final_evaluation_due": True
        }
    }


class EvaluationV3Tests(unittest.TestCase):

    def test_all_evidence_missing(self):

        result = evaluate_inputs(**inputs())

        self.assertEqual(
            result["oracle_verdict"], "INCONCLUSIVE"
        )

        self.assertEqual(
            set(result["detector_verdicts"].values()),
            {"INCONCLUSIVE"}
        )

    def test_all_detectors_evaluated(self):

        result = evaluate_inputs(**inputs())

        self.assertEqual(
            set(result["detector_results"]),
            {"D1", "D2", "D3", "D4", "D5"}
        )

    def test_trace_only_alert(self):

        data = inputs()

        data["trace"] = {
            "verdict": "ALERT",
            "error_span_count": 1,
            "missing_services": []
        }

        result = evaluate_inputs(**data)

        self.assertEqual(
            result["detector_verdicts"]["D1"],
            "ALERT"
        )

        self.assertEqual(
            result["detector_eligibility"]["D1"]
                  ["classification"],
            "PARTIAL"
        )

    def test_trace_only_no_alert_is_inconclusive(self):

        data = inputs()

        data["trace"] = {
            "verdict": "NO_ALERT",
            "error_span_count": 0,
            "missing_services": []
        }

        result = evaluate_inputs(**data)

        self.assertEqual(
            result["detector_verdicts"]["D1"],
            "INCONCLUSIVE"
        )

    def test_invalid_trace_is_inconclusive(self):

        data = inputs()
        data["trace"] = {"verdict": "ALERT"}

        result = evaluate_inputs(**data)

        self.assertEqual(
            result["detector_verdicts"]["D1"],
            "INCONCLUSIVE"
        )

    def test_before_deadline(self):

        data = inputs()

        data["observation"] = {
            "final_evaluation_due": False
        }

        data["trace"] = {
            "verdict": "ALERT",
            "error_span_count": 1,
            "missing_services": []
        }

        result = evaluate_inputs(**data)

        self.assertEqual(
            set(result["detector_verdicts"].values()),
            {"INCONCLUSIVE"}
        )

    @patch(
        "experiments.evaluation_v3."
        "state_detector.evaluate"
    )
    def test_detector_exception_isolated(self, detector):

        detector.side_effect = RuntimeError(
            "Evaluation failure"
        )

        result = evaluate_inputs(**inputs())

        self.assertIn("D2", result["evaluation_errors"])

        self.assertEqual(
            result["detector_verdicts"]["D2"],
            "INCONCLUSIVE"
        )

        self.assertIn("D5", result["detector_results"])

    @patch(
        "experiments.evaluation_v3."
        "business_oracle.evaluate"
    )
    def test_unverified_intent_not_used(self, oracle):

        data = inputs()
        data["intent"] = {"request": {}}

        result = evaluate_inputs(**data)

        oracle.assert_not_called()

        self.assertEqual(
            result["oracle_verdict"], "INCONCLUSIVE"
        )

    def test_cost_measurements_recorded(self):

        result = evaluate_inputs(**inputs())

        for detector in ["D2", "D3", "D4", "D5"]:

            self.assertIn(
                detector,
                result["evaluation_costs"]
            )

            self.assertGreaterEqual(
                result["evaluation_costs"][detector]
                      ["wall_time_ns"],
                0
            )


if __name__ == "__main__":
    unittest.main()
