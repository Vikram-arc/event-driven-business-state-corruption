"""Separate, effect-level reference evaluator.

No imports from the application, original oracle, D1-D5, fault configuration or
activation markers. Uses the standalone witness journal's integrity verifier.
A valid complete observation is a required integration contract, not assumed.
"""
from .ledger import digest, name, positive, verify_snapshot, require


def evaluate(intent, snapshot, observation):
    """Return bounded truth about simulated external effects; never full business-state truth."""
    try:
        verify_snapshot(snapshot)
        require(type(intent) is dict and set(intent)=={"attempt_id","product_id","quantity","unit_price_cents","expected_carrier_outcome"}, "Invalid expected contract")
        require(name(intent["attempt_id"]) and name(intent["product_id"])
                and positive(intent["quantity"]) and positive(intent["unit_price_cents"])
                and intent["expected_carrier_outcome"] in ("BOOKED","FAILED"), "Invalid expected contract values")
        fields = {"attempt_id","order_id","intent_sha256","snapshot_sha256",
                  "submission_accepted","correlation_verified","deadline_reached",
                  "boundary_coverage_verified","witness_window_closed","terminal_status"}
        require(type(observation) is dict and set(observation)==fields, "Invalid observation receipt")
        require(observation["attempt_id"]==intent["attempt_id"]
                and observation["intent_sha256"]==digest(intent)
                and observation["snapshot_sha256"]==snapshot["snapshot_sha256"]
                and name(observation["order_id"]), "Observation correlation mismatch")
        for flag in ("submission_accepted","correlation_verified","deadline_reached",
                     "boundary_coverage_verified","witness_window_closed"):
            require(observation[flag] is True, "Observation gate not proven: "+flag)
        require(observation["terminal_status"] in ("CONFIRMED","CANCELLED"), "Terminal state not observed")
        # The test controller must document the actual external backend configuration.
        policy_outcome = "BOOKED" if snapshot["configuration"]["carrier_policy"]=="SUCCEED" else "FAILED"
        require(policy_outcome == intent["expected_carrier_outcome"], "Carrier fixture/configuration mismatch")
    except (ValueError, TypeError, KeyError) as e:
        return {"verdict":"INCONCLUSIVE","scope":"simulated external effects ONLY",
                "reason":str(e),"checks":[]}

    records = [e for e in snapshot["entries"] if e["command"]["order_id"]==observation["order_id"]]
    by_kind = {k:[] for k in ("AUTHORIZE","REFUND","RESERVE","RELEASE","SHIP")}
    rejected = []
    for r in records:
        if r["effect"]["decision"]=="APPLIED":
            by_kind[r["command"]["kind"]].append(r)
        else:
            rejected.append(r)
    amount = intent["quantity"] * intent["unit_price_cents"]
    product = intent["product_id"]
    qty = intent["quantity"]
    cancellation = intent["expected_carrier_outcome"] == "FAILED"
    # Atomic effect receipts, not local tables, event payloads, or fault labels.
    authorizations = [e["effect"]["authorized_cents"] for e in by_kind["AUTHORIZE"]]
    refunds = [e["effect"]["refunded_cents"] for e in by_kind["REFUND"]]
    reserves = [(e["command"]["product_id"],e["effect"]["reserved_quantity"]) for e in by_kind["RESERVE"]]
    releases = [(e["command"]["product_id"],e["effect"]["released_quantity"]) for e in by_kind["RELEASE"]]
    shipments = [e["effect"]["carrier_outcome"] for e in by_kind["SHIP"]]
    expected_refunds = [amount] if cancellation else []
    expected_releases = [(product,qty)] if cancellation else []
    checks=[]
    def check(id,expected,observed):
        checks.append({"id":id,"expected":expected,"observed":observed,"pass":expected==observed})
    check("W-AUTH",[amount],authorizations)
    check("W-REFUND",expected_refunds,refunds)
    check("W-NET-AUTH",0 if cancellation else amount, sum(authorizations)-sum(refunds))
    check("W-RESERVE",[(product,qty)],reserves)
    check("W-RELEASE",expected_releases,releases)
    check("W-NET-STOCK",0 if cancellation else qty, sum(q for p,q in reserves if p==product)-sum(q for p,q in releases if p==product))
    check("W-CARRIER",[intent["expected_carrier_outcome"]],shipments)
    # Rejected external calls are retained but not classified as effects that occurred.
    # Separate status comparison is descriptive; do not reuse the local terminal state as truth.
    expected_status = "CANCELLED" if cancellation else "CONFIRMED"
    return {"verdict":"CORRECT" if all(c["pass"] for c in checks) else "CORRUPTED",
            "scope":"simulated external effects ONLY", "checks":checks,
            "target_receipts":len(records),"rejected_commands":len(rejected),
            "client_status_matches_expected": observation["terminal_status"]==expected_status,
            "snapshot_sha256":snapshot["snapshot_sha256"],"intent_sha256":digest(intent)}


def main():
    import argparse
    import json
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    for name_ in ("intent","snapshot","observation","output"):
        p.add_argument("--"+name_,required=True,type=Path)
    a=p.parse_args()
    result=evaluate(*[json.loads(getattr(a,n).read_text()) for n in ("intent","snapshot","observation")])
    with a.output.open("x") as f:
        json.dump(result,f,indent=2);f.write("\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    main()
