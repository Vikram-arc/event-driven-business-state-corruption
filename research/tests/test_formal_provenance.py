"""Validate formal campaign evidence provenance."""

import copy
import unittest

from unittest.mock import patch

from experiments import run_formal


RUN_ID = "11111111-1111-4111-8111-111111111111"

MANIFEST = {
    "campaign_id": "formal-001",
    "protocol_sha256": "a" * 64,
    "application_revision": "test-revision"
}

ROW = {
    "scenario": "PAY-02",
    "quantity": 4,
    "unit_price": "75.25",
    "monetary_delta": "10.00",
    "quantity_delta": 1
}


class FormalProvenanceTests(unittest.TestCase):

    def setUp(self):

        self.trial = {
            "run_id": RUN_ID,
            "scenario": ROW["scenario"],
            "phase": "formal-experiment",
            "campaign_id": MANIFEST["campaign_id"],
            "protocol_sha256": MANIFEST["protocol_sha256"],
            "parameters": run_formal.parameters(
                ROW, MANIFEST
            )
        }

        self.final = {
            "run_id": RUN_ID,
            "scenario": ROW["scenario"],
            "phase": "formal-experiment",
            "parameters": copy.deepcopy(
                self.trial["parameters"]
            )
        }

    def verify(self):

        with patch.object(
            run_formal,
            "verify_seal",
            return_value={
                "verified": True,
                "files_verified": 52
            }
        ), patch.object(
            run_formal,
            "read_json",
            side_effect=[self.trial, self.final]
        ):

            return run_formal.verify_trial(
                RUN_ID, ROW, MANIFEST
            )

    def test_valid_provenance(self):

        final, integrity = self.verify()

        self.assertEqual(final, self.final)
        self.assertTrue(integrity["verified"])

    def test_wrong_campaign(self):

        self.trial["campaign_id"] = "other-campaign"

        with self.assertRaisesRegex(
            RuntimeError, "Campaign membership mismatch"
        ):
            self.verify()

    def test_wrong_protocol(self):

        self.trial["protocol_sha256"] = "b" * 64

        with self.assertRaisesRegex(
            RuntimeError, "Trial protocol mismatch"
        ):
            self.verify()

    def test_readiness_evidence_rejected(self):

        self.trial["phase"] = "formal-readiness"

        with self.assertRaisesRegex(
            RuntimeError, "Incorrect experimental phase"
        ):
            self.verify()

    def test_wrong_scenario(self):

        self.trial["scenario"] = "PAY-03"

        with self.assertRaisesRegex(
            RuntimeError, "Scenario mismatch"
        ):
            self.verify()

    def test_wrong_quantity(self):

        self.trial["parameters"]["quantity"] = 5

        with self.assertRaisesRegex(
            RuntimeError, "Workload parameter mismatch"
        ):
            self.verify()

    def test_wrong_revision(self):

        self.trial["parameters"][
            "application_revision"
        ] = "other-revision"

        with self.assertRaisesRegex(
            RuntimeError, "Workload parameter mismatch"
        ):
            self.verify()

    def test_wrong_run_id(self):

        self.final["run_id"] = (
            "22222222-2222-4222-8222-222222222222"
        )

        with self.assertRaisesRegex(
            RuntimeError, "Run ID mismatch"
        ):
            self.verify()

    def test_invalid_evidence_seal(self):

        with patch.object(
            run_formal,
            "verify_seal",
            side_effect=RuntimeError("Checksum failure")
        ):

            with self.assertRaisesRegex(
                RuntimeError, "Checksum failure"
            ):

                run_formal.verify_trial(
                    RUN_ID, ROW, MANIFEST
                )


if __name__ == "__main__":
    unittest.main()
