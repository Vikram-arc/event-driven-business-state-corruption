import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import argparse

SCRIPT=Path(__file__).resolve().parents[1]/"deployment_base.py"
spec=importlib.util.spec_from_file_location("deploy",SCRIPT)
d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)

class DeploymentTests(unittest.TestCase):
    def config(self):
        return d.render(Path("/separate/order-saga-witness"),Path("/separate/integration"),
                        Path("/private/run/authority"),"ledger-1234")
    def test_isolation_and_unique_host_ports(self):
        c=self.config();self.assertEqual(c["name"],"order-saga-witness-dlt")
        seen=[]
        for n,s in c["services"].items():
            self.assertNotIn("container_name",s)
            self.assertNotIn("network_mode",s)
            for port in s.get("ports",[]):
                h,p,_=port.split(":");self.assertEqual(h,"127.0.0.1");seen.append(p)
            for mount in s.get("volumes",[]):
                if isinstance(mount,str):
                    self.assertIn(mount.split(":")[0],c["volumes"])
                elif n in d.APP_SERVICES: self.fail("App cannot mount witness data")
        self.assertEqual(len(set(seen)),len(seen))
        self.assertNotIn("8081",seen);self.assertNotIn("9092",seen)
        self.assertEqual(c["services"]["grafana"]["profiles"],["dashboard"])
    def test_witness_authority_and_faults_disabled(self):
        c=self.config()
        for n in d.APP_SERVICES:
            s=c["services"][n]
            settings=json.loads(s["environment"]["SPRING_APPLICATION_JSON"])
            self.assertFalse(settings["research"]["fault"]["enabled"])
            self.assertFalse(settings["research"]["payment-fault"]["enabled"])
            self.assertFalse(settings["research"]["inventory-fault"]["enabled"])
            if n in d.EFFECT_SERVICES:
                self.assertEqual(settings["research"]["witness"],{"enabled":True,"url":"http://witness:8765","ledger-id":"ledger-1234"})
                self.assertEqual(s["depends_on"]["witness"]["condition"],"service_healthy")
                self.assertIn("WITNESS_APP_TOKEN",s["environment"]["RESEARCH_WITNESS_TOKEN"])
            else: self.assertNotIn("witness",settings["research"])
        self.assertEqual(c["services"]["witness"]["volumes"][1]["source"],"/private/run/authority")
    def test_kafka_advertisement_and_postgres_storage(self):
        c=self.config()
        self.assertIn("127.0.0.1:19092:9092",c["services"]["kafka"]["ports"])
        self.assertEqual(c["services"]["kafka"]["environment"]["KAFKA_ADVERTISED_LISTENERS"],"PLAINTEXT://kafka:19092,EXTERNAL://localhost:19092")
        self.assertIn("kafka-data:/var/lib/kafka/data",c["services"]["kafka"]["volumes"])
        self.assertIn("postgres-data:/var/lib/postgresql/data",c["services"]["postgres"]["volumes"])
        self.assertIn("--memory.max-traces=1000",c["services"]["jaeger"]["command"])
    def test_original_running_blocks(self):
        with patch.object(d,"docker",return_value="abc\n"):
            with self.assertRaisesRegex(RuntimeError,"Original order-saga is running"):d.original_stopped()
    def test_project_reuse_blocks(self):
        with patch.object(d,"docker",return_value="abc\n"):
            with self.assertRaisesRegex(RuntimeError,"already has containers"):d.project_empty()
    def test_memory_units(self):
        self.assertEqual(d.to_bytes("3.515GiB"),int(3.515*1024**3))
        self.assertEqual(d.to_bytes("404.3MiB"),int(404.3*1024**2))
        self.assertEqual(d.to_bytes("0B"),0)
    def test_resources_over_limit_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(d,"docker",side_effect=["1000000000\n",json.dumps({"Name":"x","MemUsage":"900MB / 1GB"})]):
                with self.assertRaisesRegex(RuntimeError,"80%"):d.resource(Path(tmp))
    def test_cluster_identity_is_ledger_specific(self):
        self.assertNotEqual(d.cluster_id("ledger-a"),d.cluster_id("ledger-b"))
        self.assertEqual(len(d.cluster_id("ledger-a")),22)
        self.assertEqual(self.config()["services"]["kafka"]["environment"]["CLUSTER_ID"],d.cluster_id("ledger-1234"))
    def test_smoke_cannot_be_repeated(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);(run/"smoke").mkdir()
            with patch.object(d,"load",return_value=(run,{})), patch.object(d,"check_all") as check:
                with self.assertRaisesRegex(RuntimeError,"already exists"):
                    d.smoke(argparse.Namespace(run=tmp,authorize_smoke=True))
                check.assert_not_called()
    def test_config_secrets_are_placeholders(self):
        c=self.config();text=json.dumps(c)
        self.assertNotIn("WITNESS_APP_TOKEN=abc",text)
        self.assertIn("${WITNESS_APP_TOKEN:",text)
        self.assertIn("${WITNESS_DB_PASSWORD:",text)
    def test_render_does_not_change_template(self):
        before=(d.KIT/"compose-template.json").read_bytes()
        self.config()
        self.assertEqual(before,(d.KIT/"compose-template.json").read_bytes())
    def test_duplicate_run_refused_before_any_source_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError,"already exists"):
                d.prepare(argparse.Namespace(app="/fake",integration="/fake2",run=tmp))

if __name__=="__main__":unittest.main()
