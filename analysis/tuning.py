"""Apply independent rule grids to the same immutable point-in-time feature rows."""
from dataclasses import asdict
from itertools import product

from .daily import decision, Rule


def compare(pd, metrics, start, grid, labels=None):
    names=list(asdict(Rule()))
    if set(grid)-set(names):
        raise ValueError("Unknown grid parameter")
    params={k:grid.get(k,[v]) for k,v in asdict(Rule()).items()}
    if any(not isinstance(v,list) or not v for v in params.values()):
        raise ValueError("Every grid parameter must be a non-empty list")
    rows=[]
    valid=metrics[metrics.baseline_state=="ready"].sort_values(["target_date","topic_id"])
    for values in product(*params.values()):
        rule=Rule(**dict(zip(names,values)))
        passed=valid[(valid.breadth>=rule.min_breadth) & (valid.momentum>=rule.min_momentum)
                     & (valid.strong_ratio>=rule.min_strong)]
        last={}
        hits=set()
        for m in passed.itertuples():
            status,_=decision(m.target_date,m.momentum,last.get(m.topic_id),rule)
            if status=="emitted":
                last[m.topic_id]=(m.target_date,m.momentum)
                if m.target_date>=start:
                    hits.add((m.target_date,m.topic_id))
        rows.append(dict(**asdict(rule),passed=int((passed.target_date>=start).sum()),
                         alerts=len(hits),topics=len({t for _,t in hits})))
        if labels is not None:
            if hits-labels.keys():
                raise ValueError("Missing labels for emitted candidates. Cannot estimate precision.")
            tp=sum(labels[h] for h in hits)
            positives=sum(labels.values())
            rows[-1].update(tp=tp,fp=len(hits)-tp,fn=positives-tp,
                            precision=tp/len(hits) if hits else None,
                            recall=tp/positives if positives else None,
                            f1=2*tp/(positives+len(hits)) if positives+len(hits) else None)
    frame=pd.DataFrame(rows)
    return frame.sort_values(["f1","fp"],ascending=[False,True]) if labels is not None else frame

