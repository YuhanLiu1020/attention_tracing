"""Run from the project root with python3 -m collection.history."""
import argparse
from collections import Counter
import csv
from datetime import datetime, date, timedelta, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import re

from collection import timeline as api
from collection.ingest import ingest
from storage.db import ROOT, connect, read_json

def window(days,until=None):
    end=date.fromisoformat(until) if until else datetime.now(timezone.utc).date()
    if not 1<=days<=3660 or end>datetime.now(timezone.utc).date():
        raise ValueError("Use 1–3660 days ending no later than today's UTC midnight")
    return (end-timedelta(days=days)).isoformat()+"T00:00:00Z",end.isoformat()+"T00:00:00Z"

def panel_snapshot(path,folder,start,end):
    manifest=folder/"manifest.json"
    if manifest.exists():
        m=read_json(manifest)
        if (m["start"],m["end"])!=(start,end): raise ValueError("Window mismatch")
        return m
    raw=path.read_bytes()
    people=[]
    for p in json.loads(raw):
        if p.get("cohort")!="panel": continue
        uid=p["user_id"]
        if not isinstance(uid,str) or not uid.isdigit() or p["id"]!="xid_"+uid:
            raise ValueError("Expected stable X numeric ID")
        if not re.fullmatch(r"\w{1,15}",p["handle"],re.ASCII): raise ValueError("Bad handle")
        people.append({k:p[k] for k in ("id","user_id","handle","name","split","stratum","affiliation","collectable","focus","x_url")})
    if not people or len({p["id"] for p in people})!=len(people) or len({p["handle"].lower() for p in people})!=len(people):
        raise ValueError("Empty panel or duplicate identities")
    m=dict(start=start,end=end,panel_version=sha256(raw).hexdigest()[:16],people=people)
    api.write_json(manifest,m)
    return m

def canonical(p,person,observed,start,end):
    uid=person["user_id"]
    if p.get("reposted_by") or not api.own(p,uid): return None
    created=api.published(p)
    if not start<=created<end: return None
    tid=str(p["id"])
    if not tid.isdigit() or created>observed: raise ValueError("Invalid ID or publication date")
    if not isinstance(p.get("text"),str): raise ValueError("Unavailable text")
    quote=p.get("quote") or {}
    reply=p.get("replying_to") or {}
    kind="reply" if reply else "quote" if quote else "original"
    article=p.get("article") or {}
    article_id=article.get("id")
    media=p.get("media") or {}
    return dict(tweet_id=tid,researcher_id=person["id"],user_id=uid,handle=person["handle"],
                created_at=created,collected_at=observed,author_text=p["text"],
                url="https://x.com/"+person["handle"]+"/status/"+tid,
                post_type=kind,reply_to_id=str(reply["status"]) if reply.get("status") else None,
                reply_to_url=reply.get("url"),quoted_id=str(quote["id"]) if quote.get("id") else None,
                quoted_url=quote.get("url"),lang=p.get("lang"),has_media=bool(media),
                is_note_tweet=bool(p.get("is_note_tweet")),article_id=str(article_id) if article_id else None,
                article_title=article.get("title"),article_preview=article.get("preview_text"),
                source="fxtwitter/v2",split=person["split"])

def extract(folder,p,state,start,end):
    unique={}
    counts=Counter()
    errors=[]
    for i in range(state["pages"]):
        page=api.read_page(folder/p["user_id"]/f"{i:05}.json.gz")
        for raw in page["response"]["results"]:
            if raw.get("reposted_by"):
                counts["repost_rows"]+=1
                continue
            if not api.own(raw,p["user_id"]):
                counts["other_author_rows"]+=1
                continue
            try:
                post=canonical(raw,p,page["collected_at"],start,end)
                if post is None:
                    counts["outside_window"]+=1
                    continue
                tid=post["tweet_id"]
                if tid in unique:
                    first=unique[tid]
                    if (first["author_text"],first["created_at"])!=(post["author_text"],post["created_at"]):
                        raise ValueError("Conflicting record")
                    counts["duplicates"]+=1
                    continue
                post["raw_page"]=str(folder.name)+"/"+p["user_id"]+f"/{i:05}.json.gz"
                unique[tid]=post
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
                errors.append(dict(handle=p["handle"],page=i,tweet_id=raw.get("id"),error=str(exc)))
    return list(unique.values()),counts,errors

def load(db,folder,m,states,outdir):
    db.executescript((ROOT/"sql/history.sql").read_text())
    wid=folder.name
    people={p["user_id"]:p for p in m["people"]}
    start,end=m["start"],m["end"]
    version=m["panel_version"]
    with db:
        old=db.execute("SELECT panel_version FROM history_runs WHERE window_id=?",(wid,)).fetchone()
        if old and old[0]!=version: raise ValueError("Different panel, use a new --batch")
        db.execute("INSERT INTO history_runs VALUES (?,?,?,?,?) ON CONFLICT(window_id) DO UPDATE SET imported_at=excluded.imported_at",
                   (wid,start,end,version,api.stamp()))
        for p in people.values():
            db.execute("INSERT OR IGNORE INTO researchers VALUES (?,?,?,?,?)",
                       (p["id"],p["handle"],p["affiliation"],p["x_url"],p["name"]+" · "+(p["focus"] or "")))
            stored=db.execute("SELECT handle FROM researchers WHERE id=?",(p["id"],)).fetchone()
            if not stored or stored[0].lower()!=p["handle"].lower(): raise ValueError("Check handle mapping "+p["handle"])
    stats=Counter(new=0)
    errors=[]
    coverage=[]
    for s in states:
        person=people[s["user_id"]]
        posts,counts,problems=extract(folder,person,s,start,end)
        errors.extend(problems)
        stats.update(counts)
        valid=[]
        for post in posts:
            row=db.execute("SELECT researcher_id,created_at,author_text FROM tweets WHERE id=?",(post["tweet_id"],)).fetchone()
            if row and tuple(row)!=(post["researcher_id"],post["created_at"],post["author_text"]):
                errors.append(dict(handle=s["handle"],tweet_id=post["tweet_id"],error="Conflicting stored record"))
                problems.append(post["tweet_id"])
            else: valid.append(post)
        if problems: s["outcome"]="needs_review"
        if valid: stats["new"]+=ingest(db,valid,"fxtwitter:"+wid)["new"]
        with db:
            db.executemany("INSERT OR IGNORE INTO history_posts VALUES (?,?)",[(wid,r["tweet_id"]) for r in valid])
            row=db.execute("""SELECT count(*),min(created_at),max(created_at) FROM historical_posts
                             WHERE window_id=? AND researcher_id=?""",(wid,person["id"])).fetchone()
            db.execute("INSERT OR REPLACE INTO history_coverage VALUES (?,?,?,?,?,?,?)",
                       (wid,person["id"],s["outcome"],s["pages"],s["earliest"],row[0],s.get("error")))
        coverage.append({**s,"split":person["split"],"posts":row[0],"oldest_post":row[1],"latest_post":row[2],
                         "error":s.get("error","")})
    posts=[]
    for row in db.execute("""SELECT t.* FROM history_posts w JOIN tweets t ON w.tweet_id=t.id
                             WHERE w.window_id=? ORDER BY t.created_at,t.id""",(wid,)):
        post=json.loads(row["raw_json"])
        post.update(created_at=row["created_at"],collected_at=row["collected_at"])
        post["split"]=people[row["researcher_id"].removeprefix("xid_")]["split"]
        posts.append(post)
    daily=Counter(x["created_at"][:10] for x in posts)
    days=(date.fromisoformat(end[:10])-date.fromisoformat(start[:10])).days
    calendar=[(date.fromisoformat(start[:10])+timedelta(days=i)).isoformat() for i in range(days)]
    summary=dict(window_id=wid,start_utc=start,end_exclusive_utc=end,panel_version=version,
        members=len(people),authors_with_posts=sum(1 for r in coverage if r["posts"]),
        pages=sum(r["pages"] for r in coverage),outcomes=dict(Counter(r["outcome"] for r in coverage)),
        unique_posts=len(posts),post_types=dict(Counter(x.get("post_type","unknown") for x in posts)),
        days_with_posts=len(daily),errors=len(errors),**stats)
    api.write_json(outdir/"summary.json",summary)
    api.write_json(outdir/"posts.json",posts)
    api.write_json(outdir/"issues.json",errors)
    for filename,rows in [("coverage",coverage),("daily",[dict(published_day=d,observed_posts=daily[d]) for d in calendar])]:
        buf=io.StringIO()
        writer=csv.DictWriter(buf,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        api.atomic(outdir/(filename+".csv"),buf.getvalue().encode("utf-8-sig"))
    template=(ROOT/"collection/history.html").read_text(encoding="utf8")
    payload=json.dumps(dict(summary=summary,days=calendar,coverage=coverage,posts=posts),
                       ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    api.atomic(outdir/"index.html",template.replace("HISTORY_DATA",payload).encode())
    print(json.dumps(summary,ensure_ascii=False))
    return summary

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days",type=int,default=90)
    parser.add_argument("--until",help="exclusive UTC date YYYY-MM-DD")
    parser.add_argument("--batch",help="new cache label for a fresh capture of the same window")
    parser.add_argument("--workers",type=int,choices=range(1,9),default=5)
    parser.add_argument("--max-pages",type=int,default=200)
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--panel",type=Path,default=ROOT/"researchers/panel.json")
    parser.add_argument("--db",type=Path,default=ROOT/"data/attention.sqlite")
    args=parser.parse_args(argv)
    if args.max_pages<1 or (args.batch is not None and not re.fullmatch("[A-Za-z0-9_-]{1,40}",args.batch)):
        parser.error("Invalid page limit or batch name")
    start,end=window(args.days,args.until)
    wid=start[:10]+"_"+end[:10]+("_"+args.batch if args.batch else "")
    folder=ROOT/"data/timelines"/wid
    if args.offline and not folder.is_dir(): parser.error("Missing offline cache")
    m=panel_snapshot(args.panel,folder,start,end)
    live={p["id"]:p for p in read_json(args.panel)}
    def allowed(p):
        current=live.get(p["id"],{})
        return args.offline or (current.get("collectable") and current.get("handle","").lower()==p["handle"].lower())
    ready=[p for p in m["people"] if p["collectable"] and allowed(p)]
    states=api.run(folder,ready,start,args.max_pages,args.workers,args.offline)
    states.extend(dict(handle=p["handle"],user_id=p["user_id"],pages=0,outcome="held",earliest=None)
                  for p in m["people"] if p not in ready)
    db=connect(args.db)
    try:
        summary=load(db,folder,m,states,ROOT/"outputs/history"/wid)
    finally:
        db.close()
    if set(summary["outcomes"])-{"crossed_start","timeline_end"} or summary["errors"]:
        raise SystemExit(2)
    return ROOT/"outputs/history"/wid/"posts.json"

if __name__=="__main__":
    main()
