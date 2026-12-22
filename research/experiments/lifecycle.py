import hashlib
import json
import os
import uuid
import fcntl

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


ROOT = Path(__file__).resolve().parents[1]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def experiment_lock():

    path = ROOT / ".experiment.lock"

    with path.open("a+") as file:

        try:
            fcntl.flock(
                file.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )

        except BlockingIOError as exc:
            raise RuntimeError(
                "Another experiment is running"
            ) from exc

        try:
            yield

        finally:
            fcntl.flock(
                file.fileno(),
                fcntl.LOCK_UN
            )


def write_once(path, record):

    with path.open("x", encoding="utf-8") as file:
        json.dump(record, file, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())


class Trial:

    def __init__(
        self,
        scenario,
        *,
        phase="automation-validation",
        parameters=None,
        campaign_id=None,
        protocol_sha256=None
    ):

        if phase not in {
            "automation-validation",
            "formal-readiness",
            "formal-experiment"
        }:
            raise ValueError("Unsupported experimental phase")

        if phase == "formal-experiment":
            if not campaign_id or not protocol_sha256:
                raise ValueError(
                    "Formal experiments require campaign "
                    "and protocol provenance"
                )

        self.phase = phase
        self.parameters = dict(parameters or {})
        self.campaign_id = campaign_id
        self.protocol_sha256 = protocol_sha256


        self.run_id = str(uuid.uuid4())
        self.customer_id = str(uuid.uuid4())
        self.scenario = scenario

        self.evidence = (
            ROOT / "evidence" / self.run_id
        )

        self.results = (
            ROOT / "results" / self.run_id
        )

        self.kafka = (
            ROOT / "evidence"
            / f"{self.run_id}-kafka"
        )

        self.evidence.mkdir(
            parents=True,
            exist_ok=False
        )

        self.journal = (
            self.evidence / "lifecycle.jsonl"
        )

        write_once(
            self.evidence / "trial-manifest.json",
            {
                "run_id": self.run_id,
                "customer_id": self.customer_id,
                "scenario": scenario,
                "phase": self.phase,
                "parameters": self.parameters,
                "campaign_id": self.campaign_id,
                "protocol_sha256": self.protocol_sha256,
                "formal_analysis_eligible": False,
                "created_at": utc_now()
            }
        )

        self.record("INITIALIZED")

    def record(self, stage, **details):

        if (self.evidence / "SHA256SUMS").exists():
            raise RuntimeError(
                "Cannot modify sealed trial journal"
            )

        entry = {
            "recorded_at": utc_now(),
            "run_id": self.run_id,
            "stage": stage,
            "details": details
        }

        with self.journal.open(
            "a", encoding="utf-8"
        ) as file:

            file.write(json.dumps(entry) + "\n")
            file.flush()
            os.fsync(file.fileno())

        print(
            f"[{self.run_id[:8]}] {stage}",
            flush=True
        )

    def save(self, filename, record):

        if (self.evidence / "SHA256SUMS").exists():
            raise RuntimeError("Trial already sealed")

        if Path(filename).name != filename:
            raise ValueError("Invalid evidence filename")

        write_once(
            self.evidence / filename,
            record
        )

    def seal(self):

        manifest = self.evidence / "SHA256SUMS"

        if manifest.exists():
            raise RuntimeError("Trial already sealed")

        self.record("SEALING")

        files = []

        for directory in [
            self.evidence,
            self.results,
            self.kafka
        ]:

            if not directory.exists():
                continue

            files.extend(
                path
                for path in directory.rglob("*")
                if path.is_file()
                and path != manifest
                and path.name != ".DS_Store"
            )

        entries = []

        for path in sorted(files):

            digest = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()

            entries.append(
                f"{digest}  "
                f"{path.relative_to(ROOT).as_posix()}\n"
            )

        with manifest.open("x") as file:
            file.writelines(entries)
            file.flush()
            os.fsync(file.fileno())

        print(
            f"Evidence files sealed: {len(files)}"
        )

        return manifest
