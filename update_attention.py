#!/usr/bin/env python3
"""Collect public posts, attribute evidence and publish daily attention trends."""
import argparse
from datetime import date
import fcntl
import math
import sys
from collections import Counter

from tracking.source import (DATA, OUT, ROOT, STOP, LIVE, attribute, capture,
                             current_day, frozen, read_json, timeline)
from tracking.publish import assemble, bootstrap, previous, publish
from tracking.source import COMPLETE, people


def next_day():
    state=ROOT/"data/attribution"/LIVE/"v4/state.json"
    return read_json(state)["until"] if state.exists() else STOP


def verified_day(history, batch, day):
    states = batch["states"]
    roster = {p["user_id"]:p["id"] for p in people()}
    if (batch["day"] != day or batch["preview"] or day >= current_day()
            or len(states) != len(roster) or {s["user_id"] for s in states} != set(roster)
            or any(s["outcome"] not in COMPLETE or s["pages"] < 1 for s in states)
            or Counter(s["outcome"] for s in states) != batch["outcomes"]):
        raise ValueError("Expected complete daily coverage for the full panel")
    incoming = {}
    for p in batch["posts"]:
        tid = p["tweet_id"]
        if (tid in incoming or p["created_at"][:10] != day
                or roster.get(p["user_id"]) != p["researcher_id"]):
            raise ValueError("Invalid daily post: "+tid)
        if tid in history and any(history[tid].get(k) != p.get(k) for k in
                ("researcher_id","created_at","author_text","url","quoted_id","reply_to_id")):
            raise ValueError("Changed evidence cannot reuse cached judgments: "+tid)
        incoming[tid] = p
    if any(p["created_at"][:10]==day and tid not in incoming for tid,p in history.items()):
        raise ValueError("Missing posts in the archived daily replay")
    return incoming


def demo(history, cursor):
    day = previous(cursor)
    batch = read_json(DATA/"daily"/day/"batch.json")
    committed,_,_=assemble(history,cursor)
    incoming = verified_day(committed,batch,day)
    # Replay only validated cached judgments. Never manufacture labels for backfills.
    pending = sorted(incoming.keys()-committed.keys())
    before,after = publish(history,cursor,replay=dict(batch,pending=pending),resume=True,front=cursor==STOP)
    result = dict(mode="completed_day_replay",computed_days=[day],before=before,after=after,
                  reused_posts=len(incoming)-len(pending),pending=pending)
    timeline.write_json(OUT/"demo/update.json",result)
    print(day,after["pages"],"pages",len(incoming),"posts",len(pending),"pending")
    print(OUT/"demo/index.html")
    return result


def run(args):
    history=frozen()
    bootstrap(history)
    cursor=next_day()
    if args.mode=="demo":
        return demo(history,cursor)
    if args.mode=="daily":
        settled=read_json(OUT/"settled/summary.json")
        if settled["day"] != previous(cursor):
            raise ValueError("Attribution and published days differ. Run rebuild before continuing.")
        if settled["watch_gate"] != read_json(ROOT/"tracking/watch.json"):
            raise ValueError("Watch gate changed. Run rebuild before continuing.")
        until=args.until or current_day()
        if until>current_day() or until<cursor:
            raise ValueError("Invalid exclusive end; use a completed UTC day")
        if cursor==until:
            print("No new completed UTC day. Next:",cursor)
            return dict(mode="daily",status="up_to_date",next_day=cursor)
        while cursor<until:
            if not args.online and not (DATA/"daily"/cursor/"batch.json").exists():
                raise SystemExit("Missing local batch. Use daily --online.")
            batch=capture(cursor,False,args.workers)
            verified_day(history,batch,cursor)
            attribute(batch,args)
            if next_day()<=cursor:
                raise RuntimeError("Cursor did not advance")
            cursor=next_day()
            before,after=publish(history,cursor,resume=True)
            result=dict(mode="daily",computed_days=[batch["day"]],before=before,after=after)
            timeline.write_json(OUT/"daily"/batch["day"]/"update.json",result)
            timeline.write_json(OUT/"update.json",result)
        print(OUT/"index.html")
        return result
    if args.mode=="preview" and cursor!=current_day():
        raise SystemExit("Run daily first to settle earlier dates")
    if args.mode=="preview":
        path=DATA/"preview"/cursor/"batch.json"
        if not args.online:
            if not path.exists():
                raise SystemExit("No preview snapshot. Run preview --online.")
            batch=read_json(path)
        else:
            batch=capture(cursor,True,args.workers)
        attribute(batch,args)
        before,after=publish(history,cursor,batch,resume=True)
        timeline.write_json(OUT/"update.json",dict(before=before,after=after))
    else:
        after=publish(history,cursor)
    print(OUT/"index.html")
    return dict(mode=args.mode,after=after)


def main():
    if sys.argv[1:2]==["schedule"]:
        from tracking.scheduler import main as schedule
        return schedule(sys.argv[2:])
    p=argparse.ArgumentParser(description=__doc__,
        epilog="Background daily updates: python3 update_attention.py schedule {start,status,stop}")
    p.add_argument("mode",choices=["rebuild","daily","preview","demo"],nargs="?",default="rebuild")
    p.add_argument("--until",type=lambda s:date.fromisoformat(s).isoformat())
    p.add_argument("--online",action="store_true")
    p.add_argument("--budget",type=float,default=5)
    p.add_argument("--workers",type=int,choices=range(1,9),default=6)
    args=p.parse_args()
    if args.online and args.mode not in ("daily","preview"):
        p.error("Only daily and preview can be online")
    if args.until and args.mode!="daily":
        p.error("--until is exclusive and daily-only")
    if args.budget<0 or not math.isfinite(args.budget):
        p.error("Invalid budget")
    DATA.mkdir(parents=True,exist_ok=True)
    with (DATA/"update.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        started=timeline.stamp()
        record=dict(start=started,mode=args.mode,online=args.online,until=args.until)
        try:
            result=run(args)
            record.update(status=result.get("status","completed"),result=result)
        except (Exception,SystemExit) as exc:
            record.update(status="failed",error=type(exc).__name__)
            raise
        finally:
            record["finish"]=timeline.stamp()
            name=started.replace(":","")+"-"+args.mode+".json"
            timeline.write_json(OUT/"runs"/name,record)


if __name__=="__main__":
    main()

