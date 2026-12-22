"""Offline dashboard and reproducible, disjoint V4 / V4-next comparison."""
import argparse
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from datetime import date
import csv
import json
from statistics import mean
import sqlite3

from analysis.daily import Rule, advance, configure, import_v4, put, readonly, verified
from analysis.watch import Watch, evaluate
from collection.timeline import atomic, write_json
from storage.db import ROOT, read_json

WINDOW='2026-09-22_2026-12-21'
BEGIN,END='2026-09-22','2026-12-20'


def payload(db, start, end, name, n, gate):
    def rows(sql):
        return [dict(r) for r in db.execute(sql,(start,end))]
    days=rows('SELECT * FROM daily_runs WHERE target_date BETWEEN ? AND ? ORDER BY target_date')
    if not days:raise ValueError('No computed days')
    points=rows("""SELECT target_date,topic_id,topic,mean_share,baseline_share,breadth,baseline_state,
                   strong_ratio,momentum,new_authors,upgraded_authors,active_authors,baseline_authors
                   FROM attention_metrics_daily WHERE target_date BETWEEN ? AND ? ORDER BY target_date,topic_id""")
    evidence=rows("""SELECT DISTINCT a.event_id,a.handle,a.action,a.term,a.evidence_quote,a.post_date,a.url
                     FROM attributions a JOIN attention_votes_daily v USING(event_id)
                     WHERE v.target_date BETWEEN ? AND ? AND period='current'""")
    votes=rows("""SELECT v.target_date,a.topic_id,a.event_id,e.change FROM attention_votes_daily v
                  JOIN attributions a USING(event_id) JOIN attention_edges_daily e
                  ON e.target_date=v.target_date AND e.researcher_id=a.researcher_id AND e.topic_id=a.topic_id
                  AND e.period=v.period WHERE v.target_date BETWEEN ? AND ? AND v.period='current'
                  ORDER BY a.action_score DESC,a.posted_at,a.event_id""")
    bykey={(p['target_date'],p['topic_id']):p for p in points}
    for v in votes:
        bykey[v['target_date'],v['topic_id']].setdefault('refs',[]).append([v['event_id'],v['change']])
    authors=Counter(r['handle'] for r in evidence)
    count=db.execute("SELECT count(*) FROM attributions WHERE post_date BETWEEN ? AND ?",(start,end)).fetchone()[0]
    alerts=rows("SELECT target_date,topic_id,topic,momentum FROM alerts WHERE target_date BETWEEN ? AND ? ORDER BY target_date")
    return dict(name=name,roster=n,days=days,points=points,alerts=alerts,authors=authors,
                evidence={r['event_id']:r for r in evidence},raw=count,watch=evaluate(db,gate,start,end))


def comparison(a,b,*,current_days=3):
    dates=[d['target_date'] for d in a['days']]
    if dates!=[d['target_date'] for d in b['days']]:raise ValueError('Unaligned calendar')
    # No double-zero rewards. Skip thin windows even if the two curves look similar.
    def vectors(group):
        return {d['target_date']:{p['topic_id']:p for p in group['points'] if p['target_date']==d['target_date']}
                for d in group['days'][current_days+13:] if d['current_authors']>=2 and d['baseline_authors']>=2}
    x,y=vectors(a),vectors(b)
    common=sorted(x.keys() & y.keys())
    def overlap(i,j):
        return sum(min(x[i][k]['mean_share'],y[j][k]['mean_share']) for k in sorted(x[i].keys() & y[j].keys()))
    by_day={d:overlap(d,d) for d in common}
    shifts=[]
    for lag in (-21,-14,-7,7,14,21):
        values=[overlap(i,dates[k+lag]) for k,i in enumerate(dates)
                if 0<=k+lag<len(dates) and i in x and dates[k+lag] in y]
        if values:shifts.append(dict(lag=lag,days=len(values),score=mean(values)))
    changes=[]
    for d in common:
        for key in sorted(x[d].keys() & y[d].keys()):
            p,q=x[d][key],y[d][key]
            da=p['mean_share']-p['baseline_share']
            db=q['mean_share']-q['baseline_share']
            if min(abs(da),abs(db))>=0.05:
                changes.append(dict(day=d,topic=p['topic'],a=da,b=db,agree=da*db>0))
    issues=[r for r in a['watch'] if r['status']=='emitted']
    matches=[]
    for r in issues:
        delta=lambda s:abs((date.fromisoformat(s['target_date'])-date.fromisoformat(r['target_date'])).days)
        hits=[s['target_date'] for s in b['watch'] if s['status']=='emitted' and s['topic_id']==r['topic_id'] and delta(s)<=2]
        matches.append(dict(day=r['target_date'],topic=r['topic'],hits=hits))
    return dict(n=len(common),overlap=mean(by_day.values()) if common else None,by_day=by_day,
                offset=mean(s['score'] for s in shifts) if shifts else None,shifts=shifts,
                changes=changes,matches=matches,agree=sum(c['agree'] for c in changes))


def dashboard(folder,groups,gate,tag,stats=None):
    template=(ROOT/'analysis/attention.html').read_text()
    raw=json.dumps(dict(groups=groups,gate=asdict(gate),tag=tag,stats=stats),
                   ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    atomic(folder/'index.html',template.replace('DATA_HERE',raw).encode())


def study(compare=False):
    source=ROOT/'data/attribution'/WINDOW/'v4'
    raw=ROOT/'data/attention.sqlite'
    other=ROOT/'outputs/attribution'/WINDOW/'v4_next20'
    folder=ROOT/'outputs/attention'/WINDOW/('comparison' if compare else 'v4')
    folder.mkdir(parents=True,exist_ok=True)
    rule=Rule(**read_json(ROOT/'config/attention_rule.json'))
    gate=Watch.load()
    groups=[]
    stats=None
    first={p['user_id'] for p in read_json(source/'base/sample.json')}
    for i in range(2 if compare else 1):
        name='V4-next' if i else 'V4'
        with closing(sqlite3.connect(':memory:')) as db:
            configure(db,'published',BEGIN,rule)
            if not i:
                ids=first
                import_v4(db,source,raw,END)
            else:
                ids={p['user_id'] for p in read_json(other/'sample.json')}
                if ids & first:raise ValueError('Overlapping authors')
                with closing(readonly(other/'new20.sqlite')) as incoming,closing(readonly(raw)) as tweets,db:
                    incoming.row_factory=tweets.row_factory=sqlite3.Row
                    for r in incoming.execute("""SELECT l.*,c.extracted_at,c.linked_at FROM lineage l
                            JOIN crosswalk c USING(concept_id) WHERE substr(l.created_at,1,10)<=? ORDER BY l.created_at,l.event_id""",(END,)):
                        src=tweets.execute('SELECT * FROM tweets WHERE id=?',(r['tweet_id'],)).fetchone()
                        if src is None:raise ValueError('Missing source '+r['tweet_id'])
                        put(db,verified(r,dict(src),r['linked_at']))
            authors={r[0] for r in db.execute('SELECT DISTINCT researcher_id FROM attributions')}
            if len(ids)!=20 or not authors.issubset({'xid_'+i for i in ids}):
                raise ValueError('Unexpected sample membership')
            advance(db,END)
            group=payload(db,BEGIN,END,name,len(ids),gate)
            groups.append(group)
            with (folder/(name+'_metrics.csv')).open('w',encoding='utf-8-sig',newline='') as f:
                cursor=db.execute("SELECT * FROM attention_metrics_daily ORDER BY target_date,topic_id")
                writer=csv.writer(f)
                writer.writerow([col[0] for col in cursor.description])
                writer.writerows(cursor)
            write_json(folder/(name+'_watch.json'),group['watch'])
            print(name,group['raw'],len(group['authors']),Counter(r['status'] for r in group['watch']))
    if compare:
        stats=comparison(*groups)
        write_json(folder/'comparison.json',stats)
        print({k:stats[k] for k in ('n','overlap','offset','agree','matches')},len(stats['changes']))
    write_json(folder/'method.json',dict(start=BEGIN,end=END,mode='published',gate=asdict(gate),rule=asdict(rule)))
    dashboard(folder,groups,gate,'按发帖日回看',stats)
    print(folder/'index.html')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compare-next',action='store_true')
    study(parser.parse_args().compare_next)

