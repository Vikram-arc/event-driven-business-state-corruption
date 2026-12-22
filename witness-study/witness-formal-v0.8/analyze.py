#!/usr/bin/env python3
"""Read-only acquisition reconciliation and separated offline evaluation, after all 90."""
import argparse,collections,fcntl,json,shutil,subprocess,sys,tempfile
from pathlib import Path
import core as c

def load(out):
    p=out/'draft-protocol.json';f=out/'frozen-protocol.json';plan=c.read(p);m=c.read(f)
    c.need(c.sha(p)==(out/'draft-protocol.sha256').read_text().strip()==m['draft_protocol_sha256'] and c.sha(f)==(out/'frozen-protocol.sha256').read_text().strip(),'Plan/freeze digest differs')
    c.need(plan['campaign_id']==m['campaign_id']==c.CAMPAIGN and m['status']=='FROZEN' and plan['schedule']==c.schedule(),'Wrong frozen plan')
    c.need(c.sha(c.KIT/'SHA256SUMS')==plan['kit_sha256']==m['kit_sha256'] and c.sha(c.KIT/'PROTOCOL.md')==plan['methodology_sha256'],'Kit/protocol differs')
    c.verify_seal(c.KIT,plan['kit_sha256'])
    return plan

def qualified_proof(plan):
    # Cold check all pinned qualification seals and recovery/replay records without live Docker.
    paths=plan['paths'];q=plan['qualification']
    for name,digest in [('qualified_kit',c.QUAL_SEAL),('recovery_kit',c.RECOVERY_SEAL),('replay_kit',c.REPLAY_SEAL)]:c.verify_seal(Path(paths[name]),digest)
    r=Path(paths['recovered']);b=Path(paths['boundary']);p=Path(paths['replay'])
    c.need(c.sha(r/'readiness-plan.json')==q['readiness_plan_sha256'] and c.sha(r/'recovery-record.json')==q['recovery_record_sha256']==c.RECOVERY_RECORD and c.sha(r/'recovery-audit.json')==q['recovery_audit_sha256'],'Recovery provenance changed')
    c.need(c.sha(p/'replay-summary.json')==q['replay_summary_sha256'] and c.sha(b/'boundary-plan.json')==q['boundary_plan_sha256']==c.BOUNDARY_PLAN,'Qualification plan/replay changed')
    for name,digest in q['readiness_case_seals'].items():c.verify_seal(r/name,digest);c.need(c.sha(p/(name+'.json'))==q['replay_detail_sha256'][name],'Replay detail changed')
    total=0
    for i,(name,digest) in enumerate(c.BOUNDARY_SEALS.items(),1):
        total+=len(c.verify_seal(b/f'{i:02d}-{name}',digest))
    c.need(total==317,'Boundary file count differs')
    return True

def reconcile(out,plan):
    expected={c.case_name(row) for row in plan['schedule']}
    found={p.name for p in out.iterdir() if p.is_dir()}
    c.need(found==expected,f'Campaign not complete or unexpected directories; missing={sorted(expected-found)}, extra={sorted(found-expected)}')
    records=[];ids=set();attempts=set()
    for row in plan['schedule']:
        d=out/c.case_name(row);seal=c.verify_seal(d)
        invalid=c.invalid_disposition(out,row,d,seal)
        if invalid:
            for k in ('warmup/accepted.json','target/accepted.json'):
                if k in seal:
                    oid=c.get(d,seal,k)['order_id'];c.need(oid not in ids,'Duplicate order identity');ids.add(oid)
            records.append((row,d,seal,None,invalid));continue
        m=c.get(d,seal,'case-manifest.json');s=c.get(d,seal,'acquisition-summary.json')
        c.need(m['campaign_id']==c.CAMPAIGN and m['row']==row and m['frozen_protocol_sha256']==c.sha(out/'frozen-protocol.json') and s['trial_number']==row['trial_number'] and s['scenario']==row['scenario'],'Case binding differs')
        c.need(s['acquisition_completed'] is True and s['execution_valid'] is True and s['project_stopped'] is True and s['reference_label_assigned'] is False,'Technical interruption requires manual disposition before analysis')
        for oid in (s['order_id'],s['warmup_order_id']):
            c.need(oid not in ids,'Duplicate order identity');ids.add(oid)
        c.need(s['attempt_id'] not in attempts,'Duplicate attempt identity');attempts.add(s['attempt_id'])
        records.append((row,d,seal,m,s))
    return records

def build_reference(case,seal,m,s,t,w,plan):
    def get(name):return c.get(case,seal,name)
    ready=plan['qualified_deployment']
    # Recheck raw runtime proof; do not pass business state, activation, detector evidence or scenario.
    reports=[get(x) for x in ('preflight.json','environment-before-target.json','environment-after-target.json')]
    backend=Path(ready['integration'])/'backend/witness'
    wanted={n:c.sha(backend/n) for n in ('__init__.py','ledger.py','server.py','reference.py')}
    continuity=c.continuity(reports,ready['images'],ready['jars'])
    proofs=[x['witness_runtime_proof'] for x in reports]
    runtime_ok=continuity and all(x['normal_command_verified'] is True and x['mounted_source_sha256']==wanted and x['container_host_snapshot_matches'] is True for x in proofs)
    pending=get('outbox-pending.json');lag=get('consumer-lag-summary.json')
    drain=not any(pending.values()) and lag['all_groups_seen'] is True and lag['all_numeric_lags_zero'] is True
    paths={'initial':'initial-witness-snapshot.json','warm':'warmup/witness-snapshot.json','before':'witness-before.json',
           'deadline':'target/witness-at-deadline.json','settle':'target/witness-before-close.json','closed':'target/witness-closed.json'}
    snaps={k:get(v) for k,v in paths.items()}
    c.need(m['initial_snapshot_sha256']==seal[paths['initial']] and m['compose_sha256']==seal['compose.json'],'Manifest custody binding changed')
    # Expected request parameters and independent carrier policy must match frozen client schedule.
    row=m['row'];intent=t['intent']
    c.need(intent['quantity']==row['quantity'] and intent['unit_price_cents']==row['unit_price_cents'] and intent['product_id']=='P100' and intent['expected_carrier_outcome']==('FAILED' if row['carrier_policy']=='FAIL' else 'BOOKED'),'Submitted intent differs from plan')
    c.need(w['intent']['quantity']==1 and w['intent']['unit_price_cents']==1000 and w['intent']['product_id']=='P100' and w['intent']['expected_carrier_outcome']==intent['expected_carrier_outcome'],'Warmup differs from plan')
    # Whitelist needed independent-client data only; request/customer/schedule excluded.
    def tx(x):
        obs=x['observation']
        return {'intent':x['intent'],'oid':x['oid'],'attempt':x['attempt'],
                'observation':{'sample_started_seconds':obs['sample_started_seconds'],'order':{'status':obs['order']['status']}}}
    return {'target':tx(t),'warmup':tx(w),'snapshots':snaps,
            'custody':{'qualified_runtime':runtime_ok,'ledger_id':m['ledger_id'],'initial_stock':m['expected_stock'],'project_stopped':s['project_stopped'],'drained':drain,'runtime_snapshot_digests':[x['snapshot_sha256'] for x in proofs]}}

def build_detectors(case,seal,m,s,t):
    corr=c.get(case,seal,'target-correlation.json')
    c.need(corr['attempt_id']==t['attempt'] and corr['order_id']==t['oid'],'Collector correlation mismatch')
    import uuid
    runid=corr['collector_run_id'];c.need(str(uuid.UUID(runid))==runid,'Invalid collector ID')
    root=f'evidence/{runid}/';k=f'evidence/{runid}-kafka/';oid=t['oid']
    status=c.get(case,seal,'collector-status.json')
    def optional(label,path,lines=False):
        if status.get(label) is not True or path not in seal:return None
        file=c.safe(case,path);c.need(c.sha(file)==seal[path],'Input changed '+path)
        try:return [json.loads(line) for line in file.read_text().splitlines() if line.strip()] if lines else c.read(file)
        except (ValueError,UnicodeError):return None
    return {'order_id':oid,'request':t['request'],'expected_outcome':'SHIPMENT_FAILED' if t['intent']['expected_carrier_outcome']=='FAILED' else 'SUCCESS',
            'status':t['observation']['order']['status'],'state':optional('state',root+f'state-{oid}.json'),
            'events':optional('kafka',k+'events.jsonl',True),'kafka_summary':optional('kafka',k+'summary.json'),'boundaries':optional('kafka',k+'offset-boundaries.json'),
            'operational_before':optional('operational_before',root+'operational-before.json'),'operational_after':optional('operational_after',root+'operational-after.json'),
            'trace':optional('trace',root+f'trace-{oid}.json')}

def run_worker(python,role,source,temp,input_data):
    temp=temp/role;temp.mkdir()
    inp=temp/'input.json';dest=temp/'output.json';c.write(inp,input_data)
    subprocess.run([str(python),'-B','-I',str(c.KIT/'worker.py'),'--role',role,'--source',str(source),'--input',str(inp),'--output',str(dest)],check=True,cwd=temp,timeout=180)
    return c.read(dest)

def main(args):
    out=args.campaign.resolve();dest=args.output.resolve()
    c.need(not dest.exists() and not dest.is_relative_to(out) and not out.is_relative_to(dest),'Use new separate analysis directory')
    plan=load(out);qualified_proof(plan);items=reconcile(out,plan)
    ready=plan['qualified_deployment'];root=Path(ready['research_root']);backend=Path(ready['integration']);python=root/'.venv/bin/python'
    forbidden=[root,backend,Path(ready['app']),c.KIT,*map(Path,plan['paths'].values())]
    c.need(not any(dest.is_relative_to(p.resolve()) for p in forbidden),'Do not write to original/qualification source')
    replaykit=Path(plan['paths']['replay_kit']);sys.path.insert(0,str(replaykit));import replay
    c.need(Path(replay.__file__).resolve().parent==replaykit.resolve(),'Wrong replay utility source')
    backend_seal=c.verify_seal(backend,ready['source']['integration_manifest_sha256'])
    dest.mkdir(parents=True,mode=0o700);rows=[]
    with tempfile.TemporaryDirectory(prefix='witness-formal-analysis-') as tmp:
        scratch=Path(tmp).resolve();det_source=scratch/'detector-source';ref_source=scratch/'reference-source';det_source.mkdir();ref_source.mkdir()
        c.need(replay.verify_frozen(root,det_source)==plan['qualification']['frozen_original_files'],'Frozen detector sources changed')
        # Separate source trees, separate interpreter processes and input payloads.
        for name in ('__init__.py','ledger.py','reference.py'):
            rel='backend/witness/'+name;src=c.safe(backend,rel);c.need(c.sha(src)==backend_seal[rel],'Reference source changed')
            target=ref_source/'witness'/name;target.parent.mkdir(exist_ok=True);shutil.copyfile(src,target)
            c.need(c.sha(target)==backend_seal[rel],'Reference copy differs')
        for row,case,seal,m,s in items:
            if m is None:
                result={'trial_number':row['trial_number'],'block':row['block'],'scenario':row['scenario'],
                    'order_id':c.get(case,seal,'target/accepted.json')['order_id'] if 'target/accepted.json' in seal else None,
                    'execution_valid':False,'activation_matches_assignment':None,'client_final_status':None,
                    'reference':'INCONCLUSIVE','detectors':{d:'INCONCLUSIVE' for d in c.D},
                    'reference_result':{'result':{'checks':[]}},'detector_result':{'detector_eligibility':{}},
                    'technical_disposition':s,'case_seal_sha256':c.sha(case/'SHA256SUMS')}
                c.write(dest/(c.case_name(row)+'.json'),result);rows.append(result);continue
            verified=replay.Sealed(case);c.need(verified.seal==seal,'Case evidence changed')
            t=replay.intent_and_observation(verified,'target',m['target_customer']);w=replay.intent_and_observation(verified,'warmup')
            c.need(t['oid']==s['order_id'] and t['attempt']==s['attempt_id'] and w['oid']==s['warmup_order_id'],'Trial correlation mismatch')
            # Reference evaluated first, in separate process and without detector data.
            run_dir=scratch/c.case_name(row);run_dir.mkdir()
            ref=run_worker(python,'reference',ref_source,run_dir,build_reference(case,seal,m,s,t,w,plan))
            det=run_worker(python,'detectors',det_source,run_dir,build_detectors(case,seal,m,s,t))
            c.need(c.verify_seal(case)==seal,'Evidence changed during evaluation')
            c.need(ref['result']['verdict'] in {'CORRECT','CORRUPTED','INCONCLUSIVE'} and set(det['detector_verdicts'])==set(c.D) and all(v in {'ALERT','NO_ALERT','INCONCLUSIVE'} for v in det['detector_verdicts'].values()),'Invalid evaluator verdict schema')
            result={'trial_number':row['trial_number'],'block':row['block'],'scenario':row['scenario'],'order_id':t['oid'],
                'execution_valid':s['execution_valid'],'activation_matches_assignment':s['activation_matches_assignment'],
                'client_final_status':s['observed_status'],'reference':ref['result']['verdict'],'detectors':det['detector_verdicts'],
                'reference_result':ref,'detector_result':det,'case_seal_sha256':c.sha(case/'SHA256SUMS')}
            c.write(dest/(c.case_name(row)+'.json'),result);rows.append(result)
            print(f"Reconciled and evaluated {len(rows)}/90",flush=True)
    c.need(len(rows)==90,'Incomplete reconciliation')
    primary=c.outcome_metrics(rows)
    by_scenario={name:{'trials':sum(x['scenario']==name for x in rows),**c.outcome_metrics([x for x in rows if x['scenario']==name])} for name in c.SCENARIOS}
    by_block={str(i):c.outcome_metrics([x for x in rows if x['block']==i]) for i in range(1,11)}
    obligations={}
    for x in rows:
        for check in x['reference_result']['result'].get('checks',[]):
            t=obligations.setdefault(check['id'],{'passed':0,'failed':0,'failed_detector_verdicts':{d:collections.Counter() for d in c.D}})
            t['passed' if check['pass'] else 'failed']+=1
            if not check['pass']:
                for d in c.D:t['failed_detector_verdicts'][d][x['detectors'][d]]+=1
    summary={'campaign':c.CAMPAIGN,'scheduled':90,'reconciled':90,'execution_valid':sum(x['execution_valid'] is True for x in rows),'formal_analysis_eligible':True,
             'frozen_protocol_sha256':c.sha(out/'frozen-protocol.json'),'reference_counts':dict(collections.Counter(x['reference'] for x in rows)),
             'detector_metrics':primary,'by_scenario':by_scenario,'by_block':by_block,'reference_obligations':obligations,
             'excluded_invalid':sum(x['execution_valid'] is False for x in rows),
             'target_submissions_started':sum(x['execution_valid'] is True or x.get('technical_disposition',{}).get('target_submission_started') is True for x in rows),
             'target_submissions_accepted':sum(x['execution_valid'] is True or x.get('technical_disposition',{}).get('target_accepted') is True for x in rows),
             'valid_reference_unresolved':sum(x['execution_valid'] is True and x['reference']=='INCONCLUSIVE' for x in rows),
             'complete_detector_eligibility_counts':{d:sum(x['detector_result']['detector_eligibility'].get(d,{}).get('complete_evidence_eligible') is True for x in rows) for d in c.D},
             'activation_mismatch_count':sum(x['activation_matches_assignment'] is False for x in rows),
             'client_status_counts':dict(collections.Counter(x['client_final_status'] for x in rows)),
             'D5_reference_disagreements':[{'trial':x['trial_number'],'scenario':x['scenario'],'reference':x['reference'],'D5':x['detectors']['D5']} for x in rows if (x['reference'],x['detectors']['D5']) not in {('CORRECT','NO_ALERT'),('CORRUPTED','ALERT')}],
             'original_formal_results_changed':False,'scope':'simulated external-effect reference only; no pooled performance or significance claim'}
    c.write(dest/'campaign-summary.json',summary)
    with (dest/'SHA256SUMS').open('x') as f:
        for file in sorted(dest.glob('*.json')):f.write(c.sha(file)+'  '+file.name+'\n')
    c.verify_seal(dest)
    print(json.dumps(summary,indent=2));print('SUPPLEMENTAL RECONCILIATION AND ANALYSIS: PASS')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaign',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    with (a.campaign.resolve()/'.campaign.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main(a)
