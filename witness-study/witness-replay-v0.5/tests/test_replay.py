import hashlib,json,sys,tempfile,unittest,uuid
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import replay as r

class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=Path(self.tmp.name);(self.p/"target").mkdir()
        self.oid=str(uuid.uuid4());self.cid=str(uuid.uuid4());self.aid=str(uuid.uuid4())
        self.request={"customerId":self.cid,"items":[{"productId":"P100","quantity":2,"unitPrice":50.00}]}
        self.intent={"attempt_id":self.aid,"product_id":"P100","quantity":2,"unit_price_cents":5000,"expected_carrier_outcome":"BOOKED"}
        self.obs={"sample_started_seconds":60.1,"elapsed_seconds":60.2,"order":{"orderId":self.oid,"status":"CONFIRMED"}}
        self.save("request.json",self.request);self.save("response.json",{"orderId":self.oid})
        self.save("intent.json",self.intent)
        self.save("submission-started.json",{"request_sha256":r.sha(self.p/"target/request.json")})
        self.save("accepted.json",{"request_sha256":r.sha(self.p/"target/request.json"),"response_sha256":r.sha(self.p/"target/response.json"),"order_id":self.oid,"http_status":201})
        self.save("observation-60.json",self.obs)
    def tearDown(self):self.tmp.cleanup()
    def save(self,name,obj):(self.p/"target"/name).write_text(json.dumps(obj))
    def seal(self):
        (self.p/"SHA256SUMS").write_text("".join(f"{r.sha(x)}  {x.relative_to(self.p).as_posix()}\n" for x in sorted((self.p/"target").glob("*"))))
        return r.Sealed(self.p)
    def test_valid_intent(self):
        result=r.intent_and_observation(self.seal(),"target",self.cid)
        self.assertEqual(result["oid"],self.oid)
    def test_tamper(self):
        self.seal()
        self.save("intent.json",{})
        with self.assertRaises(ValueError):r.Sealed(self.p)
    def test_resealed_request_mismatch(self):
        self.request["items"][0]["unitPrice"]=60
        self.save("request.json",self.request)
        with self.assertRaises(ValueError):r.intent_and_observation(self.seal(),"target",self.cid)
    def test_resealed_intent_mismatch(self):
        self.intent["quantity"]=3
        self.save("intent.json",self.intent)
        with self.assertRaises(ValueError):r.intent_and_observation(self.seal(),"target",self.cid)
    def test_early_observation(self):
        self.obs["sample_started_seconds"]=59.9
        self.save("observation-60.json",self.obs)
        with self.assertRaises(ValueError):r.intent_and_observation(self.seal(),"target",self.cid)
    def test_mismatched_order(self):
        self.obs["order"]["orderId"]=str(uuid.uuid4())
        self.save("observation-60.json",self.obs)
        with self.assertRaises(ValueError):r.intent_and_observation(self.seal(),"target",self.cid)
    def test_no_unsealed_inputs(self):
        self.seal();self.save("extra.json",{})
        with self.assertRaises(ValueError):r.Sealed(self.p).read("target/extra.json")
    def test_detector_input_boundary(self):
        t=r.intent_and_observation(self.seal(),"target",self.cid)
        inputs={"events":[],"kafka_summary":{},"boundaries":[],"trace":{"order_id":self.oid},"state":{},"operational_before":{},"operational_after":{}}
        def evaluate_inputs(**kwargs):
            self.assertEqual(set(kwargs),{"order_id","intent","intent_verified","expected_outcome","state","events","kafka_summary","operational_before","operational_after","trace","observation","stock_before","stock_after","stock_isolated"})
            self.assertEqual(kwargs["intent"],{"request":self.request})
            self.assertIsNone(kwargs["events"]);self.assertFalse(kwargs["stock_isolated"])
            return {**{k:{} for k in ("detector_verdicts","detector_eligibility","evidence_readiness","evidence_quality","operational_components","detector_results","evaluation_errors","evaluation_costs")},"oracle_verdict":"INCONCLUSIVE"}
        report=r.replay_one(t,inputs,SimpleNamespace(evaluate_inputs=evaluate_inputs),
                            SimpleNamespace(evaluate=lambda *a:{"verified":False}))
        self.assertFalse(report["formal_analysis_eligible"])
        self.assertTrue(report["original_oracle_diagnostic"]["not_reference_truth"])
if __name__=="__main__":unittest.main()
