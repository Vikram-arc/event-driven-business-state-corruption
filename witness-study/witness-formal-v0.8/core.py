"""Prospective schedule, immutable evidence and technical gate utilities."""
import hashlib, json, os, random, re, sys, uuid
from pathlib import Path

KIT=Path(__file__).resolve().parent
CAMPAIGN='witness-001'
SEED=20261221
SCENARIOS=('PAY-00','PAY-01','PAY-02','PAY-03','INV-01','INV-02','CMP-01','CTRL-01','CTRL-02')
D=('D1','D2','D3','D4','D5')
CANCEL={'CMP-01','CTRL-01'}
INITIAL={'P100':100,'P200':5}
QUAL_SEAL='76c1493c8b75214d53399062496ada0fdd5828e678a3337faac1135bf9f822e3'
RECOVERY_SEAL='c02d77765813f5dcfaa91aceacc23cd9fce657e0179e8ed85554fad5b8c7cba1'
REPLAY_SEAL='aafa548db0e8706830bd5402c87df2a10eb951c332f5430b2f6995f8a23ab88e'
BOUNDARY_PLAN='e22b0df465638902accbdd13466f4812f05c9b7dfe1f081fdac10037c0222766'
RECOVERY_RECORD='0bdf5def51e6e55aa9f09f4f5da9b48e4d6f91c14b50897f23c3008a94fc14bd'
BOUNDARY_SEALS=dict(zip(('AUTHORIZE-PRE','RESERVE-PRE','SHIP-PRE','REFUND-PRE','RELEASE-PRE','AUTHORIZE-POST'),(
 '8b3887e0125140675f7c1da213ee959327f49a58bae134a611e3021960bb2250',
 'ae6744e09d77e4ed030947429b0e821005ab3ffe94052dd86e9995dd2d9173d8',
 '4426b7a6300e7b8c820e49584d63231025f5b5e34a1f9648fa9b8cdf47009977',
 '01ec8c2363487bec33f2b8898121b39ec83ea1291d96a6617e7ced488142d9f8',
 '3ab34a6fc0c9ab50f501ebfbedba3120f6b14a8e2c9ed74a8174d48adabe5afb',
 '42091d4ede5f7a097186a5fbd09ad618567f964c782c1ef5b7eb2b97b8dd65c3')))

def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_text())
def write(p,x):
    with Path(p).open('x',encoding='utf-8') as f:
        json.dump(x,f,indent=2,sort_keys=True,allow_nan=False,default=str);f.write('\n');f.flush();os.fsync(f.fileno())
def write_hash(p, digest):
    with Path(p).open('x') as f:f.write(digest+'\n');f.flush();os.fsync(f.fileno())
def safe(root,rel):
    root=Path(root).resolve();rel=Path(rel)
    need(not rel.is_absolute() and '..' not in rel.parts and bool(rel.parts),'Unsafe path')
    for j in range(1,len(rel.parts)+1):need(not (root/Path(*rel.parts[:j])).is_symlink(),'Symlink forbidden')
    p=root/rel;need(p.is_file() and p.resolve().is_relative_to(root),'Missing/unsafe file '+str(rel));return p

def verify_seal(root,expected=None):
    p=safe(root,'SHA256SUMS');need(expected is None or sha(p)==expected,'Unexpected seal '+str(root))
    records={}
    for line in p.read_text().splitlines():
        h,rel=line.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h) and rel not in records,'Invalid seal record')
        need(sha(safe(root,rel))==h,'Checksum mismatch '+str(root)+'/'+rel);records[rel]=h
    need(bool(records),'Empty seal');return records

def get(root,seal,rel):
    need(rel in seal,'Unsealed input '+rel);p=safe(root,rel);need(sha(p)==seal[rel],'Input changed '+rel);return read(p)

def schedule():
    rng=random.Random(SEED)
    # balanced frequencies, not an exhaustive factorial; deterministic seed freezes ordering
    quantities=[2,3,4,5]*2+[2,3];money=[100,500,1000,2500]*2+[100,500];deltas=[1,2]*5
    for values in (quantities,money,deltas):rng.shuffle(values)
    prices=rng.sample(range(1000,20001),10);rows=[]
    for i in range(10):
        order=list(SCENARIOS);rng.shuffle(order)
        for j,s in enumerate(order,1):
            n=len(rows)+1
            rows.append({'trial_number':n,'block':i+1,'position':j,'scenario':s,
                         'quantity':quantities[i],'unit_price_cents':prices[i],
                         'monetary_delta_cents':money[i],'quantity_delta':deltas[i],
                         'carrier_policy':'FAIL' if s in CANCEL else 'SUCCEED',
                         'project':f'order-saga-witness-dlt-f{n:03d}'})
    return rows

def case_name(row):return f"{row['trial_number']:03d}-{row['scenario']}"
def money(cents):return f'{cents//100}.{cents%100:02d}'

def settings(cfg,row,customer,services):
    s=row['scenario'];delta=money(row['monetary_delta_cents']);qd=row['quantity_delta']
    for svc in services:
        env=cfg['services'][svc]['environment'];j=json.loads(env['SPRING_APPLICATION_JSON']);r=j['research']
        if svc=='order-service' and s in {'PAY-01','PAY-02','INV-02'}:
            r['fault']={'enabled':True,'customer-id':customer,'scenario':s,'total-delta':delta,'unit-price-delta':delta,'quantity-delta':qd}
        if svc=='payment-service' and s=='PAY-03':r['payment-fault']={'enabled':True,'customer-id':customer,'scenario':s,'amount-delta':delta}
        if svc=='inventory-service' and s in {'INV-01','CMP-01'}:r['inventory-fault']={'enabled':True,'target-quantity':row['quantity'],'scenario':s,'quantity-delta':qd}
        if svc=='shipping-service' and s=='CTRL-02':r['shipping-delay-ms']=25000
        env['SPRING_APPLICATION_JSON']=json.dumps(j,separators=(',',':'))
    return cfg

def continuity(reports,images,jars):
    expected=set(images)
    if not reports or any(set(rep.get('containers',{}))!=expected or rep.get('witness_config_verified') is not True for rep in reports):return False
    first=reports[0]['containers']
    for rep in reports:
        for svc,rec in rep['containers'].items():
            if rec.get('image_id')!=images[svc]['image_id'] or rec.get('restart_count')!=0 or not rec.get('container_id') or rec['container_id']!=first[svc]['container_id']:return False
            if svc in jars and rec.get('jar_sha256')!=jars[svc]['sha256']:return False
    return True

def outcome_metrics(rows):
    # Only resolved independent effect labels from valid executions; do not infer from assignments.
    good=[x for x in rows if x['execution_valid'] is True and x['reference'] in {'CORRECT','CORRUPTED'}]
    def ratio(n,d):return n/d if d else None
    def measure(d):
        def count(ref,v):return sum(x['reference']==ref and x['detectors'].get(d,'INCONCLUSIVE')==v for x in good)
        tp,fn,uc=[count('CORRUPTED',v) for v in ('ALERT','NO_ALERT','INCONCLUSIVE')]
        fp,tn,un=[count('CORRECT',v) for v in ('ALERT','NO_ALERT','INCONCLUSIVE')]
        return {'TP':tp,'FN':fn,'unresolved_corrupted':uc,'FP':fp,'TN':tn,'unresolved_correct':un,
                'conservative_coverage':ratio(tp,tp+fn+uc),'observed_false_alert_fraction':ratio(fp,fp+tn+un),
                'resolved_decision_FPR':ratio(fp,fp+tn)}
    result={d:measure(d) for d in D}
    a=result['D5']['conservative_coverage'];b=result['D4']['conservative_coverage']
    return {'valid_reference_resolved':len(good),'metrics':result,'D5_minus_D4_coverage_pp':100*(a-b) if a is not None and b is not None else None}

def invalid_disposition(out,row,case,seal):
    """A manual technical disposition is bound to an incomplete, sealed attempt only."""
    p=Path(out)/f"disposition-{row['trial_number']:03d}.json"
    if not p.exists():return None
    need(sha(p)==p.with_suffix('.sha256').read_text().strip(),'Disposition checksum changed')
    d=read(p)
    need(d['row']==row and d['case_seal_sha256']==sha(case/'SHA256SUMS') and
         d['frozen_protocol_sha256']==sha(Path(out)/'frozen-protocol.json') and
         d['disposition']=='INVALID_TECHNICAL' and d['project_stopped'] is True and
         d['manual_review'] is True and d['replacement_authorized'] is False and
         isinstance(d['reason'],str) and bool(d['reason'].strip()),'Bad technical disposition')
    need('case-error.json' in seal and 'acquisition-summary.json' not in seal,'Cannot exclude completed acquisition')
    err=get(case,seal,'case-error.json')
    need(err['automatic_retry'] is False and d['error_sha256']==seal['case-error.json'] and d['target_submission_started']==('target/submission-started.json' in seal) and d['target_accepted']==('target/accepted.json' in seal),'Technical error binding differs')
    return d
