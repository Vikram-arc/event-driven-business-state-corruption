"""Resilient, independently audited evidence loading."""

import hashlib
import json
import time

from pathlib import Path


class EvidenceLoader:

    def __init__(self):
        self.records = {}

    def load(
        self,
        name,
        path,
        *,
        expected_type=dict,
        jsonl=False
    ):

        if name in self.records:
            raise ValueError(
                f"Duplicate evidence name: {name}"
            )

        path = Path(path)
        started = time.perf_counter_ns()

        record = {
            "path": str(path),
            "status": "UNKNOWN",
            "size_bytes": None,
            "sha256": None,
            "error": None
        }

        value = None

        try:

            raw = path.read_bytes()

            record["size_bytes"] = len(raw)
            record["sha256"] = (
                hashlib.sha256(raw).hexdigest()
            )

            if jsonl:
                parsed = [
                    json.loads(line)
                    for line in raw.splitlines()
                    if line.strip()
                ]

                if not all(
                    isinstance(record, dict)
                    for record in parsed
                ):
                    raise ValueError(
                        "Invalid JSONL record structure"
                    )
            else:
                parsed = json.loads(raw)

            if not isinstance(parsed, expected_type):
                raise ValueError(
                    "Unexpected evidence structure"
                )

            value = parsed
            record["status"] = "LOADED"

        except FileNotFoundError as exc:

            record["status"] = "MISSING"
            record["error"] = str(exc)

        except (
            OSError,
            ValueError,
            UnicodeError
        ) as exc:

            record["status"] = "INVALID"
            record["error"] = str(exc)

        finally:

            record["load_elapsed_ns"] = (
                time.perf_counter_ns() - started
            )

            self.records[name] = record

        return value

    def available(self, name):

        return (
            self.records.get(name, {}).get("status")
            == "LOADED"
        )

    def summary(self):

        return {
            "loader_version": "1.0",
            "sources": dict(self.records),
            "all_sources_loaded": bool(self.records) and all(
                record["status"] == "LOADED"
                for record in self.records.values()
            ),
            "total_loaded_bytes": sum(
                record["size_bytes"]
                for record in self.records.values()
                if record["status"] == "LOADED"
            )
        }
