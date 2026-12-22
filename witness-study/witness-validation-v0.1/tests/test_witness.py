from copy import deepcopy
import concurrent.futures
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from witness.ledger import Ledger, digest, verify_snapshot
from witness.reference import evaluate
from witness.server import make_handler


class WitnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.n=0

    def ledger(self, carrier="SUCCEED", stock=100):
        self.n+=1
        return Ledger.create(self.root/f"ledger-{self.n}.db",f"ledger-{self.n}",{"P100":stock},carrier)

    def effect(self,L,kind,key=None,order="target",**payload):
        self.n+=1
        return L.execute({"operation_id":key or f"op-{self.n}","order_id":order,"kind":kind,**payload})

    def workflow(self,L,amount=10000,qty=2,refund=None,release=None,product="P100"):
        self.effect(L,"AUTHORIZE",amount_cents=amount)
        self.effect(L,"RESERVE",product_id=product,quantity=qty)
        self.effect(L,"SHIP")
        if refund is not None:self.effect(L,"REFUND",amount_cents=refund)
        if release is not None:self.effect(L,"RELEASE",product_id=product,quantity=release)

    def context(self,L,expected="BOOKED",**overrides):
        i={"attempt_id":"a1","product_id":"P100","quantity":2,"unit_price_cents":5000,"expected_carrier_outcome":expected}
        s=L.snapshot()
        o={"attempt_id":"a1","order_id":"target","intent_sha256":digest(i),"snapshot_sha256":s["snapshot_sha256"],
           "submission_accepted":True,"correlation_verified":True,"deadline_reached":True,
           "boundary_coverage_verified":True,"witness_window_closed":True,
           "terminal_status":"CONFIRMED" if expected=="BOOKED" else "CANCELLED"}
        o.update(overrides)
        return i,s,o

    def verdict(self,L,expected="BOOKED",**overrides):
        return evaluate(*self.context(L,expected,**overrides))

    def test_success_correct(self):
        L=self.ledger();self.workflow(L)
        self.assertEqual(self.verdict(L)["verdict"],"CORRECT")

    def test_legitimate_cancel_correct(self):
        L=self.ledger("FAIL");self.workflow(L,refund=10000,release=2)
        self.assertEqual(self.verdict(L,"FAILED")["verdict"],"CORRECT")

    def test_incorrect_authorization(self):
        L=self.ledger();self.workflow(L,amount=11000)
        r=self.verdict(L);self.assertEqual(r["verdict"],"CORRUPTED")
        self.assertIn("W-AUTH",[c["id"] for c in r["checks"] if not c["pass"]])

    def test_incorrect_reservation(self):
        L=self.ledger();self.workflow(L,qty=3)
        self.assertEqual(self.verdict(L)["verdict"],"CORRUPTED")

    def test_consistently_propagated_quantity_and_amount(self):
        L=self.ledger();self.workflow(L,qty=3,amount=15000)
        self.assertEqual(self.verdict(L)["verdict"],"CORRUPTED")

    def test_missing_release(self):
        L=self.ledger("FAIL");self.workflow(L,refund=10000)
        r=self.verdict(L,"FAILED");self.assertEqual(r["verdict"],"CORRUPTED")
        self.assertIn("W-NET-STOCK",[c["id"] for c in r["checks"] if not c["pass"]])

    def test_missing_refund(self):
        L=self.ledger("FAIL");self.workflow(L,release=2)
        self.assertEqual(self.verdict(L,"FAILED")["verdict"],"CORRUPTED")

    def test_wrong_partial_refund(self):
        L=self.ledger("FAIL");self.workflow(L,refund=9000,release=2)
        self.assertEqual(self.verdict(L,"FAILED")["verdict"],"CORRUPTED")

    def test_accepted_wrong_auth_even_when_refunded(self):
        L=self.ledger("FAIL");self.workflow(L,amount=11000,refund=11000,release=2)
        r=self.verdict(L,"FAILED")
        self.assertEqual(r["verdict"],"CORRUPTED")
        self.assertTrue(next(c for c in r["checks"] if c["id"]=="W-NET-AUTH")["pass"])

    def test_idempotency_exact_retry(self):
        L=self.ledger()
        a=self.effect(L,"AUTHORIZE",key="a",amount_cents=10000)
        b=self.effect(L,"AUTHORIZE",key="a",amount_cents=10000)
        self.assertEqual(a,b);self.assertEqual(len(L.snapshot()["entries"]),1)

    def test_idempotency_key_conflict(self):
        L=self.ledger();self.effect(L,"AUTHORIZE",key="a",amount_cents=10000)
        with self.assertRaises(ValueError): self.effect(L,"AUTHORIZE",key="a",amount_cents=11000)
        self.assertEqual(len(L.snapshot()["entries"]),1)

    def test_concurrent_idempotency(self):
        L=self.ledger()
        command={"operation_id":"parallel","order_id":"target","kind":"AUTHORIZE","amount_cents":10000}
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            results=list(ex.map(L.execute,[command]*16))
        self.assertTrue(all(x==results[0] for x in results))
        self.assertEqual(len(L.snapshot()["entries"]),1)

    def test_concurrent_distinct_reservations(self):
        L=self.ledger(stock=10)
        commands=[{"operation_id":f"c{i}","order_id":f"order{i}","kind":"RESERVE","product_id":"P100","quantity":1} for i in range(20)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            receipts=list(ex.map(L.execute,commands))
        self.assertEqual(sum(r["effect"]["decision"]=="APPLIED" for r in receipts),10)
        self.assertEqual(verify_snapshot(L.snapshot())["stock"]["P100"],0)

    def test_duplicate_distinct_authorization_corrupted(self):
        L=self.ledger();self.workflow(L);self.effect(L,"AUTHORIZE",amount_cents=10000)
        self.assertEqual(self.verdict(L)["verdict"],"CORRUPTED")

    def test_refund_overbalance_rejected(self):
        L=self.ledger()
        r=self.effect(L,"REFUND",amount_cents=100)
        self.assertEqual(r["effect"]["decision"],"REJECTED")
        self.assertEqual(verify_snapshot(L.snapshot())["auth"],{})

    def test_release_overreservation_rejected(self):
        L=self.ledger()
        r=self.effect(L,"RELEASE",quantity=2,product_id="P100")
        self.assertEqual(r["effect"]["decision"],"REJECTED")
        self.assertEqual(verify_snapshot(L.snapshot())["stock"],{"P100":100})

    def test_wrong_product_rejected(self):
        L=self.ledger();r=self.effect(L,"RESERVE",quantity=1,product_id="P200")
        self.assertEqual(r["effect"]["decision"],"REJECTED")

    def test_no_claimed_effect_or_scenario_allowed(self):
        L=self.ledger()
        for extras in ({"scenario":"PAY-00"},{"decision":"APPLIED"},{"expected_amount":10000}):
            with self.assertRaises(ValueError):
                self.effect(L,"AUTHORIZE",amount_cents=10000,**extras)

    def test_invalid_money_and_quantities(self):
        L=self.ledger()
        for invalid in (True,False,0,-1,1.5,"100"):
            with self.assertRaises(ValueError):self.effect(L,"AUTHORIZE",amount_cents=invalid)
            with self.assertRaises(ValueError):self.effect(L,"RESERVE",quantity=invalid,product_id="P100")

    def test_carrier_controls_outcome(self):
        L=self.ledger("FAIL")
        self.assertEqual(self.effect(L,"SHIP")["effect"]["carrier_outcome"],"FAILED")
        with self.assertRaises(ValueError):self.effect(L,"SHIP",carrier_outcome="BOOKED")

    def test_warmup_isolation(self):
        L=self.ledger()
        self.effect(L,"AUTHORIZE",order="warmup",amount_cents=10000)
        self.effect(L,"RESERVE",order="warmup",product_id="P100",quantity=2)
        self.effect(L,"SHIP",order="warmup")
        self.workflow(L)
        r=self.verdict(L)
        self.assertEqual(r["verdict"],"CORRECT")
        self.assertEqual(r["target_receipts"],3)

    def test_not_terminal_inconclusive(self):
        L=self.ledger();self.workflow(L)
        self.assertEqual(self.verdict(L,terminal_status="RESERVED")["verdict"],"INCONCLUSIVE")

    def test_missing_evidence_gates(self):
        L=self.ledger();self.workflow(L)
        for flag in ("submission_accepted","correlation_verified","deadline_reached","boundary_coverage_verified","witness_window_closed"):
            self.assertEqual(self.verdict(L,**{flag:False})["verdict"],"INCONCLUSIVE")
            self.assertEqual(self.verdict(L,**{flag:1})["verdict"],"INCONCLUSIVE")

    def test_correlation_mismatch(self):
        L=self.ledger();self.workflow(L)
        self.assertEqual(self.verdict(L,intent_sha256="wrong")["verdict"],"INCONCLUSIVE")

    def test_snapshot_binding(self):
        L=self.ledger();self.workflow(L)
        self.assertEqual(self.verdict(L,snapshot_sha256="wrong")["verdict"],"INCONCLUSIVE")

    def test_mismatched_carrier_configuration(self):
        L=self.ledger();self.workflow(L)
        self.assertEqual(self.verdict(L,"FAILED")["verdict"],"INCONCLUSIVE")

    def test_snapshot_tamper(self):
        L=self.ledger();self.workflow(L)
        i,s,o=self.context(L)
        s["entries"][0]["effect"]["authorized_cents"]=9000
        self.assertEqual(evaluate(i,s,o)["verdict"],"INCONCLUSIVE")

    def test_rehashed_effect_inconsistent_with_backend(self):
        L=self.ledger();self.workflow(L)
        i,s,o=self.context(L)
        s["entries"][0]["effect"]["authorized_cents"]=9000
        prev=digest(s["configuration"])
        for entry in s["entries"]:
            entry["previous_sha256"]=prev
            entry["receipt_sha256"]=digest({k:v for k,v in entry.items() if k!="receipt_sha256"})
            prev=entry["receipt_sha256"]
        s["head_sha256"]=prev
        s["snapshot_sha256"]=digest({k:v for k,v in s.items() if k!="snapshot_sha256"})
        o["snapshot_sha256"]=s["snapshot_sha256"]
        self.assertEqual(evaluate(i,s,o)["verdict"],"INCONCLUSIVE")

    def test_append_only_sql(self):
        L=self.ledger();self.workflow(L)
        with sqlite3.connect(L.path) as db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE receipts SET data='{}'")
            with self.assertRaises(sqlite3.IntegrityError):db.execute("DELETE FROM receipts")
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE config SET data='{}'")

    def test_create_cannot_overwrite(self):
        L=self.ledger();self.workflow(L)
        with self.assertRaises(FileExistsError):Ledger.create(L.path,"new",{"P100":20},"FAIL")

    def test_client_status_is_separately_reported(self):
        L=self.ledger();self.workflow(L)
        r=self.verdict(L,terminal_status="CANCELLED")
        self.assertEqual(r["verdict"],"CORRECT")
        self.assertFalse(r["client_status_matches_expected"])

    def test_http_effect_access(self):
        L=self.ledger();token="x"*24
        server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(L,token))
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        url=f"http://127.0.0.1:{server.server_port}"
        body=json.dumps({"operation_id":"http-op","order_id":"target","kind":"AUTHORIZE","amount_cents":10000}).encode()
        with self.assertRaises(HTTPError) as ctx:
            urlopen(Request(url+"/effects",data=body,method="POST"),timeout=3)
        self.assertEqual(ctx.exception.code,401)
        req=Request(url+"/effects",data=body,method="POST",headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        with urlopen(req,timeout=3) as response:r=json.load(response)
        self.assertEqual(r["effect"]["authorized_cents"],10000)
        with self.assertRaises(HTTPError) as ctx:urlopen(url+"/snapshot",timeout=3)
        self.assertEqual(ctx.exception.code,404)

if __name__=="__main__":unittest.main()
