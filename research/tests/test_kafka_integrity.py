import base64
import hashlib
import unittest

from experiments.kafka_integrity import (
    evaluate,
    EXPECTED_PARTITIONS
)


class KafkaIntegrityTests(unittest.TestCase):

    def setUp(self):

        self.boundaries = [
            {
                "topic": topic,
                "partition": partition,
                "start_offset": 0,
                "end_offset_exclusive": 0
            }
            for topic, partition in sorted(
                EXPECTED_PARTITIONS
            )
        ]

        self.boundaries[0]["end_offset_exclusive"] = 1

        raw = b"test-payload"

        self.events = [{
            "topic": self.boundaries[0]["topic"],
            "partition": self.boundaries[0]["partition"],
            "offset": 0,
            "raw_payload_base64":
                base64.b64encode(raw).decode("ascii"),
            "raw_payload_sha256":
                hashlib.sha256(raw).hexdigest()
        }]

        self.summary = {
            "messages_collected": 1,
            "complete": True,
            "decode_errors": 0,
            "collection_errors": [],
            "incomplete_partitions": [],
            "partitions_inspected": 12
        }

    def verify(self):

        return evaluate(
            self.events,
            self.summary,
            self.boundaries
        )

    def test_valid_evidence(self):
        self.assertTrue(self.verify()["verified"])

    def test_missing_event_file(self):
        self.events = None
        self.assertFalse(self.verify()["verified"])

    def test_missing_summary(self):
        self.summary = None
        self.assertFalse(self.verify()["verified"])

    def test_missing_boundaries(self):
        self.boundaries = None
        self.assertFalse(self.verify()["verified"])

    def test_record_count_mismatch(self):
        self.summary["messages_collected"] = 2
        self.assertFalse(self.verify()["verified"])

    def test_duplicate_offset(self):
        self.events.append(dict(self.events[0]))
        self.summary["messages_collected"] = 2

        result = self.verify()

        self.assertFalse(result["verified"])
        self.assertEqual(result["duplicate_offsets"], 1)

    def test_missing_partition(self):
        self.boundaries.pop()
        self.assertFalse(self.verify()["verified"])

    def test_duplicate_partition(self):
        self.boundaries.append(dict(self.boundaries[0]))
        self.assertFalse(self.verify()["verified"])

    def test_offset_outside_boundary(self):
        self.events[0]["offset"] = 5
        self.assertFalse(self.verify()["verified"])

    def test_payload_hash_mismatch(self):
        self.events[0]["raw_payload_sha256"] = "0" * 64

        result = self.verify()

        self.assertFalse(result["verified"])
        self.assertEqual(
            result["payload_hash_mismatches"], 1
        )

    def test_invalid_base64(self):
        self.events[0]["raw_payload_base64"] = "!!!"
        self.assertFalse(self.verify()["verified"])

    def test_missing_offset(self):
        self.boundaries[0]["end_offset_exclusive"] = 2

        result = self.verify()

        self.assertFalse(result["verified"])
        self.assertEqual(result["offset_gaps"], 1)

    def test_incomplete_collection(self):
        self.summary["complete"] = False
        self.assertFalse(self.verify()["verified"])

    def test_decode_error(self):
        self.events[0]["decode_error"] = "Invalid schema"
        self.assertFalse(self.verify()["verified"])

    def test_valid_empty_collection(self):
        self.events = []
        self.summary["messages_collected"] = 0
        self.boundaries[0]["end_offset_exclusive"] = 0

        self.assertTrue(self.verify()["verified"])


if __name__ == "__main__":
    unittest.main()
