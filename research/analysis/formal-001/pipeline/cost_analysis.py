from statistics import median
from statistical_tests import quantile
from reconcile_campaign import DETECTORS

def describe(values):
    x=[v for v in values if isinstance(v,(int,float)) and not isinstance(v,bool) and v>=0]
    q1,q3=quantile(x,.25),quantile(x,.75)
    return {"n":len(x),"missing":len(values)-len(x),"median":median(x) if x else None,
            "q1":q1,"q3":q3,"IQR":q3-q1 if x else None,"p95":quantile(x,.95)}

def cost_tables(trials,detectors,costs):
    # Costs describe valid executions regardless of ground-truth resolution, never just correct detections.
    t=[r for r in trials if r["execution_valid"]]
    d=[r for r in detectors if r["execution_valid"]]
    c=[r for r in costs if r["execution_valid"]]
    ids={r["run_id"] for r in t}
    expected=len(ids)
    rows=[]
    for name in ("D1_COUNTERS","D1_COMBINATION","D2","D3","D4","D5","ORACLE"):
        records=[r for r in c if r["measurement"]==name]
        for field in ("wall_time_ns","cpu_time_ns"):
            vals=[r[field]/1e6 if r[field] is not None else None for r in records]+[None]*(expected-len(records))
            rows.append({"measurement":name,"metric":field.replace("_ns","_ms"),"scope":"; ".join(sorted({str(r["scope"]) for r in records})),**describe(vals)})
    # Do not fabricate an end-to-end D1 latency by adding only selected phases.
    size=[]
    for name in DETECTORS:
        records=[r for r in d if r["detector"]==name]
        for label, subset in (("all available",[r["serialized_evidence_bytes"] for r in records]),
                              ("complete size measurement",[r["serialized_evidence_bytes"] if r["size_complete"] else None for r in records])):
            size.append({"measurement":name,"metric":"serialized_bytes","population":label,**describe(subset)})
    for field in ("full_kafka_bytes","target_event_serialized_bytes","target_event_count"):
        size.append({"measurement":"Kafka","metric":field,"population":"valid executions",**describe([r[field] for r in t])})
    return rows,size
