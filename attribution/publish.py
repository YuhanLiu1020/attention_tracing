"""Build an isolated V2 snapshot from cached responses. No model or network calls."""
import collections,json,sqlite3,tempfile,os
from pathlib import Path
from . import build,concepts,second
from .refine import process,TYPES,release_gate
from .evaluate import evaluate
from .prepare import HERE,OUT,WORK,ROOT,WINDOW,load,write_json

OUTPUT=OUT/'v2'
DB=second.CACHE/'attribution.sqlite'

def snapshot(db,until,mode='published'):
    if mode not in ('published','observed'):raise ValueError(mode)
    return [dict(x) for x in db.execute((ROOT/'sql/focus_v2.sql').read_text(),dict(until=until,mode=mode))]

def breadth(rows,id_col):
    authors=collections.defaultdict(set)
    for r in rows:authors[r[id_col]].add(r['researcher_id'])
    return dict(rows=len(rows),targets=len(authors),multi=sum(len(v)>=2 for v in authors.values()),
                authors=len(set().union(*authors.values())))

def database(path,units,events,links):
    db=build.database(path,units,events)
    try:
        with db:
            extra='source_pass original_action judge changes raw_candidate verification entity_id concept_id concept concept_state'.split()
            for k in extra:db.execute('ALTER TABLE decisions ADD COLUMN '+k+' TEXT')
            db.executemany('UPDATE decisions SET '+','.join(k+'=?' for k in extra)+' WHERE event_id=?',
                [tuple(json.dumps(r[k],ensure_ascii=False) if isinstance(r[k],(dict,list)) else r[k] for k in extra)+(r['event_id'],) for r in events])
            db.executemany('INSERT OR REPLACE INTO registry VALUES (?,?,?)',[(k,a,n) for a,(k,n) in TYPES.items()])
            db.executemany('DELETE FROM registry WHERE alias=? AND kind<>?',[(a,k) for a,(k,_) in TYPES.items()])
            until='9999-12-31T23:59:59Z'
            detailed=build.snapshot(db,until,'published')
            db.execute("CREATE TABLE mapping AS SELECT * FROM decisions WHERE 0")
            db.executemany('INSERT INTO mapping SELECT * FROM decisions WHERE event_id=?',[(r['event_id'],) for r in detailed])
            db.execute('CREATE UNIQUE INDEX dedup ON mapping(researcher_id,conversation_id,target_id)')
            focus=snapshot(db,until)
            db.execute("""CREATE TABLE focus_mapping(researcher_id TEXT,handle TEXT,conversation_id TEXT,
              dimension TEXT,focus_id TEXT,label TEXT,first_at TEXT,event_id TEXT REFERENCES decisions(event_id),
              evidence_at TEXT,action TEXT,relation TEXT,evidence_events TEXT,
              PRIMARY KEY(researcher_id,conversation_id,dimension,focus_id))""")
            db.executemany('INSERT INTO focus_mapping VALUES (:researcher_id,:handle,:conversation_id,:dimension,:focus_id,:label,:first_at,:event_id,:evidence_at,:action,:relation,:evidence_events)',focus)
            for name,dim in [('topic','subsector'),('concept','concept'),('entity','entity')]:
                db.execute(f"CREATE VIEW {name}_mapping AS SELECT *,focus_id AS {name}_id FROM focus_mapping WHERE dimension='{dim}'")
            db.execute("""CREATE TABLE concept_registry AS SELECT d.concept_id,min(d.concept) AS name,d.sector,d.leaf,
                CASE WHEN max(d.concept_state='active') THEN 'active'
                     WHEN count(distinct d.researcher_id)>=2 THEN 'review' ELSE 'candidate' END AS status,
                count(distinct d.researcher_id) AS authors,count(distinct d.conversation_id) AS conversations,
                min(d.created_at) AS first_at,group_concat(distinct d.canonical) AS variants
                FROM decisions d WHERE d.concept_id IS NOT NULL AND d.verdict IN ('eligible','proposed') GROUP BY d.concept_id""")
            db.execute('CREATE UNIQUE INDEX concept_identity ON concept_registry(concept_id)')
            db.execute('CREATE TABLE concept_aliases(alias TEXT PRIMARY KEY,sector TEXT,leaf TEXT,name TEXT)')
            db.executemany('INSERT INTO concept_aliases VALUES (?,?,?,?)',[(k,*v) for k,v in concepts.ALIAS.items()])
            db.execute('CREATE TABLE relation_candidates(source_id TEXT,target_id TEXT,relation TEXT,checked_at TEXT,source_url TEXT,target_url TEXT,PRIMARY KEY(source_id,target_id))')
            db.executemany('INSERT INTO relation_candidates VALUES (:source_id,:target_id,:relation,:checked_at,:source_url,:target_url)',links)
            registry=[dict(x) for x in db.execute('SELECT * FROM concept_registry ORDER BY authors DESC, conversations DESC,name')]
            if list(db.execute('PRAGMA foreign_key_check')):raise ValueError('broken references')
        return detailed,focus,registry
    finally:db.close()

def publish():
    units,events=process()
    links=list(concepts.suggestions(events))
    release_gate(events)
    for r in events:concepts.normalize(r)
    active_ids={r['concept_id'] for r in events if r['verdict'] in ('eligible','proposed')}
    links=[r for r in links if {r['source_id'],r['target_id']}<=active_ids]
    with tempfile.TemporaryDirectory(dir=second.CACHE) as tmp:
        path=Path(tmp)/DB.name
        mapping,focus,registry=database(path,units,events,links)
        os.replace(path,DB)
    old=load(OUT/'mapping.json')
    stats,labels=evaluate(events,units)
    groups={d:[r for r in focus if r['dimension']==d] for d in ('entity','concept','subsector')}
    by_kind=lambda rows:dict(collections.Counter(x['kind'] for x in rows))
    usage=[json.loads(line) for line in (WORK/'usage.jsonl').read_text().splitlines()]
    summary=dict(**load(OUT/'preparation.json'),decisions=len(events),candidates=sum(r['status']!='active' for r in registry),
        verdicts=dict(collections.Counter(r['verdict'] for r in events)),by_kind=by_kind(mapping),v1_kind=by_kind(old),
        v1=breadth(old,'target_id'),v2=breadth(mapping,'target_id'),dimensions={d:breadth(rs,'focus_id') for d,rs in groups.items()},
        registry=dict(collections.Counter(r['status'] for r in registry)),suggestions=dict(collections.Counter(r['relation'] for r in links)),
        evaluated=stats,estimated_usd=round(sum(r['upper_usd'] for r in usage if r.get('stage')),5))
    for k,data in dict(all_decisions=events,mapping=mapping,focus_mapping=focus,concept_registry=registry,
                       relation_candidates=links,dev_cases=labels,summary=summary,review=[r for r in events if r['verdict']=='review']).items():
        write_json(OUTPUT/(k+'.json'),data)
    ids={r['unit_id'] for r in events}
    payload=dict(stats=summary,window=WINDOW,units=units,events=events,mapping=mapping,people=load(HERE/'pilot.json'),
        empty=[u['unit_id'] for u in units if u['unit_id'] not in ids],clean=load(OUT/'excluded.json'),
        registry=registry,links=links,labels=labels,focus=focus)
    raw=json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    layout=(HERE/'report.html').read_text().replace('lab:"实验室"','lab:"实验室",benchmark:"评测基准",dataset:"数据集"')
    layout=layout.replace('const reasons={','const reasons={evaluation_unconfirmed:"未找到评测依据",domain_unconfirmed:"缺少领域依据",paper_overlap:"同一引文仅证明论文发布",compound_topic:"复合技术主题待拆分",judge_mention:"复核为泛提",judge_context:"复核为背景",judge_unclear:"仅凭作者原文无法确认",context_quote_conflict:"候选引文来自外部上下文",unnamed_entity:"名称不明确",')
    layout=layout.replace('if(t.reason)info.append','''if(t.judge){
    info.append(el("p","模型初判　"+kind[t.original_kind]+" · "+action[t.original_action]+"　/　作者原文复核　"+(action[t.judge]||t.judge)));
    if(t.concept)info.append(el("b","标准概念　"+t.concept+" · "+(t.concept_state==="active"?"已确认":"候选")));
    if(t.changes)info.append(el("small","变更　"+t.changes));
    }if(t.reason)info.append''')
    layout=layout.replace('[t.canonical,t.surface','[t.concept,t.canonical,t.surface').replace('</script></html>',(HERE/'review_v2.js').read_text()+'\n</script></html>')
    write=layout.replace('DATA_HERE',raw)
    (OUTPUT/'index.html').write_text(write,encoding='utf8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':publish()
