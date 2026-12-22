import unittest

from experiments.observation import (
    ObservationPolicy,
    classify_observation
)


class ObservationTests(unittest.TestCase):

    def test_confirmed_before_deadline(self):

        result = classify_observation(
            "CONFIRMED", 2
        )

        self.assertEqual(
            result["classification"],
            "TERMINAL_OBSERVED"
        )

        self.assertFalse(
            result["final_evaluation_due"]
        )

    def test_cancelled_before_deadline(self):

        result = classify_observation(
            "CANCELLED", 5
        )

        self.assertEqual(
            result["classification"],
            "TERMINAL_OBSERVED"
        )

        self.assertFalse(
            result["final_evaluation_due"]
        )

    def test_legitimate_processing_delay(self):

        result = classify_observation(
            "PENDING", 15
        )

        self.assertEqual(
            result["classification"],
            "PROCESSING"
        )

    def test_pending_at_deadline(self):

        result = classify_observation(
            "PENDING", 60
        )

        self.assertEqual(
            result["classification"],
            "NONTERMINAL_AT_DEADLINE"
        )

        self.assertTrue(
            result["final_evaluation_due"]
        )

    def test_missing_order_before_deadline(self):

        result = classify_observation(
            None, 10
        )

        self.assertEqual(
            result["classification"],
            "ORDER_NOT_YET_OBSERVED"
        )

    def test_missing_order_at_deadline(self):

        result = classify_observation(
            None, 60
        )

        self.assertEqual(
            result["classification"],
            "ORDER_ABSENT_AT_DEADLINE"
        )

    def test_unavailable_evidence(self):

        result = classify_observation(
            None, 60,
            evidence_available=False
        )

        self.assertEqual(
            result["classification"],
            "EVIDENCE_UNAVAILABLE"
        )

    def test_confirmed_at_deadline(self):

        result = classify_observation(
            "CONFIRMED", 60
        )

        self.assertTrue(
            result["final_evaluation_due"]
        )

        self.assertEqual(
            result["classification"],
            "TERMINAL_OBSERVED"
        )

    def test_cancelled_at_deadline(self):

        result = classify_observation(
            "CANCELLED", 60
        )

        self.assertTrue(
            result["final_evaluation_due"]
        )

    def test_invalid_elapsed_time(self):

        for value in [-1, float("nan"), float("inf")]:

            with self.subTest(value=value):

                with self.assertRaises(ValueError):

                    classify_observation(
                        "PENDING", value
                    )

    def test_invalid_policy(self):

        with self.assertRaises(ValueError):

            ObservationPolicy(
                deadline_seconds=10,
                early_checkpoint_seconds=15
            )

    def test_deadline_boundary(self):

        before = classify_observation(
            "PENDING", 59.999
        )

        at = classify_observation(
            "PENDING", 60
        )

        self.assertFalse(
            before["deadline_reached"]
        )

        self.assertTrue(
            at["deadline_reached"]
        )


if __name__ == "__main__":
    unittest.main()
