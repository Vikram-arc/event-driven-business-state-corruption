import hashlib
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from experiments import lifecycle


class LifecycleTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

        self.root_patch = patch.object(
            lifecycle, "ROOT", self.root
        )

        self.root_patch.start()

    def tearDown(self):

        self.root_patch.stop()
        self.temp.cleanup()

    def test_unique_trial_identifiers(self):

        first = lifecycle.Trial("PAY-00")
        second = lifecycle.Trial("PAY-00")

        self.assertNotEqual(
            first.run_id, second.run_id
        )

        self.assertNotEqual(
            first.customer_id, second.customer_id
        )

    def test_journal_records_stages(self):

        trial = lifecycle.Trial("PAY-00")

        trial.record("ENVIRONMENT_READY")

        records = [
            json.loads(line)
            for line in trial.journal.read_text().splitlines()
        ]

        self.assertEqual(
            [record["stage"] for record in records],
            ["INITIALIZED", "ENVIRONMENT_READY"]
        )

    def test_evidence_overwrite_rejected(self):

        trial = lifecycle.Trial("PAY-00")

        trial.save("test.json", {"value": 1})

        with self.assertRaises(FileExistsError):
            trial.save("test.json", {"value": 2})

    def test_experiment_lock(self):

        with lifecycle.experiment_lock():

            with self.assertRaisesRegex(
                RuntimeError, "Another experiment"
            ):
                with lifecycle.experiment_lock():
                    self.fail("Overlapping lock acquired")

        with lifecycle.experiment_lock():
            pass

    def test_seal_and_verify(self):

        trial = lifecycle.Trial("PAY-00")

        trial.save("test.json", {"value": 1})

        manifest = trial.seal()

        for line in manifest.read_text().splitlines():

            expected, relative = line.split("  ", 1)

            actual = hashlib.sha256(
                (self.root / relative).read_bytes()
            ).hexdigest()

            self.assertEqual(expected, actual)

        with self.assertRaises(RuntimeError):
            trial.record("MODIFIED")

        with self.assertRaises(RuntimeError):
            trial.save("new.json", {})

        with self.assertRaises(RuntimeError):
            trial.seal()


if __name__ == "__main__":
    unittest.main()
