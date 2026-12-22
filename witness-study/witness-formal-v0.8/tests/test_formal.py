import collections,copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(Path(__file__).resolve().parent/'fixture_witness'))
import core as c
import worker
import analyze
from witness import ledger,reference

class TestDesign(unittest.TestCase):
    def test_schedule(self):
        rows=c.schedule()
        self.assertEqual(rows,c.schedule());self.assertEqual(len(rows),90)
        self.assertEqual(collections.Counter(r['scenario'] for r in rows),{s:10 for s in c.SCENARIOS})
        self.assertEqual(len({r['project'] for r in rows}),90)
        self.assertEqual([r['trial_number'] for r in rows],list(range(1,91)))
        for block in range(1,11):
            rs=[r for r in rows if r['block']==block]
            self.assertEqual(set(r['scenario'] for r in rs),set(c.SCENARIOS))
            for k in ('quantity','unit_price_cents','monetary_delta_cents','quantity_delta'):
                self.assertEqual(len({r[k] for r in rs}),1)
            for r in rs:
                self.assertTrue(2<=r['quantity']<=5 and 1000<=r['unit_price_cents']<=20000)
                self.assertIn(r['monetary_delta_cents'],[100,500,1000,2500])
                self.assertIn(r['quantity_delta'],[1,2])
                self.assertEqual(r['carrier_policy'],'FAIL' if r['scenario'] in c.CANCEL else 'SUCCEED')
    def test_parameterization(self):
        services=('order-service','payment-service','inventory-service','shipping-service','order-view-service')
        for row in c.schedule():
            defaults={'research':{'fault':{'enabled':False},'payment-fault':{'enabled':False},'inventory-fault':{'enabled':False},'shipping-delay-ms':0}}
            cfg={'services':{s:{'environment':{'SPRING_APPLICATION_JSON':json.dumps(defaults)}} for s in services}}
            result=c.settings(cfg,row,'customer',services)
            maps={s:json.loads(result['services'][s]['environment']['SPRING_APPLICATION_JSON'])['research'] for s in services}
            enabled=[(s,k) for s,v in maps.items() for k in ('fault','payment-fault','inventory-fault') if v[k]['enabled']]
            exp={'PAY-01':('order-service','fault'),'PAY-02':('order-service','fault'),'INV-02':('order-service','fault'),'PAY-03':('payment-service','payment-fault'),'INV-01':('inventory-service','inventory-fault'),'CMP-01':('inventory-service','inventory-fault')}
            self.assertEqual(enabled,[exp[row['scenario']]] if row['scenario'] in exp else [])
            if enabled:
                svc,key=enabled[0];fault=maps[svc][key]
                if key=='inventory-fault':self.assertEqual(fault['target-quantity'],row['quantity'])
                else:self.assertEqual(fault['customer-id'],'customer')
                if 'quantity-delta' in fault:self.assertEqual(fault['quantity-delta'],row['quantity_delta'])
                for k in ('total-delta','unit-price-delta','amount-delta'):
                    if k in fault:self.assertEqual(fault[k],c.money(row['monetary_delta_cents']))
            self.assertEqual(maps['shipping-service']['shipping-delay-ms'],25000 if row['scenario']=='CTRL-02' else 0)
    def test_seal_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'x').write_text('a');(p/'SHA256SUMS').write_text(c.sha(p/'x')+'  x\n')
            self.assertEqual(len(c.verify_seal(p)),1)
            (p/'x').write_text('b')
            with self.assertRaises(RuntimeError):c.verify_seal(p)
    def test_unsealed_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);c.write(p/'x.json',{})
            with self.assertRaises(RuntimeError):c.get(p,{},'x.json')
    def test_continuity(self):
        ids={'witness':{'image_id':'i'}}
        r={'witness_config_verified':True,'containers':{'witness':{'container_id':'c','image_id':'i','restart_count':0}}}
        self.assertTrue(c.continuity([r,copy.deepcopy(r)],ids,{}))
        r2=copy.deepcopy(r);r2['containers']['witness']['container_id']='other'
        self.assertFalse(c.continuity([r,r2],ids,{}))
        r2=copy.deepcopy(r);r2['containers']['witness']['restart_count']=1
        self.assertFalse(c.continuity([r,r2],ids,{}))

    def test_invalid_disposition(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);row=c.schedule()[0];case=out/c.case_name(row);case.mkdir()
            c.write(out/'frozen-protocol.json',{})
            c.write(case/'case-error.json',{'automatic_retry':False})
            (case/'SHA256SUMS').write_text(c.sha(case/'case-error.json')+'  case-error.json\n')
            seal=c.verify_seal(case)
            path=out/'disposition-001.json'
            c.write(path,{'row':row,'case_seal_sha256':c.sha(case/'SHA256SUMS'),'frozen_protocol_sha256':c.sha(out/'frozen-protocol.json'),
                'disposition':'INVALID_TECHNICAL','project_stopped':True,'manual_review':True,'replacement_authorized':False,
                'reason':'Reviewed infrastructure failure','error_sha256':seal['case-error.json'],'target_submission_started':False,'target_accepted':False})
            c.write_hash(path.with_suffix('.sha256'),c.sha(path))
            self.assertEqual(c.invalid_disposition(out,row,case,seal)['disposition'],'INVALID_TECHNICAL')
            with self.assertRaises(RuntimeError):c.invalid_disposition(out,row,case,{**seal,'acquisition-summary.json':'x'})
    def test_metrics(self):
        rows=[{'execution_valid':True,'reference':'CORRUPTED','detectors':{'D5':'ALERT'}},
              {'execution_valid':True,'reference':'CORRUPTED','detectors':{'D5':'INCONCLUSIVE'}},
              {'execution_valid':True,'reference':'CORRECT','detectors':{'D5':'NO_ALERT'}},
              {'execution_valid':False,'reference':'CORRUPTED','detectors':{'D5':'ALERT'}},
              {'execution_valid':True,'reference':'INCONCLUSIVE','detectors':{'D5':'ALERT'}}]
        m=c.outcome_metrics(rows)
        self.assertEqual(m['valid_reference_resolved'],3)
        self.assertEqual(m['metrics']['D5']['conservative_coverage'],.5)
        self.assertEqual(m['metrics']['D5']['unresolved_corrupted'],1)
        self.assertEqual(m['metrics']['D5']['TN'],1)
        self.assertEqual(m['D5_minus_D4_coverage_pp'],50)
        self.assertIsNone(c.outcome_metrics([])['metrics']['D5']['conservative_coverage'])

class TestReference(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        p=Path(self.temp.name)/'db.sqlite';ledger.Ledger.create(p,'ledger-test',c.INITIAL,'SUCCEED')
        self.ld=ledger.Ledger(p);self.initial=self.ld.snapshot()
        self.effect('warm','AUTHORIZE',amount_cents=1000)
        self.effect('warm','RESERVE',product_id='P100',quantity=1)
        self.effect('warm','SHIP')
        self.warm=self.ld.snapshot()
    def tearDown(self):self.temp.cleanup()
    def effect(self,oid,kind,**extra):
        self.ld.execute({'order_id':oid,'operation_id':oid+':'+kind,'kind':kind,**extra})
    def payload(self):
        final=self.ld.snapshot()
        def tx(oid,qty,price):
            return {'oid':oid,'attempt':'attempt-'+oid,'intent':{'attempt_id':'attempt-'+oid,'product_id':'P100','quantity':qty,'unit_price_cents':price,'expected_carrier_outcome':'BOOKED'},'observation':{'sample_started_seconds':60.1,'order':{'status':'CONFIRMED'}}}
        return {'target':tx('target',2,5000),'warmup':tx('warm',1,1000),'snapshots':{'initial':self.initial,'warm':self.warm,'before':self.warm,'deadline':final,'settle':final,'closed':final},
                'custody':{'qualified_runtime':True,'ledger_id':'ledger-test','initial_stock':c.INITIAL,'project_stopped':True,'drained':True,'runtime_snapshot_digests':[self.initial['snapshot_sha256'],self.warm['snapshot_sha256'],final['snapshot_sha256']]}}
    def success(self,amount=10000):
        self.effect('target','AUTHORIZE',amount_cents=amount);self.effect('target','RESERVE',product_id='P100',quantity=2);self.effect('target','SHIP')
    def result(self,p=None):return worker.reference_result(self.payload() if p is None else p,ledger,reference)['result']

    def test_compensation(self):
        p=Path(self.temp.name)/'cancel.sqlite';ledger.Ledger.create(p,'ledger-test',c.INITIAL,'FAIL');self.ld=ledger.Ledger(p);self.initial=self.ld.snapshot()
        for oid,amount,qty in [('warm',1000,1),('target',10000,2)]:
            self.effect(oid,'AUTHORIZE',amount_cents=amount);self.effect(oid,'RESERVE',product_id='P100',quantity=qty);self.effect(oid,'SHIP')
            self.effect(oid,'REFUND',amount_cents=amount)
            if oid=='warm':
                self.effect(oid,'RELEASE',product_id='P100',quantity=qty);self.warm=self.ld.snapshot()
        p=self.payload()
        for name in ('target','warmup'):
            p[name]['intent']['expected_carrier_outcome']='FAILED';p[name]['observation']['order']['status']='CANCELLED'
        self.assertEqual(self.result(p)['verdict'],'CORRUPTED')
        self.effect('target','RELEASE',product_id='P100',quantity=2)
        p=self.payload()
        for name in ('target','warmup'):
            p[name]['intent']['expected_carrier_outcome']='FAILED';p[name]['observation']['order']['status']='CANCELLED'
        self.assertEqual(self.result(p)['verdict'],'CORRECT')
    def test_success(self):self.success();self.assertEqual(self.result()['verdict'],'CORRECT')
    def test_corrupted(self):self.success(11000);self.assertEqual(self.result()['verdict'],'CORRUPTED')
    def test_no_effects(self):self.assertEqual(self.result()['verdict'],'CORRUPTED')
    def test_nonterminal(self):
        self.success();p=self.payload();p['target']['observation']['order']['status']='PENDING'
        self.assertEqual(self.result(p)['verdict'],'INCONCLUSIVE')
    def test_unqualified(self):
        self.success();p=self.payload();p['custody']['qualified_runtime']=False
        self.assertEqual(self.result(p)['verdict'],'INCONCLUSIVE')
    def test_unstable(self):
        self.success();p=self.payload();p['snapshots']['deadline']=self.warm
        self.assertEqual(self.result(p)['verdict'],'INCONCLUSIVE')
    def test_not_drained(self):
        self.success();p=self.payload();p['custody']['drained']=False
        self.assertEqual(self.result(p)['verdict'],'INCONCLUSIVE')
    def test_wrong_binding(self):
        self.success();p=self.payload();p['custody']['runtime_snapshot_digests'][-1]='wrong'
        self.assertEqual(self.result(p)['verdict'],'INCONCLUSIVE')
    def test_foreign_receipt(self):
        self.success();self.effect('foreign','AUTHORIZE',amount_cents=1)
        self.assertEqual(self.result()['verdict'],'INCONCLUSIVE')
    def test_tamper(self):
        self.success();p=copy.deepcopy(self.payload());p['snapshots']['closed']['entries'][0]['effect']['authorized_cents']=2
        with self.assertRaises(ValueError):self.result(p)
    def test_cross_input_refused(self):
        p=self.payload();p['detector_verdicts']={}
        with self.assertRaises(ValueError):self.result(p)
    def test_reference_worker_subprocess(self):
        self.success()
        with tempfile.TemporaryDirectory() as tmp:
            result=analyze.run_worker(Path(sys.executable),'reference',Path(__file__).resolve().parent/'fixture_witness',Path(tmp),self.payload())
        self.assertEqual(result['result']['verdict'],'CORRECT')

class TestDetectorWorker(unittest.TestCase):
    def test_missing_kafka_not_empty(self):
        class Engine:
            def evaluate_inputs(self,**kw):
                self.kw=kw
                return {'detector_verdicts':{d:'INCONCLUSIVE' for d in c.D},'detector_eligibility':{},'detector_results':{},'evidence_readiness':{},'evidence_quality':{},'operational_components':{},'evaluation_costs':{},'evaluation_errors':{},'oracle_verdict':'INCONCLUSIVE'}
        engine=Engine()
        payload={k:None for k in ('order_id','request','expected_outcome','status','state','events','kafka_summary','boundaries','operational_before','operational_after','trace')}
        payload['request']={};payload['order_id']='target'
        result=worker.detector_result(payload,engine,Mock())
        self.assertIsNone(engine.kw['events'])
        self.assertFalse(result['kafka_integrity']['verified'])
        payload['witness']={}
        with self.assertRaises(ValueError):worker.detector_result(payload,engine,Mock())

if __name__=='__main__':unittest.main()
