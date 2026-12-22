import collections
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import readiness as r

def intent(carrier="BOOKED"):
    return {"quantity":2,"unit_price_cents":5000,"expected_carrier_outcome":carrier}

class ReadinessTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(len(set(r.ORDER)),9)
        self.assertEqual(r.ORDER[:2],("CTRL-01","CMP-01"))
        self.assertEqual(len(r.FAULTS),6)
    def test_controls(self):
        for s in set(r.ORDER)-r.FAULTS:
            i=intent("FAILED" if s in r.CANCEL else "BOOKED")
            self.assertEqual(r.fixture_effects(s,i),r.contract(i))
    def test_six_faults_differ(self):
        for s in r.FAULTS:
            i=intent("FAILED" if s in r.CANCEL else "BOOKED")
            self.assertNotEqual(r.fixture_effects(s,i),r.contract(i))
    def test_compensation(self):
        i=intent("FAILED")
        c=r.fixture_effects("CMP-01",i)
        self.assertEqual(c[("REFUND",10000)],1)
        self.assertEqual(c[("RELEASE","P100",2)],0)
        self.assertEqual(r.contract(i)[("RELEASE","P100",2)],1)
    def test_propagated_mutations(self):
        self.assertEqual(r.fixture_effects("PAY-02",intent())[("AUTHORIZE",12000)],1)
        self.assertEqual(r.fixture_effects("INV-02",intent())[("AUTHORIZE",15000)],1)
        self.assertEqual(r.fixture_effects("INV-02",intent())[("RESERVE","P100",3)],1)
    def test_configuration(self):
        for s in r.ORDER:
            cfg=r.b.render(Path("/app"),Path("/integration"),Path("/authority"),"test")
            cfg=r.settings(cfg,s,"customer")
            active=[]
            for svc in r.b.APP_SERVICES:
                research=json.loads(cfg["services"][svc]["environment"]["SPRING_APPLICATION_JSON"])["research"]
                active.extend(v["scenario"] for k,v in research.items() if k.endswith("fault") and v["enabled"])
            self.assertEqual(active,[s] if s in r.FAULTS else [])
            shipping=json.loads(cfg["services"]["shipping-service"]["environment"]["SPRING_APPLICATION_JSON"])["research"]
            self.assertEqual(shipping["shipping-delay-ms"],25000 if s=="CTRL-02" else 0)
    def test_effect_extraction_and_rejections(self):
        snapshot={"entries":[
            {"command":{"order_id":"a","kind":"AUTHORIZE"},"effect":{"decision":"APPLIED","authorized_cents":10000}},
            {"command":{"order_id":"a","kind":"AUTHORIZE"},"effect":{"decision":"REJECTED","reason":"test"}},
            {"command":{"order_id":"other","kind":"AUTHORIZE"},"effect":{"decision":"APPLIED","authorized_cents":10000}},
        ]}
        result=r.effects(snapshot,"a")
        self.assertEqual(sum(result.values()),2)
        self.assertEqual(len(r.rows(result)),2)
    def test_lag(self):
        normal="\n".join(f"{g} orders.events 0 2 2 0 member host consumer" for g in r.b.APP_SERVICES)
        for suffix,passed in [("",True),("\norder-service orders.events 1 - 0 - member host consumer",True),
                             ("\norder-service orders.events 1 - 3 - member host consumer",False),
                             ("\norder-service orders.events 1 2 3 1 member host consumer",False)]:
            with tempfile.TemporaryDirectory() as temp,patch.object(r.b,"compose",return_value=normal+suffix):
                x=r.check_groups(Path(temp),"test")
                self.assertTrue(x["all_groups_seen"])
                self.assertEqual(x["all_numeric_lags_zero"],passed)
    def test_seal_excludes_credentials_and_db(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp);(p/"authority").mkdir();(p/"authority/ledger.sqlite").write_bytes(b"private")
            (p/"private.env").write_text("secret");(p/"summary.json").write_text("{}")
            r.seal(p)
            self.assertEqual((p/"SHA256SUMS").read_text(),r.sha(p/"summary.json")+"  summary.json\n")

if __name__=="__main__":unittest.main()

class CorrectedIsolationTests(unittest.TestCase):
    def test_unique_image_tags(self):
        cfg=r.b.render(Path("/app"),Path("/integration"),Path("/authority"),"test")
        self.assertEqual(r.BASE_PROJECT,"order-saga-witness-dlt")
        self.assertEqual({cfg["services"][s]["image"] for s in r.b.APP_SERVICES},
                         {f"order-saga-witness-dlt-{s}:v0.7" for s in r.b.APP_SERVICES})

    def test_legacy_running_blocks_corrected_candidate(self):
        with patch.object(r.b,"docker",side_effect=["","order-saga-witness-b01\n"]):
            with self.assertRaisesRegex(RuntimeError,"Another witness project"):
                r.b.original_stopped()

    def test_active_corrected_project_allowed_for_health_check(self):
        with patch.object(r.b,"docker",side_effect=["","order-saga-witness-dlt\n"]):
            r.b.original_stopped()

    def test_two_dlt_files_bound(self):
        manifest=json.loads((r.KIT/"dlt-fix-manifest.json").read_text())
        self.assertEqual(manifest["baseline_revision"],r.b.REV)
        self.assertEqual({Path(p).name for p in manifest["files"]},
                         {"KafkaErrorConfig.java","KafkaErrorConfigTest.java"})
        self.assertTrue(all(v["before"]!=v["after"] for v in manifest["files"].values()))
