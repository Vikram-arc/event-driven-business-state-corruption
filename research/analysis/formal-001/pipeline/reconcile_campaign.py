"""Read-only reconciliation for frozen formal-001. No experiment imports."""
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal
import fcntl
import hashlib
import json
from pathlib import Path
import re
from uuid import UUID

CAMPAIGN = Path("experiments/campaigns/formal-001")
PROTOCOL_SHA = "72b94746b539f37b3809aecbfcf5ecfa47a564aa5fb86928af1a2d3c08c9cea5"
SCHEDULE_SHA = "1d1a5f7fcdca8c6c7c1dfc469c7f4faa41644f654283b5cf0948d10b26e3d19d"
REVISION = "7898bd4e876ac85178de749de82da6489106a6dc"
SCENARIOS = ("PAY-00", "PAY-01", "PAY-02", "PAY-03", "INV-01", "INV-02", "CMP-01", "CTRL-01", "CTRL-02")
DETECTORS = tuple(f"D{i}" for i in range(1, 6))
PARAMS = ("quantity", "unit_price", "monetary_delta", "quantity_delta")
ROW_KEYS = ("trial_number", "block", "position", "scenario", *PARAMS)

class ReconciliationError(RuntimeError):
    pass

def require(condition, message):
    if not condition:
        raise ReconciliationError(message)

def read(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def schedule_sha(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def safe_file(base, relative):
    p = base / relative
    require(not Path(relative).is_absolute() and p.resolve().is_relative_to(base.resolve()),
            f"Unsafe path: {relative}")
    require(p.is_file() and not p.is_symlink(), f"Missing/nonregular file: {p}")
    return p

@contextmanager
def campaign_lock(root):
    # Existing inode only; never create or remove the campaign lock.
    with (root / CAMPAIGN / ".campaign.lock").open("rb") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ReconciliationError("Campaign is still executing; wait until it finishes.") from exc
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)

def validate_schedule(rows, blocks=60):
    require(len(rows) == blocks * 9, "Wrong number of scheduled trials")
    for b in range(1, blocks + 1):
        group = rows[(b-1)*9:b*9]
        require([r["trial_number"] for r in group] == list(range((b-1)*9+1, b*9+1)), f"Trial numbering block {b}")
        require([r["position"] for r in group] == list(range(1, 10)), f"Position mismatch block {b}")
        require(all(r["block"] == b for r in group), f"Block mismatch {b}")
        require(Counter(r["scenario"] for r in group) == Counter(SCENARIOS), f"Scenario mismatch block {b}")
        require(len({tuple(r[p] for p in PARAMS) for r in group}) == 1, f"Unmatched workloads block {b}")
        r = group[0]
        require(type(r["quantity"]) is int and 2 <= r["quantity"] <= 5, f"Quantity block {b}")
        require(isinstance(r["unit_price"], str) and re.fullmatch(r"\d+\.\d{2}", r["unit_price"]) and
                Decimal("10") <= Decimal(r["unit_price"]) <= Decimal("200"), f"Price block {b}")
        require(r["monetary_delta"] in ("1.00", "5.00", "10.00", "25.00") and
                type(r["quantity_delta"]) is int and r["quantity_delta"] in (1,2), f"Delta block {b}")

def verify_protocol(root):
    c = root / CAMPAIGN
    p = c / "frozen-protocol.json"
    require(sha(p) == PROTOCOL_SHA, "Frozen protocol hash differs from original")
    protocol, manifest = read(p), read(c / "campaign-manifest.json")
    for doc in (protocol, manifest):
        require(doc["campaign_id"] == "formal-001" and doc["status"] == "FROZEN", "Wrong campaign/status")
        require(doc["application_revision"] == REVISION and doc["schedule_sha256"] == SCHEDULE_SHA, "Revision/schedule reference mismatch")
        require(doc["blocks"] == 60 and doc["total_trials"] == 540 and doc["trials_per_block"] == 9, "Design mismatch")
    require(manifest["execution_authorized"] is True and manifest["protocol_sha256"] == PROTOCOL_SHA, "Unauthorized or mismatched protocol")
    require(manifest["phase"] == "formal-experiment", "Wrong campaign phase")
    require(schedule_sha(manifest["schedule"]) == SCHEDULE_SHA, "Schedule hash mismatch")
    validate_schedule(manifest["schedule"])
    require(len(protocol["implementation_sha256"]) == 81, "Frozen file count mismatch")
    for rel, expected in protocol["implementation_sha256"].items():
        require(sha(safe_file(root, rel)) == expected, f"Frozen source changed: {rel}")
    require(bool(manifest["preparation_sha256"]), "Missing preparation checksums")
    for rel, expected in manifest["preparation_sha256"].items():
        require(sha(safe_file(c, rel)) == expected, f"Preparation changed: {rel}")
    return manifest

def verify_seal(root, run_id):
    require(str(UUID(run_id)) == run_id, "Invalid run UUID")
    dirs = [root / "evidence" / run_id, root / "evidence" / (run_id + "-kafka"), root / "results" / run_id]
    seal = dirs[0] / "SHA256SUMS"
    entries = {}
    for line in seal.read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"([a-f0-9]{64}) [ *](.+)", line)
        require(m is not None, f"Malformed SHA256SUMS: {run_id}")
        expected, rel = m.groups()
        require(rel not in entries, f"Repeated seal entry: {rel}")
        path = safe_file(root, rel)
        require(any(path.is_relative_to(d) for d in dirs), f"Cross-run seal reference: {rel}")
        require(sha(path) == expected, f"Evidence hash mismatch: {rel}")
        entries[rel] = expected
    actual = {p.relative_to(root).as_posix() for d in dirs if d.is_dir()
              for p in d.rglob("*") if p.is_file() and p != seal and p.name != ".DS_Store"}
    require(set(entries) == actual, f"Incomplete/unexpected seal entries: {run_id}")
    require(all((dirs[0] / name).relative_to(root).as_posix() in entries
                for name in ("trial-manifest.json", "final-summary.json")), f"Missing sealed core evidence: {run_id}")
    return {"verified": True, "manifest_sha256": sha(seal), "files_verified": len(entries)}

def compare_row(record, row, label):
    require(all(record.get(k) == row[k] for k in ROW_KEYS), f"Schedule mismatch: {label}")

def reconcile(root):
    manifest = verify_protocol(root)
    c = root / CAMPAIGN
    # Fail before opening any outcome files if all block summaries do not exist.
    missing = [b for b in range(1,61) if not (c / f"block-{b:03d}/block-summary.json").is_file()]
    require(not missing, f"Campaign not yet complete; missing block summaries: {missing}")
    rows, seen, files = [], set(), 0
    for b in range(1,61):
        d = c / f"block-{b:03d}"
        block = read(d / "block-summary.json")
        require(block["block"] == b and block["protocol_sha256"] == PROTOCOL_SHA, f"Block identity {b}")
        require(block["block_completed"] is True and block["scheduled_trials"] == block["attempted_trials"] == len(block["records"]) == 9,
                f"Block {b} incomplete/paused; manual review required")
        planned = manifest["schedule"][(b-1)*9:b*9]
        expected_files = {f"trial-{r['trial_number']:03d}.result.json" for r in planned}
        require({p.name for p in d.glob("trial-*.result.json")} == expected_files, f"Extra/missing attempts block {b}")
        for row, embedded in zip(planned, block["records"]):
            prefix = d / f"trial-{row['trial_number']:03d}"
            start = read(prefix.with_suffix(".start.json"))
            record = read(prefix.with_suffix(".result.json"))
            compare_row(start, row, str(prefix))
            compare_row(record, row, str(prefix))
            require(start["protocol_sha256"] == PROTOCOL_SHA and record == embedded, f"Attempt records disagree: {prefix}")
            require(len(record["run_ids"]) == 1, f"Unresolved run identity: {prefix}")
            run_id = record["run_ids"][0]
            require(run_id not in seen, f"Duplicate run ID {run_id}")
            log_ids = set(re.findall(r"^Run ID:\s*([0-9a-f-]{36})\s*$", prefix.with_suffix(".log").read_text(encoding="utf-8"), re.M))
            require(log_ids == {run_id}, f"Log run ID mismatch: {prefix}")
            integrity = verify_seal(root, run_id)
            require(integrity == record["integrity"], f"Seal receipt differs: {run_id}")
            e = root / "evidence" / run_id
            trial, final = read(e / "trial-manifest.json"), read(e / "final-summary.json")
            params = {**{k: row[k] for k in PARAMS}, "application_revision": REVISION}
            require(trial["campaign_id"] == "formal-001" and trial["protocol_sha256"] == PROTOCOL_SHA, f"Trial campaign mismatch {run_id}")
            for doc in (trial, final):
                require(doc["run_id"] == run_id and doc["phase"] == "formal-experiment" and doc["scenario"] == row["scenario"] and doc["parameters"] == params, f"Trial provenance mismatch: {run_id}")
            require(final == record["final_summary"], f"Sealed final summary differs: {run_id}")
            evaluation = final.get("evaluation")
            if evaluation is not None:
                require(read(e / "evaluation-summary-v3.json") == evaluation, f"Sealed evaluation differs: {run_id}")
                require(evaluation["run_id"] == run_id and evaluation["order_id"] == final["order_id"] and evaluation["scenario"] == row["scenario"], f"Evaluation correlation: {run_id}")
            observation = read(e / "live-observation.json") if (e / "live-observation.json").is_file() else None
            if observation:
                require(observation["order_id"] == final["order_id"], f"Observation correlation: {run_id}")
            rows.append({"schedule":row, "record":record, "final":final, "observation":observation, "integrity":integrity})
            seen.add(run_id)
            files += integrity["files_verified"]
        print(f"Reconciled block {b:02d}/60", flush=True)
    # Detect out-of-band formal attempts, including incomplete attempts with a manifest.
    all_formal = set()
    for p in (root/"evidence").glob("*/trial-manifest.json"):
        t = read(p)
        if t.get("campaign_id") == "formal-001":
            require(t.get("run_id") == p.parent.name, f"Orphan/mismatched manifest {p}")
            all_formal.add(t["run_id"])
    require(all_formal == seen, f"Unreconciled formal run IDs: {sorted(all_formal ^ seen)}")
    orders = [x["final"]["order_id"] for x in rows if x["final"].get("order_id")]
    require(len(set(orders)) == len(orders), "Repeated target order ID")
    return rows, {"campaign":"formal-001", "scheduled_trials":540, "reconciled_trials":len(rows),
                  "unique_runs":len(seen), "blocks":60, "files_checksum_verified":files,
                  "protocol_sha256":PROTOCOL_SHA, "schedule_sha256":SCHEDULE_SHA, "campaign_manifest_sha256":sha(c/"campaign-manifest.json"), "reconciliation_passed":True}
