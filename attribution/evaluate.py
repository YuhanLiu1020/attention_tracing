"""Selected development cases, never an independent accuracy estimate."""
import csv,collections
from . import build
from .prepare import HERE,OUT,load

def evaluate(events,units):
    byid={p['tweet_id']:p for u in units for p in u['author']}
    with (HERE/'dev_labels.tsv').open() as f:
        labels=list(csv.DictReader(f,delimiter='\t'))
    if len({(r['tweet_id'],r['name']) for r in labels})!=len(labels):raise ValueError('duplicate check')
    counts={}
    for version,rows in [('v1',load(OUT/'all_decisions.json')),('v2',events)]:
        stats=collections.Counter()
        for item in labels:
            item['url']=byid[item['tweet_id']]['url']
            actions=sorted(set(r['action'] for r in rows if r['tweet_id']==item['tweet_id'] and r['verdict']=='eligible'
                and r['kind']==item['kind'] and build.norm(item['name'])==build.norm(r['canonical'])))
            item[version]=','.join(actions) or '-'
            yes=item['action']!='-'
            stats[('tp' if yes else 'fp') if actions else ('fn' if yes else 'tn')]+=1
            stats['exact']+=item[version]==item['action']
            stats['total']+=1
        counts[version]={k:stats[k] for k in ('tp','fp','tn','fn','exact','total')}
    return counts,labels
