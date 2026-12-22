"""Offline verification and typed normalization. Does not write the v1 trend store."""
from pathlib import Path
import argparse, collections, re, sqlite3, tempfile, unicodedata, os
from .infer import WORK, CACHE, SYSTEM, MODEL, SCHEMA, TAX, cachefile, validate, load, stamp, json, hashlib, write_json
from .prepare import OUT, ROOT, HERE, WINDOW

ALIASES=load(HERE/'aliases.json')
LEAVES={k:set(v[1].split(',')) for k,v in TAX['sectors'].items()}
LAYERS={s:k for k,v in TAX['layers'].items() for s in v}
STRENGTH={'mention':0,'discuss':1,'question':1,'experiment':2,'adopt':3,'build':4}
SELF=re.compile(r"(?i)\b(i|i['’]m|my|we|our|us|mine|myself|ourselves)\b|我|我们|本人|本团队")
BEHAVIOR={
 "experiment":r"test|evaluat|ran\b|try|tried|measur|benchmar|experiment|compar|reproduc|check|测试|试了|复现|实验|实测",
 "adopt":r"using|use\b|used|adopt|switch|migrat|deploy|running|run\b|integrat|moved|采用|部署|使用|迁移",
 "build":r"built|build|creat|engineer|train|design|implement|develop|contribut|authored|co-led|made|worked|invent|construct|wrote|implemented|研发|开发|训练|搭建|创建|实现"}
PRONOUN=re.compile(r"(?i)\b(it|this|that|these|those|its|them|they|their)\b|这|那|它")
def norm(s):
    s=unicodedata.normalize('NFKC',s).casefold().strip().lstrip('@')
    return re.sub(r'[\s\-_‐‑–—\u200b]+','',s)
def tag(kind,name):
    return kind+':'+hashlib.sha256(norm(name).encode()).hexdigest()[:20]
def registry(rows):
    out={}
    for k,name,*aliases in rows:
        for s in [name,*aliases]:
            slot=(k,norm(s))
            if slot in out and out[slot]!=name: raise ValueError("Alias collision "+s)
            out[slot]=name
    return out
ALIAS=registry(ALIASES['entities'])
def checked(u,t,when,seq):
    reasons=[]
    def flag(s): reasons.append(s)
    i=t["part"];ref=t["ref"]
    a=u["author"][i] if 0<=i<len(u["author"]) else {}
    q=t["evidence_quote"];s=t["surface"];name=t["name"].strip()
    k=t["kind"];sector=t["sector"];leaf=t["leaf"]
    original_kind=k
    for rule in ALIASES.get("typed_overrides",[]):
        if k==rule["from"] and norm(s)==norm(rule["alias"])==norm(name):
            k=rule["to"]
            t={**t,"kind":k}
    src=a.get('author_text','')
    start=src.find(q)
    if not a or start<0: flag('quote_not_in_author_part')
    if not norm(s) or not norm(name) or len(re.sub(r"@\w+|\W","",q))<3: flag("weak_evidence")
    ctx=None
    if ref==-1:
        if s not in q:flag('surface_outside_quote')
    else:
        if 0<=ref<len(u['context']):ctx=u['context'][ref]
        if not ctx or ctx['for_id']!=a.get('tweet_id') or s not in ctx['text'][:2400] or not PRONOUN.search(q):
            flag("invalid_reference")
        # Context-only names never enter the signal feed without independent review.
        if s not in q:flag('indirect_reference')
    if leaf!='new' and leaf not in LEAVES.get(sector,()):flag("unknown_leaf")
    if t["role"]=='focus' and t['action'] in BEHAVIOR:
        if not SELF.search(q) or not re.search(BEHAVIOR[t['action']],q,re.I):
            flag('personal_action_unconfirmed')
    if t['action']=='build' and re.search(r"(?i)hope (everyone|you)|build upon it|we recommend|we encourage",q):
        flag("invitation_not_build")
    if t['action']=='build' and re.search(r'(?i)\btrain(?:ing)? (?:data|set|examples|tasks)\b',q) and not re.search(r'(?i)\b(built|developed|we trained)\b',q):
        flag("training_as_noun")
    if t["action"]=='experiment' and re.search(r'(?i)benchmark',q) and not re.search(r'(?i)we tested|our tests|tried|I tested|we ran|we evaluated|we benchmarked',q):
        flag("benchmark_not_experiment")
    via=ALIAS.get((k,norm(s)))
    canonical=ALIAS.get((k,norm(name)),name)
    if k not in ("topic","problem"):
        if norm(s) in {norm(z) for z in ALIASES.get("ambiguous",[])}:flag("ambiguous_entity")
        if norm(s)!=norm(canonical) and via!=canonical:
            flag("unverified_entity_alias")
        if " + " in name or " / " in name:flag('compound_entity')
    if t['role']=='context':flag('context')
    elif t['action']=='mention':flag('mention_only')
    if any(r not in ('context','mention_only') for r in reasons):verdict='review'
    elif reasons:verdict='excluded'
    elif leaf=='new' and k in ('topic','problem'):verdict='proposed'
    else:verdict='eligible'
    for rule in ALIASES.get("promotions",[]):
        if verdict=="proposed" and norm(rule["label"])==norm(canonical):
            if rule["leaf"] not in LEAVES[rule["sector"]]: raise ValueError("Invalid promotion")
            sector=rule["sector"]
            t={**t,"sector":sector,"leaf":rule["leaf"]}
            verdict='eligible'
            when=max(when,rule["reviewed_at"])
    key=tag(k,canonical)
    return dict(event_id=u['unit_id']+'-'+str(seq),unit_id=u['unit_id'],conversation_id=u['conversation_id'],
        researcher_id=u['researcher_id'],handle=u['handle'],tweet_id=a.get('tweet_id'),
        created_at=a.get('created_at'),available_at=u["available_at"],observed_at=u["observed_at"],
        extracted_at=when,url=a.get("url"),target_id=key,canonical=canonical,layer=LAYERS.get(sector),
        **t,original_kind=original_kind,quote_start=start if start>=0 else None,quote_end=start+len(q) if start>=0 else None,
        ref_id=ctx["id"] if ctx else None,strength=STRENGTH[t['action']],verdict=verdict,
        reason=",".join(reasons),taxonomy_version=TAX['version'],alias_version=ALIASES['version'])

COLUMNS="""event_id unit_id conversation_id researcher_id handle tweet_id created_at available_at observed_at extracted_at url
target_id canonical layer part kind original_kind surface name sector leaf role action stance relation evidence_quote ref quote_start quote_end
ref_id strength verdict reason taxonomy_version alias_version""".split()
def database(path,units,events):
    db=sqlite3.connect(path)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
      CREATE TABLE units(unit_id TEXT PRIMARY KEY,conversation_id TEXT,handle TEXT,available_at TEXT,observed_at TEXT,payload TEXT);
      CREATE TABLE taxonomy(sector TEXT,leaf TEXT,layer TEXT,PRIMARY KEY(sector,leaf));
      CREATE TABLE registry(kind TEXT,alias TEXT,canonical TEXT,PRIMARY KEY(kind,alias));
    """)
    definition=', '.join(k+(' INTEGER' if k in {'strength','part','ref','quote_start','quote_end'} else ' TEXT') for k in COLUMNS)
    db.execute('CREATE TABLE decisions ('+definition+', PRIMARY KEY(event_id),FOREIGN KEY(unit_id) REFERENCES units)')
    with db:
        db.executemany("INSERT INTO taxonomy VALUES(?,?,?)",[(s,l,LAYERS[s]) for s,ls in LEAVES.items() for l in sorted(ls)])
        db.executemany("INSERT INTO registry VALUES(?,?,?)",[(k,n,c) for (k,n),c in ALIAS.items()])
        db.executemany("INSERT INTO units VALUES(?,?,?,?,?,?)",[(u['unit_id'],u['conversation_id'],u['handle'],u['available_at'],u['observed_at'],json.dumps(u,ensure_ascii=False)) for u in units])
        db.executemany("INSERT INTO decisions VALUES("+','.join(':'+k for k in COLUMNS)+')',events)
        db.execute("CREATE INDEX focus_lookup ON decisions(verdict,available_at,researcher_id,target_id)")
    return db

def discover(events):
    groups=collections.defaultdict(list)
    for e in events:
        if e['verdict']=='proposed':groups[norm(e['canonical'])].append(e)
    proposals=[]
    for key,items in groups.items():
        proposals.append(dict(label=items[0]['canonical'],sectors=sorted({i["sector"] for i in items}),
            authors=len({i["researcher_id"] for i in items}),
            conversations=len({i['conversation_id'] for i in items}),
            examples=[dict(event_id=i["event_id"],url=i["url"],surface=i['surface'],quote=i['evidence_quote']) for i in items]))
    return sorted(proposals,key=lambda p:(-p['authors'],-p['conversations'],p['label']))

def snapshot(db,until,mode):
    sql=(ROOT/'sql/attribution.sql').read_text()
    return [dict(x) for x in db.execute(sql,dict(until=until,mode=mode))]

def collapse_topics(rows):
    by_topic={}
    for x in rows:
        if x["leaf"]=="new" or x["kind"] not in ("topic","problem"): continue
        key=(x["researcher_id"],x["conversation_id"],x["sector"],x["leaf"])
        if key not in by_topic:
            by_topic[key]={k:x[k] for k in ("researcher_id","handle","conversation_id","layer","sector","leaf","created_at")}
            by_topic[key].update(evidence_events=[],topic_id=x["sector"]+"/"+x["leaf"])
        by_topic[key]["evidence_events"].append(x["event_id"])
    return list(by_topic.values())

def build():
    units=load(WORK/'units.json')
    src=sqlite3.connect((ROOT/'data/attention.sqlite').as_uri()+'?mode=ro',uri=True)
    events=[];missing=[];no_targets=[]
    for u in units:
        for a in u["author"]:
            original=src.execute("SELECT researcher_id,author_text,created_at,url FROM tweets WHERE id=?",(a["tweet_id"],)).fetchone()
            if original!=(u['researcher_id'],a['author_text'],a['created_at'],a['url']):raise ValueError("Check author source "+a['tweet_id'])
        f=cachefile(u)
        if not f.exists():missing.append(u["unit_id"]);continue
        record=load(f)
        if record["unit_id"]!=u["unit_id"]:raise ValueError("Cache mismatch")
        targets=validate(record["decision"])["targets"]
        if not targets:no_targets.append(u["unit_id"])
        for i,t in enumerate(targets):
            events.append(checked(u,t,record["at"],i))
    src.close()
    if missing:raise ValueError(f'{len(missing)} missing responses, run inference first')
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        target=WORK/'attribution.sqlite'
        temp=Path(d)/target.name
        db=database(temp,units,events)
        mapping=snapshot(db,"9999-12-31T23:59:59Z","published")
        db.execute("CREATE TABLE mapping AS SELECT * FROM decisions WHERE 0")
        db.executemany('INSERT INTO mapping VALUES('+','.join(':'+k for k in COLUMNS)+')',mapping)
        db.execute('CREATE UNIQUE INDEX dedup ON mapping(researcher_id,conversation_id,target_id)')
        topics=collapse_topics(mapping)
        db.execute("CREATE TABLE topic_mapping(researcher_id TEXT,handle TEXT,conversation_id TEXT,topic_id TEXT,created_at TEXT,evidence_events TEXT,PRIMARY KEY(researcher_id,conversation_id,topic_id))")
        db.executemany("INSERT INTO topic_mapping VALUES(?,?,?,?,?,?)",[(r['researcher_id'],r['handle'],r['conversation_id'],r['topic_id'],r['created_at'],json.dumps(r['evidence_events'])) for r in topics])
        db.commit()
        db.close()
        os.replace(temp,target)
    proposals=discover(events)
    count=collections.Counter(r["verdict"] for r in events)
    summary=dict(**load(OUT/'preparation.json'),no_targets=len(no_targets),decisions=len(events),
        verdicts=dict(count),deduplicated=count["eligible"]-len(mapping),mapped=len(mapping),
        researchers_mapped=len({e['researcher_id'] for e in mapping}),unique_targets=len({e['target_id'] for e in mapping}),
        by_kind=dict(collections.Counter(e['kind'] for e in mapping)),by_action=dict(collections.Counter(e['action'] for e in mapping)),
        topic_mappings=len(topics),candidates=len(proposals),model=MODEL,version=TAX['version'],alias_version=ALIASES['version'])
    for name,data in [('mapping',mapping),('topic_mapping',topics),('all_decisions',events),('unknown_topics',proposals),
                      ('review',[r for r in events if r['verdict']=='review']),('no_targets',no_targets),('summary',summary)]:
        write_json(OUT/(name+'.json'),data)
    payload=dict(stats=summary,window=WINDOW,units=units,events=events,mapping=mapping,
                 people=load(HERE/'pilot.json'),empty=no_targets,clean=load(OUT/'excluded.json'))
    raw=json.dumps(payload,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    (OUT/'index.html').write_text((HERE/'report.html').read_text(encoding='utf8').replace("DATA_HERE",raw),encoding='utf8')
    print(summary)

if __name__=="__main__":build()
