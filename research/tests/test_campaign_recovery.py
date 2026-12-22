import json
import tempfile
import unittest

from pathlib import Path

from experiments.campaign_recovery import inspect_block


class CampaignRecoveryTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.directory = Path(self.temp.name)

        self.rows = [
            {
                "trial_number": n,
                "scenario": "PAY-00"
            }
            for n in range(1, 4)
        ]

    def complete(self, number, **changes):

        row = self.rows[number - 1]

        prefix = self.directory / f"trial-{number:03d}"

        prefix.with_suffix(".start.json").write_text(
            json.dumps(row)
        )

        prefix.with_suffix(".log").write_text("test")

        record = {
            **row,
            "run_ids": [f"run-{number}"],
            "continue_campaign": True,
            **changes
        }

        prefix.with_suffix(".result.json").write_text(
            json.dumps(record)
        )

    def inspect(self):

        return inspect_block(
            self.directory,
            self.rows
        )

    def test_new_block(self):

        result = self.inspect()

        self.assertTrue(result["safe_to_continue"])
        self.assertEqual(len(result["pending"]), 3)

    def test_completed_prefix(self):

        self.complete(1)

        result = self.inspect()

        self.assertTrue(result["safe_to_continue"])
        self.assertEqual(len(result["completed"]), 1)
        self.assertEqual(len(result["pending"]), 2)

    def test_unresolved_attempt(self):

        path = self.directory / "trial-001.start.json"
        path.write_text("{}")

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_paused_trial(self):

        self.complete(1, continue_campaign=False)

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_nonsequential_execution(self):

        self.complete(2)

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_duplicate_run_id(self):

        self.complete(1)
        self.complete(2, run_ids=["run-1"])

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_schedule_mismatch(self):

        self.complete(1, scenario="PAY-03")

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_missing_log(self):

        self.complete(1)

        (self.directory / "trial-001.log").unlink()

        self.assertFalse(
            self.inspect()["safe_to_continue"]
        )

    def test_all_trials_completed(self):

        for number in range(1, 4):
            self.complete(number)

        result = self.inspect()

        self.assertTrue(result["safe_to_continue"])
        self.assertEqual(len(result["completed"]), 3)
        self.assertEqual(len(result["pending"]), 0)


if __name__ == "__main__":
    unittest.main()
