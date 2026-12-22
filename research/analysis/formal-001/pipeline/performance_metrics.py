"""Primary and secondary metrics; undefined ratios are None."""
from collections import Counter
from reconcile_campaign import DETECTORS, SCENARIOS

def ratio(n,d):
    return n/d if d else None

def performance(rows):
    c=Counter((r["oracle"],r["verdict"]) for r in rows if r["ground_truth_eligible"])
    tp,fn,uc=(c["CORRUPTED",x] for x in ("ALERT","NO_ALERT","INCONCLUSIVE"))
    fp,tn,un=(c["CORRECT",x] for x in ("ALERT","NO_ALERT","INCONCLUSIVE"))
    n=tp+fn+uc+fp+tn+un
    return {"TP":tp,"FN":fn,"Uc":uc,"FP":fp,"TN":tn,"Un":un,
            "corrupted_denominator":tp+fn+uc,"correct_denominator":fp+tn+un,
            "eligible":n,"conclusive":tp+fn+fp+tn,
            "conservative_coverage":ratio(tp,tp+fn+uc),"conclusive_recall":ratio(tp,tp+fn),
            "conclusive_fpr":ratio(fp,fp+tn),"observed_false_alert":ratio(fp,fp+tn+un),
            "conservative_false_alert_upper":ratio(fp+un,fp+tn+un),
            "specificity":ratio(tn,fp+tn),"precision":ratio(tp,tp+fp),
            "accuracy":ratio(tp+tn,tp+fn+fp+tn),
            "inconclusive_rate":ratio(uc+un,n),
            "complete_evidence_count":sum(r["complete_evidence"] for r in rows if r["ground_truth_eligible"]),
            "complete_evidence_rate":ratio(sum(r["complete_evidence"] for r in rows if r["ground_truth_eligible"]),n),
            "all_attempts":len(rows),
            "invalid_execution":sum(not r["execution_valid"] for r in rows),
            "valid_oracle_unresolved":sum(r["execution_valid"] and r["oracle"] not in ("CORRECT","CORRUPTED") for r in rows)}

def tables(trials, detectors):
    overall=[{"detector":d,**performance([r for r in detectors if r["detector"]==d])} for d in DETECTORS]
    by_scenario=[{"scenario":s,"detector":d,**performance([r for r in detectors if r["detector"]==d and r["scenario"]==s])} for s in SCENARIOS for d in DETECTORS]
    flow=[{"scenario":s,"attempted":len(a),
           "invalid":sum(not r["execution_valid"] for r in a),
           "valid_unresolved_oracle":sum(r["execution_valid"] and not r["oracle_resolved"] for r in a),
           "valid_correct":sum(r["ground_truth_eligible"] and r["oracle"]=="CORRECT" for r in a),
           "valid_corrupted":sum(r["ground_truth_eligible"] and r["oracle"]=="CORRUPTED" for r in a)}
          for s in SCENARIOS for a in [[r for r in trials if r["scenario"]==s]]]
    d1={r["run_id"]:r for r in detectors if r["detector"]=="D1"}
    silent=[{"scenario":s,"corrupted":len(a),
             "silent":sum(d1[r["run_id"]]["verdict"]=="NO_ALERT" for r in a),
             "operational_alert":sum(d1[r["run_id"]]["verdict"]=="ALERT" for r in a),
             "operational_inconclusive":sum(d1[r["run_id"]]["verdict"]=="INCONCLUSIVE" for r in a)}
            for s in SCENARIOS for a in [[r for r in trials if r["scenario"]==s and r["ground_truth_eligible"] and r["oracle"]=="CORRUPTED"]]]
    activation=[{"scenario":s,"activation":a,"oracle":o,"execution_valid":v,"count":n}
                for (s,a,o,v),n in sorted(Counter((r["scenario"],str(r["activation"]),r["oracle"],r["execution_valid"]) for r in trials).items())]
    return overall,by_scenario,flow,silent,activation
