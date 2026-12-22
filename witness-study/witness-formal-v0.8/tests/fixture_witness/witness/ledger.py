"""Authoritative *simulated* effect endpoint. No access to D1-D5, oracle or intent."""
from contextlib import closing
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

VERSION = "witness-ledger-0.1"
KINDS = {"AUTHORIZE", "REFUND", "RESERVE", "RELEASE", "SHIP"}
MAX_VALUE = 10**12


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def name(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value))


def positive(value):
    return type(value) is int and 0 < value <= MAX_VALUE


def validate_config(config):
    require(type(config) is dict and set(config) == {"ledger_id", "initial_stock", "carrier_policy", "version"}, "Invalid ledger configuration")
    require(config["version"] == VERSION and name(config["ledger_id"]), "Invalid ledger identity")
    stock = config["initial_stock"]
    require(type(stock) is dict and bool(stock) and all(name(k) and type(v) is int and 0 <= v <= MAX_VALUE for k,v in stock.items()), "Invalid initial stock")
    require(config["carrier_policy"] in ("SUCCEED", "FAIL"), "Invalid carrier policy")
    return config


def validate_command(command):
    require(type(command) is dict, "Command must be an object")
    kind = command.get("kind")
    require(kind in KINDS, "Unknown operation")
    required = {"operation_id", "order_id", "kind"}
    if kind in {"AUTHORIZE", "REFUND"}:
        required.add("amount_cents")
    elif kind in {"RESERVE", "RELEASE"}:
        required |= {"product_id", "quantity"}
    require(set(command) == required, "Unexpected/missing command fields")
    require(name(command["operation_id"]) and name(command["order_id"]), "Invalid operation/order ID")
    if kind in {"AUTHORIZE", "REFUND"}:
        require(positive(command["amount_cents"]), "Amount must be a positive integer in cents")
    elif kind in {"RESERVE", "RELEASE"}:
        require(name(command["product_id"]) and positive(command["quantity"]), "Invalid product/quantity")
    return command


def initial_state(config):
    return {"stock": dict(config["initial_stock"]), "auth": {}, "net_reserved": {}, "shipping": set()}


def apply_effect(config, state, command):
    """Execute against the endpoint's own state, not application projections."""
    kind = command["kind"]
    order = command["order_id"]
    if kind == "AUTHORIZE":
        amount = command["amount_cents"]
        state["auth"][order] = state["auth"].get(order, 0) + amount
        return {"decision": "APPLIED", "authorized_cents": amount}
    if kind == "REFUND":
        amount = command["amount_cents"]
        balance = state["auth"].get(order, 0)
        if amount > balance:
            return {"decision": "REJECTED", "reason": "EXCEEDS_OPEN_AUTHORIZATION"}
        state["auth"][order] = balance - amount
        return {"decision": "APPLIED", "refunded_cents": amount}
    if kind in {"RESERVE", "RELEASE"}:
        product, qty = command["product_id"], command["quantity"]
        key = (order, product)
        if product not in state["stock"]:
            return {"decision": "REJECTED", "reason": "UNKNOWN_PRODUCT"}
        reserved = state["net_reserved"].get(key, 0)
        if kind == "RESERVE":
            if qty > state["stock"][product]:
                return {"decision": "REJECTED", "reason": "INSUFFICIENT_STOCK"}
            state["stock"][product] -= qty
            state["net_reserved"][key] = reserved + qty
            return {"decision": "APPLIED", "reserved_quantity": qty}
        if qty > reserved:
            return {"decision": "REJECTED", "reason": "EXCEEDS_OPEN_RESERVATION"}
        state["stock"][product] += qty
        state["net_reserved"][key] = reserved - qty
        return {"decision": "APPLIED", "released_quantity": qty}
    # Carrier outcome is imposed by the independent backend configuration,
    # never passed in the application's command.
    if order in state["shipping"]:
        return {"decision": "REJECTED", "reason": "DUPLICATE_SHIPMENT_ATTEMPT"}
    state["shipping"].add(order)
    return {"decision": "APPLIED", "carrier_outcome": "BOOKED" if config["carrier_policy"] == "SUCCEED" else "FAILED"}


def verify_snapshot(snapshot):
    """Validate whole journal, receipt hashes, sequencing, command uniqueness and replay."""
    require(type(snapshot) is dict and set(snapshot) == {"configuration", "entries", "head_sha256", "snapshot_sha256"}, "Invalid snapshot fields")
    require(digest({k:v for k,v in snapshot.items() if k != "snapshot_sha256"}) == snapshot["snapshot_sha256"], "Snapshot digest mismatch")
    config = validate_config(snapshot["configuration"])
    require(type(snapshot["entries"]) is list, "Invalid entries")
    previous = digest(config)
    state = initial_state(config)
    seen = set()
    for seq, entry in enumerate(snapshot["entries"], 1):
        require(type(entry) is dict and set(entry) == {"sequence","recorded_at","previous_sha256","command","effect","receipt_sha256"}, "Invalid receipt fields")
        require(type(entry["sequence"]) is int and entry["sequence"] == seq and entry["previous_sha256"] == previous, "Journal gap or broken chain")
        require(isinstance(entry["recorded_at"], str), "Invalid timestamp")
        require(digest({k:v for k,v in entry.items() if k != "receipt_sha256"}) == entry["receipt_sha256"], "Receipt digest mismatch")
        command = validate_command(entry["command"])
        require(command["operation_id"] not in seen, "Duplicate operation ID")
        seen.add(command["operation_id"])
        require(apply_effect(config, state, command) == entry["effect"], "Effect inconsistent with ledger replay")
        previous = entry["receipt_sha256"]
    require(snapshot["head_sha256"] == previous, "Journal head mismatch")
    return state


class Ledger:
    """SQLite serializes updates; append-only triggers and chained receipts are integrity aids, not signatures."""
    def __init__(self, path):
        self.path = Path(path)
        require(self.path.is_file(), "Ledger must be initialized first")

    @classmethod
    def create(cls, path, ledger_id, stock, carrier_policy):
        path = Path(path)
        config = validate_config({"version": VERSION, "ledger_id": ledger_id,
                                  "initial_stock": stock, "carrier_policy": carrier_policy})
        with path.open("xb"):
            pass
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE config (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
                CREATE TABLE receipts (sequence INTEGER PRIMARY KEY, operation_id TEXT NOT NULL UNIQUE, data TEXT NOT NULL);
                CREATE TRIGGER config_update BEFORE UPDATE ON config BEGIN SELECT RAISE(ABORT,'immutable config'); END;
                CREATE TRIGGER config_delete BEFORE DELETE ON config BEGIN SELECT RAISE(ABORT,'immutable config'); END;
                CREATE TRIGGER receipts_update BEFORE UPDATE ON receipts BEGIN SELECT RAISE(ABORT,'append only'); END;
                CREATE TRIGGER receipts_delete BEFORE DELETE ON receipts BEGIN SELECT RAISE(ABORT,'append only'); END;
            """)
            db.execute("INSERT INTO config VALUES (1,?)", (canonical(config).decode(),))
        return cls(path)

    def _snapshot(self, db):
        config = json.loads(db.execute("SELECT data FROM config WHERE id=1").fetchone()[0])
        entries = []
        for sequence, op_id, raw in db.execute("SELECT sequence, operation_id, data FROM receipts ORDER BY sequence"):
            entry = json.loads(raw)
            require(entry["sequence"] == sequence and entry["command"]["operation_id"] == op_id, "SQL journal index mismatch")
            entries.append(entry)
        snapshot = {"configuration": config, "entries": entries,
                    "head_sha256": entries[-1]["receipt_sha256"] if entries else digest(config)}
        snapshot["snapshot_sha256"] = digest(snapshot)
        return snapshot

    def snapshot(self):
        uri = self.path.resolve().as_uri()+"?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
            db.execute("BEGIN")
            result = self._snapshot(db)
            verify_snapshot(result)
            return result

    def execute(self, command):
        command = validate_command(command)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snap = self._snapshot(db)
            state = verify_snapshot(snap)
            for receipt in snap["entries"]:
                if receipt["command"]["operation_id"] == command["operation_id"]:
                    require(receipt["command"] == command, "Idempotency key reused with different request")
                    return receipt
            effect = apply_effect(snap["configuration"], state, command)
            receipt = {"sequence":len(snap["entries"])+1,
                       "recorded_at": utc_now(),
                       "previous_sha256":snap["head_sha256"],
                       "command":command, "effect":effect}
            receipt["receipt_sha256"] = digest(receipt)
            db.execute("INSERT INTO receipts VALUES (?,?,?)",
                       (receipt["sequence"], command["operation_id"], canonical(receipt).decode()))
            return receipt
