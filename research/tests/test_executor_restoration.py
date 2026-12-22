"""Verify executor behavior when environment restoration fails."""

import unittest

from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

from experiments import run_trial_v3 as executor


class ExecutorRestorationTests(unittest.TestCase):

    def execute_trial(self, restoration_failure):

        trial = MagicMock()

        trial.run_id = "11111111-1111-4111-8111-111111111111"
        trial.customer_id = "22222222-2222-4222-8222-222222222222"
        trial.phase = "formal-readiness"
        trial.evidence = MagicMock()
        trial.seal.return_value = Path("/mock/SHA256SUMS")

        artifacts = {}

        def save(filename, record):
            artifacts[filename] = record

        trial.save.side_effect = save

        evaluation = {
            "oracle_verdict": "CORRECT",
            "detector_verdicts": {
                d: "NO_ALERT"
                for d in ["D1", "D2", "D3", "D4", "D5"]
            },
            "evidence_readiness": {
                "intent": True
            },
            "detector_eligibility": {
                d: {"complete_evidence_eligible": True}
                for d in ["D1", "D2", "D3", "D4", "D5"]
            },
            "evaluation_errors": []
        }

        observation = {
            "final_evaluation_due": True,
            "final_observation": {
                "classification": "TERMINAL_OBSERVED",
                "elapsed_seconds": 60.01
            }
        }

        with ExitStack() as stack:

            def mock(target, **kwargs):
                return stack.enter_context(
                    patch(target, **kwargs)
                )

            prefix = "experiments.run_trial_v3."

            mock(
                prefix + "experiment_lock",
                return_value=nullcontext()
            )

            mock(prefix + "Trial", return_value=trial)
            mock(prefix + "preflight")

            mock(
                prefix + "environment.validate_fault_parameters",
                return_value="5.00"
            )

            mock(
                prefix + "submission.prepare",
                return_value={}
            )

            mock(
                prefix + "environment.configure_fault",
                return_value={}
            )

            mock(
                prefix + "warmup.warm_up",
                return_value={
                    "order_id":
                    "33333333-3333-4333-8333-333333333333"
                }
            )

            mock(prefix + "warmup.wait_metric_coverage")
            mock(prefix + "warmup.validate_quiet_window")

            mock(
                prefix + "warmup.metric_coverage",
                return_value=[]
            )

            mock(
                prefix + "stock_isolation.snapshot",
                return_value={}
            )

            mock(
                prefix + "stock_isolation.evaluate",
                return_value={"verified": True}
            )

            mock(
                prefix + "environment.stock_snapshot",
                return_value={"P100": 100}
            )

            mock(prefix + "execute")

            trial.evidence.__truediv__.return_value \
                .read_text.return_value = "{}"

            mock(
                prefix + "deployed_services",
                return_value={
                    "order-service": {"running": True}
                }
            )

            mock(
                prefix + "submission.submit_prepared",
                return_value={
                    "submission_outcome": "ACCEPTED",
                    "order_id":
                    "44444444-4444-4444-8444-444444444444"
                }
            )

            mock(
                prefix + "observe",
                return_value=observation
            )

            mock(
                prefix + "formal_collection.collect",
                return_value={}
            )

            mock(
                prefix + "fault_activation.collect",
                return_value={
                    "status": "NOT_APPLICABLE"
                }
            )

            mock(
                prefix + "evaluate_trial",
                return_value=evaluation
            )

            restore = mock(
                prefix + "environment.restore"
            )

            if restoration_failure == "exception":

                restore.side_effect = RuntimeError(
                    "Simulated restoration failure"
                )

            elif restoration_failure == "unverified":

                restore.return_value = {
                    "restoration_verified": False
                }

            else:

                restore.return_value = {
                    "restoration_verified": True
                }

            mock(prefix + "subprocess.run")
            mock("builtins.print")

            completed = executor.run(
                "PAY-00",
                revision="mock-revision",
                quantity=3,
                unit_price="42.75",
                monetary_delta="5.00",
                quantity_delta=1
            )

            restore.assert_called_once_with("PAY-00")
            trial.seal.assert_called_once()

        return completed, artifacts

    def test_successful_restoration(self):

        completed, artifacts = self.execute_trial(None)

        final = artifacts["final-summary.json"]

        self.assertTrue(completed)
        self.assertTrue(final["restoration_verified"])

        self.assertEqual(
            final["validity"]["disposition"],
            "VALID_CORRECT"
        )

        self.assertTrue(
            final["validity"]["ground_truth_eligible"]
        )

    def test_restoration_exception(self):

        completed, artifacts = self.execute_trial(
            "exception"
        )

        final = artifacts["final-summary.json"]

        self.assertFalse(completed)
        self.assertFalse(final["restoration_verified"])

        self.assertIn(
            "restoration-error.json",
            artifacts
        )

        self.assertEqual(
            final["validity"]["disposition"],
            "INVALID_EXECUTION"
        )

        self.assertIn(
            "PROTOCOL_DEVIATION",
            final["validity"]["flags"]
        )

        self.assertFalse(
            final["validity"]["ground_truth_eligible"]
        )

        self.assertTrue(
            final["validity"]["retain_attempt"]
        )

        self.assertFalse(
            final["formal_analysis_eligible"]
        )

        self.assertEqual(
            final["evaluation"]["oracle_verdict"],
            "CORRECT"
        )

    def test_restoration_returns_unverified(self):

        completed, artifacts = self.execute_trial(
            "unverified"
        )

        final = artifacts["final-summary.json"]

        self.assertFalse(completed)
        self.assertFalse(final["restoration_verified"])

        self.assertEqual(
            final["validity"]["disposition"],
            "INVALID_EXECUTION"
        )

        self.assertFalse(
            final["validity"]["ground_truth_eligible"]
        )

        self.assertTrue(
            final["validity"]["retain_attempt"]
        )


if __name__ == "__main__":
    unittest.main()
