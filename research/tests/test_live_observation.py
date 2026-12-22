import unittest
import uuid

from experiments.live_observation import observe


class FakeClock:

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class LiveObservationTests(unittest.TestCase):

    def run_observation(self, status_provider):

        clock = FakeClock()

        def reader(order_id):

            status, available = status_provider(
                clock.now
            )

            return {
                "status": status,
                "evidence_available": available
            }

        return observe(
            order_id=str(uuid.uuid4()),
            started=clock.monotonic(),
            reader=reader,
            clock=clock.monotonic,
            sleeper=clock.sleep
        )

    def test_successful_transaction(self):

        result = self.run_observation(
            lambda t: ("CONFIRMED", True)
        )

        self.assertTrue(
            result["final_evaluation_due"]
        )

        self.assertEqual(
            result["final_observation"]["status"],
            "CONFIRMED"
        )

    def test_cancelled_transaction(self):

        result = self.run_observation(
            lambda t: ("CANCELLED", True)
        )

        self.assertEqual(
            result["final_observation"]["status"],
            "CANCELLED"
        )

    def test_terminal_state_does_not_end_early(self):

        result = self.run_observation(
            lambda t: ("CONFIRMED", True)
        )

        self.assertGreaterEqual(
            result["final_observation"][
                "elapsed_seconds"
            ],
            60
        )

    def test_early_checkpoint(self):

        result = self.run_observation(
            lambda t: ("PAID", True)
        )

        self.assertEqual(
            result["early_observation"][
                "elapsed_seconds"
            ],
            15
        )

        self.assertFalse(
            result["early_observation"][
                "final_evaluation_due"
            ]
        )

    def test_legitimate_async_delay(self):

        result = self.run_observation(
            lambda t: (
                "CONFIRMED" if t >= 30 else "PAID",
                True
            )
        )

        self.assertEqual(
            result["early_observation"][
                "classification"
            ],
            "PROCESSING"
        )

        self.assertEqual(
            result["final_observation"][
                "classification"
            ],
            "TERMINAL_OBSERVED"
        )

    def test_nonterminal_at_deadline(self):

        result = self.run_observation(
            lambda t: ("RESERVED", True)
        )

        self.assertEqual(
            result["final_observation"][
                "classification"
            ],
            "NONTERMINAL_AT_DEADLINE"
        )

    def test_missing_order(self):

        result = self.run_observation(
            lambda t: (None, True)
        )

        self.assertEqual(
            result["final_observation"][
                "classification"
            ],
            "ORDER_ABSENT_AT_DEADLINE"
        )

    def test_unavailable_evidence(self):

        result = self.run_observation(
            lambda t: (None, False)
        )

        self.assertEqual(
            result["final_observation"][
                "classification"
            ],
            "EVIDENCE_UNAVAILABLE"
        )

    def test_transient_unavailability(self):

        result = self.run_observation(
            lambda t: (
                ("CONFIRMED", True)
                if t >= 20
                else (None, False)
            )
        )

        self.assertEqual(
            result["early_observation"][
                "classification"
            ],
            "EVIDENCE_UNAVAILABLE"
        )

        self.assertEqual(
            result["final_observation"][
                "classification"
            ],
            "TERMINAL_OBSERVED"
        )

    def test_observation_samples_preserved(self):

        result = self.run_observation(
            lambda t: ("CONFIRMED", True)
        )

        self.assertEqual(
            result["sample_count"],
            len(result["samples"])
        )

        self.assertEqual(
            result["sample_count"],
            61
        )


if __name__ == "__main__":
    unittest.main()
