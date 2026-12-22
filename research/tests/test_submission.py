import json
import tempfile
import unittest
import uuid

from pathlib import Path
from unittest.mock import patch, MagicMock

from experiments import submission


class SubmissionTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()

        self.root_patch = patch.object(
            submission, "ROOT", Path(self.temp.name)
        )

        self.root_patch.start()

        self.run_id = str(uuid.uuid4())
        self.customer_id = str(uuid.uuid4())
        self.trial_id = str(uuid.uuid4())

        self.directory = (
            Path(self.temp.name)
            / "results"
            / self.run_id
        )

        self.directory.mkdir(parents=True)

        request = {
            "customerId": self.customer_id,
            "items": [{
                "productId": "P100",
                "quantity": 2,
                "unitPrice": 50.0
            }]
        }

        body = json.dumps(request)

        intent = {
            "trial_id": self.trial_id,
            "request": request,
            "request_body": body,
            "prepare_only": True
        }

        metadata = {
            "trial_id": self.trial_id,
            "customer_id": self.customer_id,
            "scenario": "PAY-00"
        }

        intent_path = self.directory / "intent.jsonl"
        metadata_path = (
            self.directory / "experiment-metadata.jsonl"
        )

        intent_path.write_text(json.dumps(intent) + "\n")
        metadata_path.write_text(json.dumps(metadata) + "\n")

        import hashlib

        manifest = {
            "run_id": self.run_id,
            "trial_id": self.trial_id,
            "intent_sha256": submission.digest(intent_path),
            "metadata_sha256": submission.digest(metadata_path),
            "request_body_sha256": hashlib.sha256(
                body.encode("utf-8")
            ).hexdigest()
        }

        submission.write_once(
            self.directory / "preparation-manifest.json",
            manifest
        )

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_valid_prepared_intent(self):
        _, intent, metadata, body = (
            submission.validate_prepared(self.run_id)
        )

        self.assertEqual(
            intent["trial_id"], self.trial_id
        )

        self.assertEqual(
            json.loads(body), intent["request"]
        )

    def test_modified_intent_rejected(self):
        path = self.directory / "intent.jsonl"

        with path.open("a") as file:
            file.write("modified")

        with self.assertRaisesRegex(
            RuntimeError, "Intent checksum mismatch"
        ):
            submission.validate_prepared(self.run_id)

    def test_modified_metadata_rejected(self):
        path = (
            self.directory / "experiment-metadata.jsonl"
        )

        with path.open("a") as file:
            file.write("modified")

        with self.assertRaisesRegex(
            RuntimeError, "Metadata checksum mismatch"
        ):
            submission.validate_prepared(self.run_id)

    @patch("experiments.submission.urllib.request.urlopen")
    def test_success_and_duplicate_prevention(self, mock_open):

        response = MagicMock()
        response.status = 201
        response.read.return_value = json.dumps({
            "orderId": str(uuid.uuid4())
        }).encode()

        mock_open.return_value.__enter__.return_value = (
            response
        )

        result = submission.submit_prepared(self.run_id)

        self.assertEqual(
            result["submission_outcome"], "ACCEPTED"
        )

        self.assertTrue(
            (self.directory / "submission-started.json").exists()
        )

        with self.assertRaisesRegex(
            RuntimeError, "already attempted"
        ):
            submission.submit_prepared(self.run_id)

        mock_open.assert_called_once()

    @patch("experiments.submission.urllib.request.urlopen")
    def test_timeout_preserves_unknown_outcome(self, mock_open):

        mock_open.side_effect = TimeoutError(
            "Simulated timeout"
        )

        result = submission.submit_prepared(self.run_id)

        self.assertEqual(
            result["submission_outcome"], "UNKNOWN"
        )

        self.assertTrue(
            (self.directory / "responses.jsonl").exists()
        )

        with self.assertRaisesRegex(
            RuntimeError, "already attempted"
        ):
            submission.submit_prepared(self.run_id)

        mock_open.assert_called_once()

    @patch("experiments.submission.urllib.request.urlopen")
    def test_existing_marker_blocks_submission(self, mock_open):

        submission.write_once(
            self.directory / "submission-started.json",
            {"status": "STARTED"}
        )

        with self.assertRaisesRegex(
            RuntimeError, "already attempted"
        ):
            submission.submit_prepared(self.run_id)

        mock_open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
