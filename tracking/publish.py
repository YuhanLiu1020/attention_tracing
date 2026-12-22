"""Combine source events, never cohort-level percentages, before running daily SQL."""
from pathlib import Path
from contextlib import closing, ExitStack
from datetime import date, timedelta
import json
import sqlite3
from tempfile import TemporaryDirectory

from analysis import daily, monitor, watch
from collection.ingest import ingest
from scale160.quality import audit
from storage.db import connect
from . import checkpoint, pit
from .source import ROOT, DATA, OUT, START, STOP, LIVE, BASELINE, people, profile, read_json, timeline


def previous(day):
    return (date.fromisoformat(day)-timedelta(days=1)).isoformat()


def load_events(db, name, end, posts):
    path = ROOT/"data/attribution"/name/"v4"
    if not (path/"state.json").exists():
        raise ValueError("Missing V4 checkpoint: "+name)
    with closing(sqlite3.connect(":memory:")) as source:
        daily.configure(source,"published",START,daily.Rule())
        daily.import_v4(source,path,path/"raw.sqlite",end)
        for r in source.execute("SELECT * FROM attributions ORDER BY posted_at,event_id"):
            p=posts[r["tweet_id"]]
            if (r["researcher_id"]!=p["researcher_id"] or r["posted_at"]!=p["created_at"]
                    or r["url"]!=p["url"] or r["evidence_quote"] not in p["author_text"]):
                raise ValueError("Evidence mismatch: "+r["event_id"])
            daily.put(db,tuple(r[k] for k in r.keys() if k!="action_score"))
    for file in sorted((path/"batches").glob("*.json")):
        if db.execute("SELECT 1 FROM judgments WHERE deployment=? AND batch=? LIMIT 1",
                      (name,file.stem)).fetchone():
            continue
        for i,r in enumerate(read_json(file)["audit"]):
            db.execute("INSERT INTO judgments VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (name,file.stem,i,r.get("tweet_id"),r.get("kind"),r.get("role"),
                        r.get("verdict"),r.get("action"),r.get("canonical"),json.dumps(r,ensure_ascii=False)))


def populate(db,posts,deployments,end):
    roster=people()
    db.executescript("""
      CREATE TABLE judgments(deployment TEXT, batch TEXT, idx INTEGER, tweet_id TEXT,kind TEXT,
        role TEXT,verdict TEXT,action TEXT,canonical TEXT,detail TEXT,PRIMARY KEY(deployment,batch,idx));
      CREATE INDEX judgment_origin ON judgments(tweet_id);
      CREATE TABLE sample(researcher_id TEXT PRIMARY KEY REFERENCES researchers(id),stratum TEXT,
        review_state TEXT, history_outcome TEXT);
      CREATE TABLE watch_log(target_date TEXT,topic_id TEXT,status TEXT,reason TEXT,
        PRIMARY KEY(target_date,topic_id));
    """)
    if BASELINE.exists():
        db.execute("ATTACH DATABASE ? AS origin",(BASELINE.as_uri()+"?mode=ro",))
        with db:
            for table in ("researchers","sample"):
                db.execute(f"INSERT INTO {table} SELECT * FROM origin.{table}")
            db.execute("""INSERT INTO judgments SELECT * FROM origin.judgments
                WHERE coalesce(substr(json_extract(detail,'$.available_at'),1,10),'')<=?""",(end,))
            columns=",".join(r["name"] for r in db.execute("PRAGMA table_info(attributions)"))
            db.execute(f"""INSERT INTO attributions({columns}) SELECT {columns} FROM origin.attributions
                          WHERE post_date<=? AND substr(available_at,1,10)<=?""",(end,end))
            coverage={r[0].removeprefix("xid_"):r[1] for r in db.execute("SELECT researcher_id,history_outcome FROM sample")}
            if set(coverage)!={p["user_id"] for p in roster}:
                raise ValueError("Unexpected baseline roster")
        db.execute("DETACH DATABASE origin")
    else:
        coverage = {p["user_id"]:p["outcome"] for p in read_json(ROOT/"outputs/scale160/coverage.json")}
        with db:
            for p in roster:
                db.execute("INSERT INTO researchers VALUES (?,?,?,?,?)",
                           (p["id"],p["handle"],p["affiliation"],p["x_url"],p["bio"]))
                db.execute("INSERT INTO sample VALUES (?,?,?,?)",
                           (p["id"],p["experiment_track"],p["status"],coverage[p["user_id"]]))
    ingest(db,list(posts.values()),"full")
    with db:
        for name in deployments:
            load_events(db,name,end,posts)
    conflict=db.execute("SELECT topic_id FROM attributions GROUP BY topic_id HAVING count(distinct topic)>1").fetchone()
    if conflict:
        raise ValueError("Topic identity collision: "+conflict[0])
    return coverage


def calculate(db,posts,end,gate,mode,*,resume=False):
    if resume:
        if mode!="simulation" and daily.advance(db,end)!=1:
            raise ValueError("Expected a single new daily run")
        checkpoint.append_audit(db,posts,end,gate)
        group=checkpoint.dashboard_rows(db)
    else:
        daily.advance(db,end)
        group=monitor.payload(db,START,end,"全量",len(people()),gate)
        audit(db,posts,group,gate)
        with db:
            db.executemany("INSERT INTO watch_log VALUES(:target_date,:topic_id,:status,:reason)",group["watch"])
    if list(db.execute("PRAGMA foreign_key_check")):
        raise ValueError("Broken reference")
    decisions={(r["target_date"],r["topic_id"]):r for r in group["watch"]}
    strong={(r["target_date"],r["topic_id"]):dict(r) for r in db.execute("SELECT * FROM signals_log")}
    votes={}
    for r in db.execute("""SELECT v.target_date,v.event_id,a.topic_id,e.score,e.total_score
        FROM attention_votes_daily v JOIN attributions a USING(event_id)
        JOIN attention_edges_daily e ON v.target_date=e.target_date AND v.period=e.period
         AND a.topic_id=e.topic_id AND a.researcher_id=e.researcher_id WHERE v.period='current'"""):
        votes[r["target_date"],r["event_id"]]=[r["score"],r["total_score"]]
    points=[]
    for p in group["points"]:
        d=p["target_date"]
        k=d,p["topic_id"]
        s=strong.get(k,{})
        w=decisions.get(k,{})
        refs=[[eid,change,*votes[d,eid]] for eid,change in p.get("refs",[])]
        points.append(dict(d=d,t=p["topic"],p=p["mean_share"],h=p["baseline_share"],x=p["momentum"],
            a=p["breadth"],r=p["strong_ratio"],st=p["baseline_state"],q=p["quality"],
            c=p["conversations"],days=p["active_days"],low=p["low_sample"],refs=refs,
            w=w.get("status"),s=s.get("status"),previous=s.get("previous_alert") or w.get("previous_watch")))
    return dict(days=group["days"],points=points,watch=sum(r["status"]=="emitted" for r in group["watch"]),
                strong=len(group["alerts"]),mode=mode)


def bootstrap(history):
    if BASELINE.exists():
        return
    deployments=[f"{START}_{START}_scale160{arm}" for arm in "AB"]
    with TemporaryDirectory(dir=DATA) as temp:
        path=Path(temp)/"baseline.sqlite"
        with closing(connect(path)) as db:
            daily.configure(db,"published",START,daily.Rule())
            populate(db,history,deployments,previous(STOP))
        timeline.write_json(DATA/"members.json",[{k:v for k,v in p.items() if k!="arm"} for p in people()])
        path.replace(BASELINE)


def assemble(history,until,preview=None):
    posts=dict(history)
    deployments=[]
    day=STOP
    latest=None
    while day<until:
        latest=read_json(DATA/"daily"/day/"batch.json")
        if latest["preview"] or latest["day"]!=day:
            raise ValueError("Invalid daily input")
        for p in latest["posts"]:
            if p["created_at"][:10]!=day or p["tweet_id"] in posts:
                raise ValueError("Invalid incremental post")
            posts[p["tweet_id"]]=p
        day=(date.fromisoformat(day)+timedelta(days=1)).isoformat()
    if latest:
        deployments.append(LIVE)
    if preview:
        if preview["day"]!=until or not preview["preview"]:
            raise ValueError("Preview must follow the last closed day")
        for p in preview["posts"]:
            if p["created_at"][:10]!=until or p["tweet_id"] in posts:
                raise ValueError("Invalid preview post")
            posts[p["tweet_id"]]=p
        deployments.append(profile(until))
    return posts,deployments,preview or latest


def evidence(db):
    return [dict(r) for r in db.execute("""SELECT event_id,tweet_id,topic,term,action,action_score,
        evidence_quote,known_at,available_at,conversation_id FROM attributions ORDER BY posted_at,event_id""")]


def scoring_db(stack, file, mode, rule, width):
    db = stack.enter_context(closing(sqlite3.connect(file,uri=True)))
    daily.configure(db,mode,START,rule,current_days=width)
    db.execute("CREATE TABLE IF NOT EXISTS watch_log(target_date TEXT,topic_id TEXT,status TEXT,reason TEXT,PRIMARY KEY(target_date,topic_id))")
    return db


def append_inputs(db, posts, batch, deployments, replay):
    day=batch["day"]
    ingest(db,batch["posts"],"daily_replay" if replay else "daily")
    if replay:
        db.execute("ATTACH DATABASE ? AS origin",((DATA/"settled/3d.sqlite").as_uri()+"?mode=ro",))
        with db:
            db.execute("""INSERT INTO judgments SELECT * FROM origin.judgments
                WHERE substr(json_extract(detail,'$.available_at'),1,10)=?""",(day,))
            fields=",".join(r["name"] for r in db.execute("PRAGMA table_info(attributions)"))
            db.execute(f"""INSERT INTO attributions({fields}) SELECT {fields} FROM origin.attributions
                WHERE substr(available_at,1,10)=?""",(day,))
        db.execute("DETACH DATABASE origin")
    else:
        with db:
            for name in deployments:
                load_events(db,name,day,posts)
    return {r[0].removeprefix("xid_"):r[1] for r in db.execute("SELECT researcher_id,history_outcome FROM sample")}


def publish(history,until,preview=None,*,replay=None,resume=False,front=True):
    posts,deployments,batch=assemble(history,until,preview)
    end=until if preview else previous(until)
    if replay:
        batch=replay
        posts.update({p["tweet_id"]:p for p in batch["posts"]})
    if resume and (not batch or batch["day"]!=end):
        raise ValueError("Missing matching day for incremental publication")
    root=DATA/("demo" if replay else "provisional" if preview else "settled")
    root.mkdir(parents=True,exist_ok=True)
    OUT.mkdir(parents=True,exist_ok=True)
    output=OUT/("demo" if replay else "preview" if preview else "settled")
    output.mkdir(exist_ok=True)
    rule=daily.Rule(**read_json(ROOT/"config/attention_rule.json"))
    gate=watch.Watch(**read_json(ROOT/"tracking/watch.json"))
    series={}
    with TemporaryDirectory(dir=root) as temp:
        path=Path(temp)
        if resume:
            checkpoint.seed(path,end,bool(replay))
            before=checkpoint.before_day(path,end,gate)
        # Enable SQLite URI parsing explicitly for read-only ATTACH on all builds.
        if not resume:
            connect(path/"3d.sqlite").close()
        with closing(sqlite3.connect(path/"3d.sqlite",uri=True)) as db:
            daily.configure(db,"published",START,rule)
            coverage=(append_inputs(db,posts,batch,deployments,replay) if resume
                      else populate(db,posts,deployments,end))
            raw=evidence(db)
            with ExitStack() as stack:
                sims={f"pit{w}":scoring_db(stack,path/f"pit{w}d.sqlite","published",rule,w) for w in (3,7)}
                begin=end if resume else START
                pit.replay(sims.values(),pit.candidates(db,end,begin),posts,begin,end,resume=resume)
                sim_raw=evidence(sims["pit3"])
                for key, sim in sims.items():
                    series[key]=calculate(sim,posts,end,gate,"simulation",resume=resume)
            facts=[tuple(r[k] for k in r.keys() if k!="action_score")
                   for r in db.execute("SELECT * FROM attributions WHERE available_at>=? ORDER BY event_id",
                                       (end if resume else START,))]
            series["3"]=calculate(db,posts,end,gate,"published",resume=resume)
        for label,mode,width in [("7","published",7),("observed","observed",3)]:
            filename="observed.sqlite" if mode=="observed" else "7d.sqlite"
            with ExitStack() as stack:
                db=scoring_db(stack,path/filename,mode,rule,width)
                with db:
                    db.executemany("INSERT INTO attributions VALUES ("+",".join(["?"]*22)+")",facts)
                series[label]=calculate(db,posts,end,gate,mode,resume=resume)
        selected=[dict(handle=p["handle"],name=p["name"],track=p["experiment_track"],
                       status=p["status"],coverage=coverage[p["user_id"]]) for p in people()]
        entries=[dict(id=p["tweet_id"],u=p["handle"],d=p["created_at"],text=p["author_text"],kind=p["post_type"])
                 for p in sorted(posts.values(),key=lambda p:(p["created_at"],p["tweet_id"]),reverse=True)]
        authors={p["u"] for p in entries}
        print(end,len(posts),"posts",len(sim_raw),"simulation events",len(raw),"batch events",flush=True)
        summary=dict(day=end,preview=bool(preview),watch_gate=vars(gate),members=len(selected),posting=len(authors),
                     contributing=len({posts[r["tweet_id"]]["user_id"] for r in raw}),
                     posts=len(posts),events=len(raw),topics=len({r["topic"] for r in raw}),
                     signals={k:[v["watch"],v["strong"]] for k,v in series.items()})
        summary["simulation"]=dict(events=len(sim_raw),topics=len({r["topic"] for r in sim_raw}),
            contributing=len({posts[r["tweet_id"]]["user_id"] for r in sim_raw}))
        if batch:
            ids={p["tweet_id"] for p in batch["posts"]}
            summary["simulation"]["batch_events"]=sum(r["available_at"][:10]==batch["day"] for r in sim_raw)
            summary.update(batch_posts=len(ids),batch_authors=len({p["user_id"] for p in batch["posts"]}),
                batch_events=sum(r["available_at"][:10]==batch["day"] for r in raw),observed=batch["observed"],
                pages=sum(s["pages"] for s in batch["states"]),outcomes=batch["outcomes"])
        if replay:
            summary.update(replay=True,pending=replay["pending"])
        payload=dict(summary=summary,people=selected,posts=entries,series=series,
                     pitFacts={r["event_id"]:r for r in sim_raw},
                     facts={r["event_id"]:r for r in raw},rule=vars(rule),gate=vars(gate))
        content=json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
        page=(ROOT/"tracking/dashboard.html").read_text().replace("FULL_DATA",content).encode()
        if not replay:
            for file in path.glob("*.sqlite"):
                file.replace(root/file.name)
    timeline.atomic(output/"index.html",page)
    timeline.write_json(output/"summary.json",summary)
    if front:
        timeline.atomic(OUT/"index.html",page)
        timeline.atomic(ROOT/"dashboard.html",page)
    return (before,summary) if resume else summary

