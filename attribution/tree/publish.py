"""Materialize a two-level tree; preserve event lineage and both count grains."""
from collections import Counter, defaultdict
import json, sqlite3, tempfile, os
from pathlib import Path
from ..prepare import WINDOW
from .pipeline import CACHE, OUTPUT, HERE, WORK, valid, build, write_json, load

def qualify(authors,conversations):
    return authors>=2 or conversations>=3

def identity(name):
    return build.norm(name)

def finalize(items,roots,anchors,review):
    # new reviewed parent added after the batch, available to subsequent retrieval
    roots.setdefault('Software Engineering',dict(cn='软件工程',leaves=['software_automation'],keywords='software development'))
    known={identity(n):(p,n) for n,p in anchors.items()}
    known.update({identity(p):(p,p) for p in roots})
    rows=[]
    order=sorted(items.values(),key=lambda x:(x['status']!='active',x['first_at'],x['concept_id']))
    for x in order:
        raw,p,t=x['proposal']
        why=''
        if x['name'] in review:
            p,t,why=review[x['name']]
        valid(t)
        if p not in roots:raise ValueError(p)
        seen=known.get(identity(t))
        if seen and seen[0]!=p:
            raise ValueError(f'Ambiguous parent for {t}: {p}, {seen[0]}')
        if seen:t=seen[1]
        if x['status']=='active':action='SEED'
        elif seen:action='MERGE'
        else:action='NEST'
        if raw=='MERGE' and not seen and not why:
            # A new string cannot be an alias of an anchor that does not exist.
            t=x['term']
            if identity(t) in known:raise ValueError('Unverified alias '+t)
            why='没有已存在的同义目标，保留原术语'
        if action=='MERGE' and raw=='NEST' and not why:why='同一规范术语只建立一次'
        known[identity(t)]=(p,t)
        rows.append(dict(x,operation=action,parent=p,standard=t,why=why,
                         parent_id=build.tag('parent',p),term_id=build.tag('term',p+'/'+t)))
    return rows

def rollup(rows,level,roots,anchors):
    grouped=defaultdict(list)
    field=level+'_id'
    for r in rows:grouped[r[field]].append(r)
    nodes=[];mapping=[]
    for key,group in sorted(grouped.items()):
        sample=group[0]
        p=sample['parent']
        name=p if level=='parent' else sample['standard']
        authors=set();convs=set();promoted_at=None
        events=sorted([e for r in group for e in r['events']],key=lambda e:(e['available_at'],e['event_id']))
        data=defaultdict(list)
        for e in events:
            who,cid=e['researcher_id'],e['conversation_id']
            authors.add(who);convs.add(cid)
            if not promoted_at and qualify(len(authors),len(convs)):
                promoted_at=e['available_at']
            data[(who,cid)].append(e)
        for (who,cid),evs in data.items():
            mapping.append(dict(node_id=key,researcher_id=who,conversation_id=cid,
                         first_at=min(e['created_at'] for e in evs),available_at=min(e['available_at'] for e in evs),
                         event_ids=[e['event_id'] for e in evs]))
        seed=level=='term' and name in anchors
        active=bool(seed or promoted_at)
        nodes.append(dict(node_id=key,name=name,parent_id=sample['parent_id'],parent=p,cn=roots[p]['cn'],
                    terms=len({r['term_id'] for r in group}),sources=len(group),authors=len(authors),
                    conversations=len(convs),records=len(data),evidence=len(events),
                    status='active' if active else 'candidate',reason='seed' if seed else 'threshold' if active else 'pending',
                    threshold_at=promoted_at,handles=sorted({e['handle'] for e in events})))
    return sorted(nodes,key=lambda x:(-x['authors'],-x['records'],x['name'])),mapping

def create(db,rows,parents,terms,pm,tm):
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript("""
    CREATE TABLE parents(parent_id TEXT PRIMARY KEY,name TEXT UNIQUE,cn TEXT,authors INT,conversations INT,
      records INT,terms INT,status TEXT,threshold_at TEXT);
    CREATE TABLE terms(term_id TEXT PRIMARY KEY,parent_id TEXT REFERENCES parents, name TEXT,
      authors INT,conversations INT,records INT,status TEXT,reason TEXT,threshold_at TEXT,UNIQUE(parent_id,name));
    CREATE TABLE crosswalk(concept_id TEXT PRIMARY KEY,original TEXT,extracted TEXT,cluster INT,
      term_id TEXT REFERENCES terms,operation TEXT CHECK(operation IN ('MERGE','NEST','SEED')),retrieved TEXT,
      proposal TEXT,why TEXT,term_source TEXT,extracted_at TEXT,linked_at TEXT);
    CREATE TABLE evidence(event_id TEXT PRIMARY KEY,concept_id TEXT REFERENCES crosswalk,researcher_id TEXT,
      handle TEXT,conversation_id TEXT,tweet_id TEXT,created_at TEXT,available_at TEXT,url TEXT,surface TEXT,
      evidence_quote TEXT,action TEXT,kind TEXT);
    CREATE VIEW lineage AS SELECT e.*,c.original,c.extracted,c.cluster,c.operation,c.why,t.term_id,t.name AS term,
      p.parent_id,p.name AS parent,p.cn FROM evidence e JOIN crosswalk c USING(concept_id)
      JOIN terms t USING(term_id) JOIN parents p USING(parent_id);
    """)
    db.executemany('INSERT INTO parents VALUES(:node_id,:name,:cn,:authors,:conversations,:records,:terms,:status,:threshold_at)',parents)
    db.executemany('INSERT INTO terms VALUES(:node_id,:parent_id,:name,:authors,:conversations,:records,:status,:reason,:threshold_at)',terms)
    dump=lambda x:json.dumps(x,ensure_ascii=False)
    for r in rows:
        db.execute('INSERT INTO crosswalk VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(r['concept_id'],r['name'],r['term'],
            r['cluster'],r['term_id'],r['operation'],dump(r['retrieved']),dump(r['proposal']),r['why'],
            r.get('term_source','seed'),r.get('extracted_at'),r.get('linked_at')))
        db.executemany('INSERT INTO evidence VALUES(:event_id,:concept_id,:researcher_id,:handle,:conversation_id,:tweet_id,:created_at,:available_at,:url,:surface,:evidence_quote,:action,:kind)',
                       [dict(e,concept_id=r['concept_id']) for e in r['events']])
    for level,data in [('parent',pm),('term',tm)]:
        db.execute(f"""CREATE TABLE {level}_mapping({level}_id TEXT REFERENCES {level}s, researcher_id TEXT,
          conversation_id TEXT,first_at TEXT,available_at TEXT,event_ids TEXT,
          PRIMARY KEY({level}_id,researcher_id,conversation_id))""")
        db.executemany(f'INSERT INTO {level}_mapping VALUES(:node_id,:researcher_id,:conversation_id,:first_at,:available_at,:event_ids)',
                       [dict(r,event_ids=dump(r['event_ids'])) for r in data])
    if list(db.execute('PRAGMA foreign_key_check')):raise ValueError('Broken evidence reference')

def publish(items,roots,anchors):
    rows=finalize(items,roots,anchors,load(HERE/'review.json'))
    pn,pm=rollup(rows,'parent',roots,anchors)
    tn,tm=rollup(rows,'term',roots,anchors)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        path=Path(tmp)/'attribution.sqlite'
        db=sqlite3.connect(path)
        try:
            with db:create(db,rows,pn,tn,pm,tm)
        finally:db.close()
        os.replace(path,CACHE/path.name)
    stats=dict(original=len(rows),clusters=len({r['cluster'] for r in rows if r['cluster'] is not None}),
        operations=dict(Counter(r['operation'] for r in rows)),terms=len(tn),parents=len(pn),
        parent_records=len(pm),term_records=len(tm),evidence=sum(len(r['events']) for r in rows),
        accepted_parents=sum(n['status']=='active' for n in pn),accepted_terms=sum(n['status']=='active' for n in tn),
        promoted_terms=sum(n['reason']=='threshold' for n in tn),
        candidates_reusing=sum(r['status']!='active' and r['standard'] in [t['name'] for t in r['retrieved']] for r in rows),
        reviewed=len([r for r in rows if r['why']]),
        cost_estimate_usd=round(sum(o['upper_usd'] for o in map(json.loads,(WORK/'usage.jsonl').read_text().splitlines()) if o.get('stage') in ('tree','term','incoming')),5))
    export={**anchors,**{n['name']:n['parent'] for n in tn if n['status']=='active'}}
    for k,d in dict(summary=stats,parents=pn,terms=tn,crosswalk=rows,parent_mapping=pm,term_mapping=tm,anchors=export).items():
        write_json(OUTPUT/(k+'.json'),d)
    template=HERE/'dashboard.html'
    if template.exists():
        payload=json.dumps(dict(window=WINDOW,stats=stats,parents=pn,terms=tn,rows=rows),ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
        (OUTPUT/'index.html').write_text(template.read_text().replace('DATA_HERE',payload),encoding='utf8')
    destination=WINDOW+'/v3/index.html'
    (OUTPUT.parent.parent/'index.html').write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>归因看板</title>'
        f'<meta http-equiv="refresh" content="0;url={destination}">'
        f'<a href="{destination}">打开母概念看板</a></html>',encoding='utf8')
    print(stats)
