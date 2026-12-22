import tempfile
import unittest

from pathlib import Path

from experiments.evidence_loading import EvidenceLoader
from experiments.evaluation_cost import measure, evidence_size


class EvidenceLoadingTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.loader = EvidenceLoader()

    def test_valid_object(self):

        path = self.root / "state.json"
        path.write_text('{"orders": []}')

        result = self.loader.load("state", path)

        self.assertEqual(result, {"orders": []})
        self.assertTrue(self.loader.available("state"))

    def test_valid_empty_list(self):

        path = self.root / "events.json"
        path.write_text("[]")

        result = self.loader.load(
            "events", path, expected_type=list
        )

        self.assertEqual(result, [])
        self.assertTrue(self.loader.available("events"))

    def test_missing_file(self):

        result = self.loader.load(
            "state", self.root / "missing.json"
        )

        self.assertIsNone(result)

        self.assertEqual(
            self.loader.records["state"]["status"],
            "MISSING"
        )

    def test_malformed_json(self):

        path = self.root / "state.json"
        path.write_text("{broken")

        self.assertIsNone(
            self.loader.load("state", path)
        )

        self.assertEqual(
            self.loader.records["state"]["status"],
            "INVALID"
        )

    def test_wrong_structure(self):

        path = self.root / "state.json"
        path.write_text("[]")

        self.assertIsNone(
            self.loader.load("state", path)
        )

    def test_independent_loading(self):

        self.loader.load(
            "state", self.root / "missing.json"
        )

        path = self.root / "events.json"
        path.write_text("[]")

        self.loader.load(
            "events", path, expected_type=list
        )

        self.assertFalse(self.loader.available("state"))
        self.assertTrue(self.loader.available("events"))

    def test_hash_and_size(self):

        path = self.root / "state.json"
        path.write_text("{}")

        self.loader.load("state", path)

        record = self.loader.records["state"]

        self.assertEqual(record["size_bytes"], 2)
        self.assertEqual(len(record["sha256"]), 64)

    def test_duplicate_source_rejected(self):

        path = self.root / "state.json"
        path.write_text("{}")

        self.loader.load("state", path)

        with self.assertRaises(ValueError):
            self.loader.load("state", path)

    def test_evaluation_measurement(self):

        result, cost = measure(lambda: "NO_ALERT")

        self.assertEqual(result, "NO_ALERT")
        self.assertGreaterEqual(cost["wall_time_ns"], 0)
        self.assertGreaterEqual(cost["cpu_time_ns"], 0)

    def test_evidence_size(self):

        path = self.root / "state.json"
        path.write_text("{}")

        self.loader.load("state", path)

        result = evidence_size(
            self.loader.summary(),
            ["state", "events", "state"]
        )

        self.assertEqual(
            result["total_available_bytes"], 2
        )

        self.assertEqual(
            result["missing_sources"], ["events"]
        )

        self.assertFalse(result["complete"])


if __name__ == "__main__":
    unittest.main()
