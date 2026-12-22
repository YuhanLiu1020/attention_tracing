"""Frozen history and single-panel public timeline collection."""
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
import csv
import json
import sqlite3
import os
import shutil

from collection import history, timeline
from storage.db import ROOT, read_json

START, STOP = "2026-09-22", "2026-12-21"
WINDOW = START+"_"+STOP

DATA = ROOT / "data/full"
OUT = ROOT / "outputs/full"
ARCHIVE = ROOT / "data/scale160"
LIVE = "2026-12-21_2026-12-21_full"
BASELINE = DATA/"baseline.sqlite"
COMPLETE = {"timeline_end", "crossed_start"}


def people():
    path = DATA/"members.json"
    roster = read_json(path if path.exists() else ARCHIVE/"roster.json")
    if len(roster)!=160 or len({p["id"] for p in roster})!=160:
        raise ValueError("Unexpected or duplicate panel")
    return roster


def approved():
    roster = people()
    registry = {p["id"]:p for p in read_json(ROOT/"researchers/candidates.json")}
    for p in roster:
        live = registry.get(p["id"])
        fields = ("handle","bio_sha256","user_id","x_name","cohort","status","collectable")
        if (not live or live["protected"] is not False or any(live[k]!=p[k] for k in fields)
                or (live["cohort"]=="panel" and not live["collectable"])):
            raise ValueError("Profile changed. Review "+p["handle"]+" before collection.")
    return [dict(p,cohort="panel",collectable=True,split="full",stratum=p["experiment_track"])
            for p in roster]


def current_day():
    return timeline.stamp()[:10]


def capture(day, preview, workers):
    """Preview fetches only the newest page. Never advance a completed-day cursor here."""
    selected = approved()
    root = DATA/("preview" if preview else "daily")/day
    summary = root/"batch.json"
    if summary.exists():
        return read_json(summary)
    start = day+"T00:00:00Z"
    stop = (date.fromisoformat(day)+timedelta(days=1)).isoformat()+"T00:00:00Z"
    if not preview and day>=current_day():
        raise ValueError("Cannot settle the current UTC day")
    panel = root/"panel.json"
    timeline.write_json(panel,selected)
    manifest = history.panel_snapshot(panel,root,start,stop)
    states = timeline.run(root,manifest["people"],start,1 if preview else 200,workers)
    by_id = {p["user_id"]:p for p in manifest["people"]}
    rows = []
    for state in states:
        items,_,errors = history.extract(root,by_id[state["user_id"]],state,start,stop)
        if errors:
            raise ValueError(errors[0])
        state["posts"]=len(items)
        rows.extend(items)
    outcomes = dict(Counter(s["outcome"] for s in states))
    print(day,"preview" if preview else "daily",outcomes,len(rows),"posts",flush=True)
    if not preview and set(outcomes)-COMPLETE:
        raise SystemExit("Incomplete coverage: retry this date; no daily checkpoint was advanced.")
    if not any(s["pages"] for s in states):
        raise SystemExit("Timeline unavailable")
    rows.sort(key=lambda p:(p["created_at"],p["tweet_id"]))
    batch = dict(day=day,preview=preview,observed=timeline.stamp(),outcomes=outcomes,
                 states=states,posts=rows)
    timeline.write_json(summary,batch)
    return batch


def frozen():
    """Reparse the original persisted raw pages and require exact source agreement."""
    if BASELINE.is_file():
        with closing(sqlite3.connect(BASELINE.as_uri()+"?mode=ro",uri=True)) as db:
            return {tid:json.loads(raw) for tid,raw in db.execute("SELECT id,raw_json FROM tweets")}
    identities = {p["id"] for p in people()}
    posts = {}
    for suffix in ("","_scale160"):
        directory = ROOT/"data/timelines"/(WINDOW+suffix)
        m = read_json(directory/"manifest.json")
        coverage = ROOT/"outputs/history"/directory.name/"coverage.csv"
        with coverage.open(encoding="utf-8-sig") as f:
            status = {r["user_id"]:r for r in csv.DictReader(f)}
        for person in m["people"]:
            identities.remove(person["id"])
            s = status[person["user_id"]]
            rows,_,issues = history.extract(directory,person,dict(pages=int(s["pages"])),m["start"],m["end"])
            if issues or int(s["posts"])!=len(rows):
                raise ValueError("History changed: "+person["handle"])
            for p in rows:
                if p["tweet_id"] in posts:
                    raise ValueError("Duplicate tweet")
                posts[p["tweet_id"]]=p
    if identities:
        raise ValueError("Missing researchers")
    expected = {x["tweet_id"]:x for label in "AB"
                for x in read_json(ROOT/"data/attribution"/f"{START}_{START}_scale160{label}"/"v4/posts.json")}
    if posts.keys()!=expected.keys():
        raise ValueError("Missing or extra raw tweets")
    for tid, row in expected.items():
        if any(posts[tid][k]!=row[k] for k in ("author_text","researcher_id","created_at","url")):
            raise ValueError("Post changed: "+tid)
    return expected


def profile(preview_day=None):
    return LIVE+("_preview_"+preview_day if preview_day else "")


def attribute(batch, args):
    """Isolate preview from the durable cursor, prompts and usage ledger."""
    day = batch["day"]
    os.environ["ATTR_WINDOW"]=profile(day if batch["preview"] else None)
    from attribution.tree import increment as inc
    if inc.WINDOW!=os.environ["ATTR_WINDOW"]:
        raise ValueError("Use one deployment per process")
    roster = [dict(user_id=p["user_id"],seed_role="researcher") for p in people()]
    if not inc.BASE.exists():
        shutil.copytree(ROOT/"attribution/starter",inc.BASE)
        timeline.write_json(inc.BASE/"sample.json",roster)
    if read_json(inc.BASE/"sample.json")!=roster:
        raise ValueError("Deployment roster changed")
    if (inc.CACHE/"pending.json").exists() or not (inc.DEST/"active_registry.json").exists():
        inc.rebuild()
    state=inc.state()
    until=(date.fromisoformat(day)+timedelta(days=1)).isoformat()
    if state.get("until")==until:
        return
    if not batch["preview"] and day!=state.get("until",STOP):
        raise ValueError("Out-of-order batch")
    units=inc.from_posts(batch["posts"],roster,set(state["seen"]))
    inc.ingest(units,state,inc.Runner(args),end=until,block_size=150)

