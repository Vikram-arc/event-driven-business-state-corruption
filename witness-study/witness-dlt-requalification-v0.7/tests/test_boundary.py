import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import boundary as b
from failure_gate import Gate

class LedgerStub:
    def __init__(self):self.receipts={}
    def execute(self,cmd):
        k=cmd["operation_id"]
        if k not in self.receipts:self.receipts[k]={"receipt_sha256":"abc","sequence":len(self.receipts)+1}
        return self.receipts[k]

def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
class GateTests(unittest.TestCase):
    def test_before_commit(self):
        with tempfile.TemporaryDirectory() as d:
            l=LedgerStub();log=Path(d)/"log";g=Gate(l,"AUTHORIZE","BEFORE_COMMIT",log,lambda x:None,canon)
            cmd={"kind":"AUTHORIZE","operation_id":"a"}
            with self.assertRaises(RuntimeError):g.execute(cmd)
            self.assertFalse(l.receipts)
            self.assertIsNone(json.loads(log.read_text())["committed_receipt_sha256"])
    def test_persistent_after_commit(self):
        with tempfile.TemporaryDirectory() as d:
            l=LedgerStub();log=Path(d)/"log";g=Gate(l,"AUTHORIZE","AFTER_COMMIT",log,lambda x:None,canon)
            cmd={"kind":"AUTHORIZE","operation_id":"a"}
            for _ in range(3):
                with self.assertRaises(RuntimeError):g.execute(cmd)
            self.assertEqual(len(l.receipts),1)
            rows=[json.loads(x) for x in log.read_text().splitlines()]
            self.assertEqual(len(rows),3)
            self.assertEqual({x["committed_receipt_sha256"] for x in rows},{"abc"})
    def test_other_operation_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            l=LedgerStub();log=Path(d)/"log";g=Gate(l,"REFUND","BEFORE_COMMIT",log,lambda x:None,canon)
            self.assertEqual(g.execute({"kind":"AUTHORIZE","operation_id":"a"})["sequence"],1)
            self.assertFalse(log.exists())
    def test_validation_before_injection(self):
        with tempfile.TemporaryDirectory() as d:
            def invalid(x):raise ValueError("invalid")
            l=LedgerStub();log=Path(d)/"log";g=Gate(l,"AUTHORIZE","AFTER_COMMIT",log,invalid,canon)
            with self.assertRaises(ValueError):g.execute({"kind":"AUTHORIZE"})
            self.assertFalse(l.receipts);self.assertFalse(log.exists())
    def test_all_five_precommit_paths_and_one_post(self):
        self.assertEqual({x[1] for x in b.CASES if x[2]=="BEFORE_COMMIT"},{"AUTHORIZE","RESERVE","SHIP","REFUND","RELEASE"})
        self.assertEqual(sum(x[2]=="AFTER_COMMIT" for x in b.CASES),1)
    def test_postcommit_is_not_local_success(self):
        e=b.expected("AUTHORIZE-POST")
        self.assertEqual(e["effects"][("AUTHORIZE",10000)],1)
        self.assertIsNone(e["payment"]);self.assertEqual(e["events"],{"OrderCreated":1})
    def test_compensation_separation(self):
        a=b.expected("REFUND-PRE");r=b.expected("RELEASE-PRE")
        self.assertEqual(a["payment"],"AUTHORIZED")
        self.assertEqual(a["stock"]["P100"],100)
        self.assertEqual(r["payment"],"REFUNDED")
        self.assertEqual(r["stock"]["P100"],98)
    def test_local_bypass_detected(self):
        oid="test"
        state={"order_id":oid,"orders":[{"id":oid}],"payments":[],"reservations":[],"shipments":[]}
        self.assertTrue(all(b.local_checks("AUTHORIZE-PRE",state,{"P100":100,"P200":5},oid).values()))
        state["payments"]=[{"order_id":oid,"status":"AUTHORIZED","amount":"100.00"}]
        self.assertFalse(b.local_checks("AUTHORIZE-PRE",state,{"P100":100,"P200":5},oid)["payment"])
if __name__=="__main__":unittest.main()
