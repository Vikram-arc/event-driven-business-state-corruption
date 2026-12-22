#!/usr/bin/env python3
"""Offline worker; receives only its role's explicitly constructed input."""
import argparse,json,sys
from pathlib import Path

def require(ok,msg):
    if not ok:raise ValueError(msg)
def reference_result(p,ledger,reference):
    # No assigned scenario, detector result, application state or original oracle.
    require(set(p)=={'target','warmup','snapshots','custody'},'Unexpected reference input field')
    t=p['target'];w=p['warmup'];s=p['snapshots'];g=p['custody']
    require(set(s)=={'initial','warm','before','deadline','settle','closed'},'Unexpected snapshot set')
    require(set(g)=={'qualified_runtime','ledger_id','initial_stock','project_stopped','drained','runtime_snapshot_digests'},'Unexpected custody input field')
    for snapshot in s.values():ledger.verify_snapshot(snapshot)
    cfg=s['initial']['configuration'];closed=s['closed'];before=s['before']
    cfg_ok=all(x['configuration']==cfg for x in s.values()) and cfg['ledger_id']==g['ledger_id'] and cfg['initial_stock']==g['initial_stock'] and not s['initial']['entries']
    prefix_ok=s['warm']==before and closed['entries'][:len(before['entries'])]==before['entries']
    foreign_ok=t['oid']!=w['oid'] and all(x['command']['order_id']==w['oid'] for x in before['entries']) and all(x['command']['order_id']==t['oid'] for x in closed['entries'][len(before['entries']):])
    stable=s['deadline']==s['settle']==closed
    digest_ok=g['runtime_snapshot_digests']==[s['initial']['snapshot_sha256'],before['snapshot_sha256'],closed['snapshot_sha256']]
    def observation(tx,snap,coverage,window):
        return {'attempt_id':tx['attempt'],'order_id':tx['oid'],'intent_sha256':ledger.digest(tx['intent']),
                'snapshot_sha256':snap['snapshot_sha256'],'submission_accepted':True,'correlation_verified':True,
                'deadline_reached':tx['observation']['sample_started_seconds']>=60,
                'boundary_coverage_verified':coverage,'witness_window_closed':window,
                'terminal_status':tx['observation']['order']['status']}
    # No target effect count or expected mutation is used in gates.
    warm_ref=reference.evaluate(w['intent'],before,observation(w,before,True,True))
    coverage=g['qualified_runtime'] is True and cfg_ok and prefix_ok and foreign_ok and digest_ok and warm_ref['verdict']=='CORRECT'
    window=stable and g['project_stopped'] is True and g['drained'] is True
    receipt=observation(t,closed,coverage,window)
    result=reference.evaluate(t['intent'],closed,receipt)
    return {'result':result,'observation_receipt':receipt,'custody_checks':{'configuration_verified':cfg_ok,'prefix_verified':prefix_ok,
        'no_foreign_receipts':foreign_ok,'deadline_stable':stable,'runtime_snapshot_binding':digest_ok,
        'warmup_verified':warm_ref['verdict']=='CORRECT','qualified_runtime':g['qualified_runtime'],'project_stopped':g['project_stopped'],'drained':g['drained']}}

def detector_result(p,evaluation,kafka):
    require(set(p)=={'order_id','request','expected_outcome','status','state','events','kafka_summary','boundaries','operational_before','operational_after','trace'},'Unexpected detector input field')
    errors={}
    integrity={'verified':False,'reasons':['Kafka evidence not available']}
    try:
        if isinstance(p['events'],list) and isinstance(p['kafka_summary'],dict) and isinstance(p['boundaries'],list):
            integrity=kafka.evaluate(p['events'],p['kafka_summary'],p['boundaries'])
    except Exception as e:errors['kafka_integrity']=str(e)
    # Kafka boundaries are normally a list, but allow verified original schema dict
    # if the frozen integrity evaluator accepts it.
    if isinstance(p['events'],list) and isinstance(p['kafka_summary'],dict) and isinstance(p['boundaries'],dict):
        try:integrity=kafka.evaluate(p['events'],p['kafka_summary'],p['boundaries'])
        except Exception as e:errors['kafka_integrity']=str(e)
    trace=p['trace'] if isinstance(p['trace'],dict) and p['trace'].get('order_id')==p['order_id'] else None
    out=evaluation.evaluate_inputs(order_id=p['order_id'],intent={'request':p['request']},intent_verified=True,
        expected_outcome=p['expected_outcome'],state=p['state'],events=p['events'] if integrity['verified'] else None,
        kafka_summary=p['kafka_summary'],operational_before=p['operational_before'],operational_after=p['operational_after'],
        trace=trace,observation={'final_evaluation_due':True,'final_observation':{'status':p['status'],'evidence_available':True}},
        stock_before=None,stock_after=None,stock_isolated=False)
    return {'order_id':p['order_id'],'detector_verdicts':out['detector_verdicts'],'detector_eligibility':out['detector_eligibility'],
        'detector_results':out['detector_results'],'evidence_readiness':out['evidence_readiness'],'evidence_quality':out['evidence_quality'],
        'operational_components':out['operational_components'],'evaluation_costs':out['evaluation_costs'],
        'evaluation_errors':out['evaluation_errors'],'collector_integrity_errors':errors,'kafka_integrity':integrity,
        'original_oracle_diagnostic':{'verdict':out['oracle_verdict'],'not_reference_truth':True,'stock_isolated':False}}

def main():
    p=argparse.ArgumentParser();p.add_argument('--role',choices=['detectors','reference'],required=True);p.add_argument('--source',required=True,type=Path);p.add_argument('--input',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();root=a.source.resolve();sys.path.insert(0,str(root));data=json.loads(a.input.read_text())
    if a.role=='reference':
        from witness import ledger,reference
        for mod in (ledger,reference):require(Path(mod.__file__).resolve().is_relative_to(root),'Wrong reference module origin')
        result=reference_result(data,ledger,reference)
    else:
        from experiments import evaluation_v3,kafka_integrity
        for mod in (evaluation_v3,kafka_integrity):require(Path(mod.__file__).resolve().is_relative_to(root),'Wrong detector module origin')
        result=detector_result(data,evaluation_v3,kafka_integrity)
    with a.output.open('x') as f:json.dump(result,f,indent=2,allow_nan=False,default=str);f.write('\n')
if __name__=='__main__':main()
