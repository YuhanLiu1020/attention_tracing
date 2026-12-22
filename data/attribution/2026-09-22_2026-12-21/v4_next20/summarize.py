from trial import *
import html,sqlite3
from collections import defaultdict
from attribution.tree.naming import canonical_key as key
from attribution.tree.publish import rollup
from attribution.tree.registry import read_active

people=load(report/'sample.json')
posts={p['tweet_id']:p for p in load(CACHE/'trial_posts.json')}
initial=load(report/'initial_registry.json')
allrows=load(report/'proposals.json')
parents=defaultdict(set)
for r in load(BASE/'crosswalk.json')+allrows:parents[key(r['standard'])].add(r['parent'])
held=[r for r in allrows if len(parents[key(r['standard'])])>1]
write_json(report/'conflicts.json',held)
valid=[r for r in allrows if r not in held]
def check(e):
    post=posts[e['tweet_id']]
    return (post['researcher_id']==e['researcher_id'] and post['url']==e['url'] and
            post['created_at']==e['created_at'] and e['evidence_quote'] in post['author_text'] and e['surface'] in e['evidence_quote'])
assert all(check(e) for r in valid for e in r['events'])
bounds=load(BASE/'boundaries.json')
combined=clean.release(bounds,valid)
previous=load(BASE/'parents.json')
rows,roots,policy=clean.prepare(valid,previous,bounds)
pn,pm,tn,tm=clean.summarize(rows,roots,policy)
def restricted(exclude):
    tmp=[r for r in rows if r['events'][0]['handle']!=exclude]
    nodes,m=rollup(tmp,'parent',roots,set())
    return dict(parents=len(nodes),multi=sum(n['authors']>=2 for n in nodes),records=len(m),evidence=len(tmp))
def overview():
    authors=Counter(r['events'][0]['handle'] for r in rows)
    seen=Counter(e['tweet_id'] for r in rows for e in r['events'])
    lead=authors.most_common(1)[0][0]
    sample=[]
    for p in people:
        who=p['handle']
        rs=[r for r in rows if r['events'][0]['handle']==who]
        sample.append(dict(**p,evidence=len(rs),technical_posts=len({r['events'][0]['tweet_id'] for r in rs}),parents=len(set(r['parent'] for r in rs))))
    write_json(report/'authors.json',sample)
    usage=[json.loads(x) for x in (CACHE.parent/'usage.jsonl').read_text().splitlines()]
    return dict(people=len(people),posts=len(posts),units=580,failed_units=len(load(report/'failed.json')),
        accepted_authors=len(authors),technical_posts=len(seen),terms=sum(not t['is_self_anchor'] for t in tn),
        direct=sum(p['direct_mentions'] for p in pn),**restricted(None),leader=lead,lead_evidence=authors[lead],
        other=restricted(lead),held=len(held),initial_anchors=len(initial),combined_anchors=len(combined['active_registry']),
        new_anchors=[v['name'] for k,v in combined['active_registry'].items() if k not in initial],
        costs_upper_usd=round(sum(r['upper_usd'] for r in usage),5))
stats=overview()
print(stats)
print([(p['name'],p['authors'],p['records']) for p in pn if p['authors']>=2])
print([p['handle'] for p in load(report/'authors.json') if not p['evidence']])
assert len(rows)==len(set(e['event_id'] for r in rows for e in r['events']))
assert len(rows)+len(held)==len(allrows)
assert len(combined['crosswalk'])==len(load(BASE/'crosswalk.json'))+len(rows)
assert all(r['name'] in {v['name'] for v in initial.values()} for item in rows for r in item['retrieved'])
for name,obj in [('summary',stats),('parents',pn),('terms',tn),('crosswalk',rows),('parent_mapping',pm),('term_mapping',tm),('simulated_registry',combined['active_registry'])]:
    write_json(report/(name+'.json'),obj)
clean.database(report/'new20.sqlite',rows,pn,tn,pm,tm,clean.lexicon(pn,tn))
db=sqlite3.connect(report/'new20.sqlite')
assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
assert db.execute('select count(*) from lineage').fetchone()[0]==len(rows)
db.close()
