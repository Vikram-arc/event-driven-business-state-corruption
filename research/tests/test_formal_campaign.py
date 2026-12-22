import unittest

from experiments.run_formal import pause_reasons


def final_summary():

    return {
        "submission_outcome": "ACCEPTED",
        "restoration_verified": True,
        "execution_error": None,
        "validity": {
            "inputs": {
                "environment_valid": True,
                "protocol_deviation": False
            }
        },
        "evaluation": {
            "oracle_verdict": "CORRUPTED",
            "detector_verdicts": {
                "D1": "NO_ALERT",
                "D2": "NO_ALERT",
                "D3": "NO_ALERT",
                "D4": "NO_ALERT",
                "D5": "NO_ALERT"
            }
        }
    }


class FormalCampaignTests(unittest.TestCase):

    def test_missed_corruption_does_not_pause(self):
        self.assertEqual(
            pause_reasons(final_summary(), 0),
            []
        )

    def test_false_alert_does_not_pause(self):

        final = final_summary()

        final["evaluation"]["oracle_verdict"] = "CORRECT"
        final["evaluation"]["detector_verdicts"]["D5"] = "ALERT"

        self.assertEqual(pause_reasons(final, 0), [])

    def test_inconclusive_oracle_does_not_pause(self):

        final = final_summary()
        final["evaluation"]["oracle_verdict"] = "INCONCLUSIVE"

        self.assertEqual(pause_reasons(final, 0), [])

    def test_inconclusive_detector_does_not_pause(self):

        final = final_summary()

        final["evaluation"]["detector_verdicts"]["D5"] = (
            "INCONCLUSIVE"
        )

        self.assertEqual(pause_reasons(final, 0), [])

    def test_restoration_failure_pauses(self):

        final = final_summary()
        final["restoration_verified"] = False

        self.assertIn(
            "RESTORATION_UNVERIFIED",
            pause_reasons(final, 0)
        )

    def test_unknown_submission_pauses(self):

        final = final_summary()
        final["submission_outcome"] = "UNKNOWN"

        self.assertIn(
            "SUBMISSION_NOT_CONFIRMED",
            pause_reasons(final, 0)
        )

    def test_invalid_environment_pauses(self):

        final = final_summary()

        final["validity"]["inputs"]["environment_valid"] = False

        self.assertIn(
            "INVALID_ENVIRONMENT",
            pause_reasons(final, 0)
        )

    def test_protocol_deviation_pauses(self):

        final = final_summary()

        final["validity"]["inputs"]["protocol_deviation"] = True

        self.assertIn(
            "PROTOCOL_DEVIATION",
            pause_reasons(final, 0)
        )

    def test_nonzero_exit_pauses(self):

        self.assertIn(
            "EXECUTOR_NONZERO_EXIT",
            pause_reasons(final_summary(), 1)
        )

    def test_execution_error_pauses(self):

        final = final_summary()
        final["execution_error"] = {"message": "Failure"}

        self.assertIn(
            "EXECUTION_ERROR",
            pause_reasons(final, 0)
        )


if __name__ == "__main__":
    unittest.main()
