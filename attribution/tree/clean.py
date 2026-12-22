"""Build the published views from the frozen V4 baseline and committed batches."""
import argparse, json, sqlite3, tempfile, os
from pathlib import Path
from .naming import canonical_key as key, same_node, title
from .consolidate import BASE,CACHE,DEST
from .pipeline import build,load,write_json,HERE
from .publish import rollup,create,qualify
from .registry import read_active
from collection.timeline import atomic
from ..prepare import WINDOW

def structural_gate(n,clear):
    failures=[]
    if not qualify(n['authors'],n['conversations']):failures.append('frequency')
    if n['terms']<3:failures.append('children')
    if not clear:failures.append('boundary')
    return failures

def prepare(rows,previous,boundaries):
    policy={key(b['name']):b for b in boundaries}
    roots={title(b['name']):dict(cn=b.get('cn',b['name'])) for b in boundaries if b['target']==b['name']}
    for r in previous:
        if title(r['name']) in roots:roots[title(r['name'])]['cn']=r['cn']
    chosen={key(p):p for p in roots}
    owner={key(p):key(p) for p in roots}
    out=[]
    for r in rows:
        p=title(policy[key(r['parent'])]['target'])
        before=title(r['standard'])
        # Direct mentions of a merged alias still refer to the surviving parent.
        direct=same_node(p,before) or same_node(r['parent'],before)
        t=p if direct else chosen.setdefault(key(before),before)
        if owner.setdefault(key(t),key(p))!=key(p):
            raise ValueError('One canonical name has multiple parent assignments: '+t)
        out.append(dict(r,previous_parent=r.get('previous_parent',r['parent']),
                        previous_standard=r.get('previous_standard',r['standard']),
                        previous_term_id=r.get('previous_term_id',r['term_id']),term=title(r['term']),standard=t,parent=p,
                        canonical_key=key(t),is_self_anchor=direct,
                        parent_id=build.tag('parent',key(p)),term_id=build.tag('term',key(p)+'/'+key(t))))
    return out,roots,policy

def summarize(rows,roots,policy):
    seeds={r['standard'] for r in rows if r['operation']=='SEED'}
    pn,pm=rollup(rows,'parent',roots,seeds)
    tn,tm=rollup(rows,'term',roots,seeds)
    parents={n['node_id']:n for n in pn}
    for p in pn:
        rule=policy[key(p['name'])]
        sub=[t for t in tn if t['parent_id']==p['node_id']]
        direct=[t for t in sub if same_node(t['name'],p['name'])]
        p.update(canonical_key=key(p['name']),terms=len(sub)-len(direct),
                 direct_mentions=sum(t['records'] for t in direct),direct_evidence=sum(t['evidence'] for t in direct),
                 definition=rule['definition'],excludes=rule['excludes'],
                 boundary_clear=bool(rule['clear'] and rule['excludes'].strip() and rule['definition'].strip()))
        p['blocked_by']=structural_gate(p,p['boundary_clear'])
        p.update(status='candidate' if p['blocked_by'] else 'active',
                 reason=','.join(p['blocked_by']) or 'structural')
    for t in tn:
        p=parents[t['parent_id']]
        direct=same_node(t['name'],p['name'])
        t.update(canonical_key=key(t['name']),is_self_anchor=direct)
        if direct:t.update(status='direct',reason='direct')
        elif p['status']!='active':t.update(status='candidate',reason='parent_pending')
    return pn,pm,tn,tm

def lexicon(pn,tn):
    active={p['node_id']:p for p in pn if p['status']=='active'}
    out={}
    for n in [*active.values(),*tn]:
        if n['status']!='active' or n['parent_id'] not in active or n.get('is_self_anchor'):continue
        p=active[n['parent_id']]
        label=title(n['name'])
        record=dict(name=label,parent=p['name'],canonical_key=key(label),status='active',
                    kind='parent' if n['node_id']==p['node_id'] else 'term',
                    definition=p['definition'],excludes=p['excludes'])
        if out.setdefault(key(label),record)!=record:raise ValueError(label)
    return dict(sorted(out.items()))

def database(path,rows,pn,tn,pm,tm,vocab):
    db=sqlite3.connect(path)
    try:
        with db:
            create(db,rows,pn,tn,pm,tm)
            db.executescript("""
              ALTER TABLE parents ADD COLUMN canonical_key TEXT;
              ALTER TABLE parents ADD COLUMN definition TEXT;
              ALTER TABLE parents ADD COLUMN excludes TEXT;
              ALTER TABLE parents ADD COLUMN boundary_clear INTEGER;
              ALTER TABLE parents ADD COLUMN direct_mentions INTEGER;
              ALTER TABLE parents ADD COLUMN direct_evidence INTEGER;
              ALTER TABLE parents ADD COLUMN blocked_by TEXT;
              ALTER TABLE terms ADD COLUMN canonical_key TEXT;
              ALTER TABLE terms ADD COLUMN is_self_anchor INTEGER;
              CREATE UNIQUE INDEX parent_key ON parents(canonical_key);
              CREATE UNIQUE INDEX term_key ON terms(canonical_key);
              CREATE TABLE active_anchors(canonical_key TEXT PRIMARY KEY,name TEXT,kind TEXT,parent TEXT,definition TEXT,excludes TEXT);
              CREATE VIEW child_terms AS SELECT * FROM terms WHERE is_self_anchor=0;
              CREATE VIEW direct_mentions AS SELECT l.* FROM lineage l JOIN terms t USING(term_id) WHERE t.is_self_anchor=1;
            """)
            db.executemany("""UPDATE parents SET canonical_key=:canonical_key,definition=:definition,excludes=:excludes,
                boundary_clear=:boundary_clear,direct_mentions=:direct_mentions,direct_evidence=:direct_evidence,
                blocked_by=CASE WHEN :status='candidate' THEN :reason ELSE '' END WHERE parent_id=:node_id""",pn)
            db.executemany('UPDATE terms SET canonical_key=:canonical_key,is_self_anchor=:is_self_anchor WHERE term_id=:node_id',tn)
            db.executemany('INSERT INTO active_anchors VALUES(:canonical_key,:name,:kind,:parent,:definition,:excludes)',vocab.values())
            if list(db.execute('PRAGMA foreign_key_check')):raise ValueError('Broken evidence links')
    finally:db.close()

def release(boundaries,additions=(),*,checkpoint=None):
    source=load(BASE/'crosswalk.json')+list(additions)
    rows,roots,policy=prepare(source,load(BASE/'parents.json'),boundaries)
    pn,pm,tn,tm=summarize(rows,roots,policy)
    # New installations inherit a reviewed vocabulary, but no historical evidence.
    starter=BASE/'active_registry.json'
    pinned=read_active(starter) if starter.exists() else {}
    for node in pn+tn:
        approved=pinned.get(node['canonical_key'])
        if not approved or node.get('is_self_anchor'):continue
        if approved['parent']!=node['parent']:raise ValueError('Starter anchor conflict')
        node.update(status='active',reason='seed')
        if 'blocked_by' in node:node['blocked_by']=[]
    for term in tn:
        if term['reason']=='parent_pending' and key(term['parent']) in pinned and term['threshold_at']:
            term.update(status='active',reason='threshold')
    vocab={**pinned,**lexicon(pn,tn)}
    ids=[e['event_id'] for r in rows for e in r['events']]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate event')
    for mapping in (pm,tm):
        if sorted(ids)!=sorted(i for m in mapping for i in m['event_ids']):raise ValueError('Lineage loss')
    stats=dict(parents=len(pn),accepted_parents=sum(p['status']=='active' for p in pn),terms=sum(not t['is_self_anchor'] for t in tn),
        accepted_terms=sum(t['status']=='active' for t in tn),self_anchors=sum(t['is_self_anchor'] for t in tn),
        evidence=len(ids),parent_records=len(pm),direct_mentions=sum(p['direct_mentions'] for p in pn),
        direct_evidence=sum(p['direct_evidence'] for p in pn),anchors=len(vocab),
        normalized=sum(r['standard']!=r['previous_standard'] for r in rows),
        merged_parents=sum(b['target']!=b['name'] for b in boundaries))
    CACHE.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        path=Path(tmp)/'attribution.sqlite'
        database(path,rows,pn,tn,pm,tm,vocab)
        # All validations passed. A crash during publication can now be replayed offline.
        if checkpoint is not None:write_json(CACHE/'pending.json',checkpoint)
        os.replace(path,CACHE/path.name)
    data=dict(summary=stats,parents=pn,terms=tn,crosswalk=rows,parent_mapping=pm,term_mapping=tm,
              active_registry=vocab,anchors={r['name']:r['parent'] for r in vocab.values()},boundaries=boundaries)
    for name,value in data.items():write_json(DEST/(name+'.json'),value)
    render(rows,pn,tn,stats)
    if checkpoint is not None:os.replace(CACHE/'pending.json',CACHE/'state.json')
    print(stats)
    return data

def render(rows,pn,tn,stats):
    template=HERE/'dashboard_v4.html'
    if not template.exists():return
    dates=[e['created_at'][:10] for r in rows for e in r['events']]
    payload=json.dumps(dict(window=WINDOW,last=max(dates,default=WINDOW[:10]),stats=stats,parents=pn,terms=tn,rows=rows),
                       ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    atomic(DEST/'index.html',template.read_text().replace('DATA_HERE',payload).encode())
    if len(WINDOW)>21:return
    url=WINDOW+'/v4/index.html'
    atomic(DEST.parent.parent/'index.html',f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={url}"><a href="{url}">打开母概念看板</a>'.encode())

def rebuild():
    pending=CACHE/'pending.json'
    path=pending if pending.exists() else CACHE/'state.json'
    extra=load(path) if path.exists() else {}
    release(load(BASE/'boundaries.json')+extra.get('new_roots',[]),extra.get('additions',[]),
            checkpoint=extra if path==pending else None)

def main():
    p=argparse.ArgumentParser()
    p.parse_args()
    rebuild()

if __name__=='__main__':main()
