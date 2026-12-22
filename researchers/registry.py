"""Offline researcher registry and dated cohort ledger. Python 3.10+."""
import argparse, collections, datetime as dt, hashlib, json, re, sqlite3, tempfile, os
from pathlib import Path
if __package__:
    from .collect import check_handle, read_log
else:
    from collect import check_handle, read_log

HERE=Path(__file__).resolve().parent
START="2026-12-21T03:49:49+00:00"
LABELS={"agents":"智能体","training":"训练与推理","infra":"AI 基础设施",
        "physical":"多模态与物理智能","evaluation":"评测、安全与方法","other":"待归类"}
RULES={
 "编程智能体":r"coding agents?|agentic coding|SWE-agent|Hermes Agent",
 "智能体":r"\bagents?\b|agentic","强化学习":r"\bRL\b|reinforcement learning",
 "世界模型":r"world models?", "多模态":r"multimodal|audio-visual",
 "机器人":r"robotics|robot foundation","空间智能":r"spatial intelligence",
 "模型评测":r"\bevals?\b|benchmark|eval metrics|ARC-AGI|SWE-bench",
 "模型对齐":r"\balignment\b","AI 安全":r"\bsafety\b",
 "推理系统":r"vllm|sglang|sgl_project|\binference\b",
 "机器学习系统":r"PyTorch|\bJAX\b|ML Systems|mlsys|raydistributed|bitsandbytes",
 "生成模型":r"\bGANs?\b|generative models|diffusion",
 "预训练":r"pre[- ]?training","后训练":r"post[- ]?training","推理模型":r"reasoning",
 "检索":r"retrieval|SBERT|ML for search","语音":r"audio|speech","AI for Science":r"AI for science|AI4science"}
def dump(x):
    return json.dumps(x,ensure_ascii=False,indent=2)+"\n"

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def utc(iso):
    t=dt.datetime.fromisoformat(iso.replace("Z","+00:00"))
    if t.tzinfo is None: raise ValueError("Timezone required")
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")

def fingerprint(bio):
    return hashlib.sha256(bio.encode()).hexdigest()

def membership(baseline,changes):
    periods=[]
    active={}
    ids=set()
    if len(baseline)!=50: raise ValueError("Expected 50 baseline entries")
    def enter(h,uid,stamp,why,group,split):
        h=check_handle(h)
        if not why.strip() or not uid.isdigit() or h in active or uid in ids or len(active)>=50:
            raise ValueError("Bad/duplicate membership: "+h)
        if group not in LABELS or group=="other": raise ValueError(group)
        rec=dict(handle=h,user_id=uid,start_at=stamp,end_at=None,enter_reason=why,
                 exit_reason=None,stratum=group,split=split)
        active[h]=rec
        periods.append(rec)
        ids.add(uid)
    for r in baseline:
        enter(r["handle"],r["user_id"],START,"初版分层抽样",r["stratum"],r["split"])
    stamp=START
    for c in changes:
        t=utc(c["at"])
        if t>dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"):
            raise ValueError("Future membership change")
        if t<=stamp or not c["reason"].strip() or not (c.get("out") or c.get("in")):
            raise ValueError("Use strictly increasing UTC dates and a reason")
        stamp=t
        if c.get("out"):
            prev=active.pop(check_handle(c["out"]))
            ids.remove(prev["user_id"])
            prev.update(end_at=t,exit_reason=c["reason"])
        if c.get("in"):
            if c.get("out") and prev["stratum"]!=c["stratum"]: raise ValueError("Different strata")
            if sum(x["stratum"]==c["stratum"] for x in active.values())>=10: raise ValueError("Full stratum")
            enter(c["in"],c["user_id"],t,c["reason"],c["stratum"],"external")
    return active,periods

def compute(root=HERE):
    folder=root/"inputs"
    seeds=read(folder/"seeds.json")
    reviews=read(folder/"reviews.json")
    orgs=read(folder/"bio_affiliations.json")
    active,periods=membership(read(folder/"baseline.json"),read(folder/"changes.json"))
    log=read_log(folder/"profiles.jsonl")
    history=collections.defaultdict(list)
    uid_owners=collections.defaultdict(set)
    for r in sorted(log,key=lambda x:utc(x["observed_at"])):
        h=check_handle(r["requested"])
        if r["status"]=="ok":
            if not r["user_id"].isdigit() or check_handle(r["handle"])!=h: raise ValueError(h)
            uid_owners[r["user_id"]].add(h)
        history[h].append(r)
    data={}
    for p in seeds:
        h=check_handle(p["handle"])
        if h in data: raise ValueError("Duplicate seed "+h)
        events=history[h]
        attempts=[z for z in events if z["status"]=="ok"]
        x=attempts[-1] if attempts else {}
        last=events[-1] if events else {}
        uid=x.get("user_id")
        bio=x.get("bio","")
        name=x.get("name","")
        digest=fingerprint(bio)
        panel=active.get(h,{})
        rev=reviews.get(h,{})
        meta=rev or orgs.get(h,{})
        state="needs_review"
        if not uid: state="unavailable"
        elif (len(uid_owners[uid])>1 or len({v["user_id"] for v in attempts})>1
              or any(k and k!=uid for k in [panel.get("user_id"),meta.get("user_id")])):
            state="identity_conflict"
        elif last["status"]!="ok": state="refresh_failed"
        elif x.get("protected") is not False: state="protected_or_unknown"
        elif not bio.strip(): state="empty_bio"
        elif meta and (meta["bio_sha256"]!=digest or rev and rev["name_on_x"]!=name):
            state="profile_changed"
        elif rev:
            if not (rev["contribution"].strip() and rev["evidence"] and rev["expertise"]
                    and rev["track"] in LABELS and rev["track"]!="other"): raise ValueError(h)
            state="approved"
        eligible=state=="approved"
        current=state in ("approved","needs_review")
        org=meta.get("affiliation") if current else None
        if not eligible: rev={}
        urls=list(dict.fromkeys(p.get("source_urls",[])+rev.get("evidence",[])))
        if any(not u.startswith(("https://","http://")) for u in urls): raise ValueError(h)
        data[h]=dict(**{k:p.get(k) for k in ("name","handle","listed_affiliation","listed_role","profile_url","identity_evidence")},
            id="xid_"+uid if uid else "pending_"+h, user_id=uid,x_name=name,x_url="https://x.com/"+h,
            bio=bio,bio_sha256=digest,protected=x.get("protected"),profile_source=x.get("url"),
            observed_at=x.get("observed_at"),attempted_at=last.get("observed_at"),source_urls=urls,
            affiliation=org,affiliation_source="x_bio" if org else None,
            expertise=rev.get("expertise",[]),expertise_source=rev.get("expertise_source"),
            expertise_hints=[k for k,v in RULES.items() if re.search(v,bio,re.I)] if current else [],
            focus=rev.get("contribution"),verification_url=(rev.get("evidence") or [None])[0],
            reviewed_on=rev.get("reviewed_on"),track=rev.get("track","other"),
            status=state,cohort="panel" if panel else "reserve" if eligible else "pool",
            split=panel.get("split"),stratum=panel.get("stratum"),member_since=panel.get("start_at"),
            collectable=bool(panel and eligible),activity_status="not_checked")
    if set(active)-data.keys(): raise ValueError("Missing panel member")
    for p in periods:
        h=p["handle"]
        if h not in data: raise ValueError("Missing historical seed "+h)
        if p["start_at"]!=START and p["end_at"] is None and not any(
              z.get("user_id")==p["user_id"] and utc(z["observed_at"])<=p["start_at"] for z in history[h]):
            raise ValueError("No profile at entry "+h)
    order={"panel":0,"reserve":1,"pool":2}
    return sorted(data.values(),key=lambda r:(order[r["cohort"]],r["track"],r["name"].casefold())),periods,log

def select(track=None,priority=None,linked_only=False,query="",limit=None,cohort=None,split=None,root=HERE):
    rows=read(root/"candidates.json")
    result=[]
    for r in rows:
        if cohort and r["cohort"]!=cohort or track and r["track"]!=track or split and split!=r["split"]: continue
        if priority and {"panel":"A","reserve":"B","pool":"C"}[r["cohort"]]!=priority: continue
        if linked_only and not r["profile_url"]: continue
        if query.strip().lstrip("@").casefold() in json.dumps(r,ensure_ascii=False).casefold(): result.append(r)
    return result[:limit]

def roster(rows):
    if any(not r["collectable"] for r in rows): raise ValueError("Roster contains a non-active or held account")
    return [dict(id=r["id"],handle=r["handle"],institution=r["affiliation"],verification_url=r["x_url"],
                 inclusion_reason=r["name"]+" · "+r["focus"]) for r in rows]

def db_write(path,rows,periods,log):
    with path.open("xb"): pass
    db=sqlite3.connect(path)
    try:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE candidates(handle TEXT COLLATE NOCASE PRIMARY KEY, user_id TEXT, name TEXT, x_name TEXT,
          bio TEXT, affiliation TEXT, listed_affiliation TEXT, track TEXT, status TEXT, cohort TEXT, split TEXT,
          collectable INTEGER, observed_at TEXT, record_json TEXT NOT NULL);
        CREATE TABLE candidate_sources(handle TEXT COLLATE NOCASE REFERENCES candidates, url TEXT, PRIMARY KEY(handle,url));
        CREATE TABLE profile_observations(requested TEXT COLLATE NOCASE, observed_at TEXT, status TEXT, user_id TEXT,
          url TEXT, http_status INTEGER, payload TEXT);
        CREATE TABLE expertise(handle TEXT COLLATE NOCASE REFERENCES candidates, tag TEXT, source TEXT, PRIMARY KEY(handle,tag));
        CREATE TABLE memberships(handle TEXT COLLATE NOCASE REFERENCES candidates, user_id TEXT, start_at TEXT, end_at TEXT,
          enter_reason TEXT, exit_reason TEXT, stratum TEXT, split TEXT, PRIMARY KEY(handle,start_at));
        CREATE VIEW panel AS SELECT * FROM candidates WHERE cohort='panel';
        CREATE VIEW ready AS SELECT * FROM panel WHERE collectable=1;
        CREATE INDEX profiles_by_time ON profile_observations(requested,observed_at);
        """)
        def insert(table,keys,row,extra=()):
            values=tuple(row.get(k) for k in keys.split())+extra
            db.execute("INSERT INTO "+table+" VALUES ("+",".join("?" for _ in values)+")",values)
        with db:
            for r in rows:
                insert("candidates","handle user_id name x_name bio affiliation listed_affiliation track status cohort split collectable observed_at",r,(dump(r),))
                for url in r["source_urls"]: db.execute("INSERT INTO candidate_sources VALUES(?,?)",(r["handle"],url))
                for tag in r["expertise"]: db.execute("INSERT INTO expertise VALUES(?,?,?)",(r["handle"],tag,r["expertise_source"]))
            for p in periods: insert("memberships","handle user_id start_at end_at enter_reason exit_reason stratum split",p)
            for r in log: insert("profile_observations","requested observed_at status user_id url http_status",r,(dump(r),))
        if db.execute("pragma integrity_check").fetchone()[0]!="ok": raise ValueError("SQLite integrity")
    finally: db.close()

def build(root=HERE):
    rows,periods,log=compute(root)
    panel=[r for r in rows if r["cohort"]=="panel"]
    ready=[r for r in panel if r["collectable"]]
    queue=[r for r in rows if r["status"]!="approved"]
    with tempfile.TemporaryDirectory(dir=root) as d:
        tmp=Path(d)
        for name,obj in [("candidates",rows),("panel",panel),("roster",roster(ready)),
                         ("panel_handles",[r["handle"] for r in ready]),("review_queue",queue)]:
            (tmp/(name+".json")).write_text(dump(obj),encoding="utf8")
        db_write(tmp/"candidates.sqlite",rows,periods,log)
        page=(root/"template.html").read_text(encoding="utf8").replace("DATA_HERE",json.dumps(rows,ensure_ascii=False).replace("<",r"\u003c"))
        (tmp/"index.html").write_text(page,encoding="utf8")
        # Retain the exact historical panel, including the evidence seen at that build.
        archive=root/"versions"
        archive.mkdir(exist_ok=True)
        content=(tmp/"panel.json").read_bytes()
        version=hashlib.sha256(content).hexdigest()[:16]
        frozen=archive/(version+".json")
        if not frozen.exists():
            with frozen.open("xb") as f: f.write(content)
        elif frozen.read_bytes()!=content: raise ValueError("Archive mismatch")
        (tmp/"version.txt").write_text(version+"\n",encoding="utf8")
        for path in tmp.iterdir(): os.replace(path,root/path.name)
    print("candidates",len(rows),"panel",len(panel),"ready",len(ready),"review",len(queue))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build",action="store_true")
    ap.add_argument("--cohort",choices=["panel","reserve","pool"])
    ap.add_argument("--priority",choices=list("ABC"),help="compatibility alias for panel/reserve/pool")
    ap.add_argument("--track",choices=LABELS)
    ap.add_argument("--split",choices=["development","validation","test","external"])
    ap.add_argument("--linked-only",action="store_true")
    ap.add_argument("--query",default="")
    ap.add_argument("--format",choices=["json","handles","roster","ids"],default="json")
    ap.add_argument("--limit",type=int)
    ap.add_argument("--sqlite",type=Path,help="Export matching rows to a new SQLite file")
    opts=ap.parse_args()
    if opts.build: return build()
    if opts.limit is not None and opts.limit<=0: ap.error("Positive limit required")
    rows=select(opts.track,opts.priority,opts.linked_only,opts.query,opts.limit,opts.cohort,opts.split)
    if opts.sqlite:
        ids={p["handle"].lower() for p in rows}
        raw,periods,log=compute()
        if raw!=read(HERE/"candidates.json"): ap.error("Rebuild the registry first")
        db_write(opts.sqlite,rows,[p for p in periods if p["handle"] in ids],[r for r in log if r["requested"] in ids])
        return
    if opts.format=="roster": rows=roster(rows)
    elif opts.format=="ids": rows=[r["user_id"] for r in rows if r["user_id"]]
    elif opts.format=="handles": rows=[r["handle"] for r in rows]
    print(dump(rows))

if __name__=="__main__": main()
