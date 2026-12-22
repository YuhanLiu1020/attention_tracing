"""Offline cross-arm study. Source V4 snapshots and decision rules are immutable."""
from collections import Counter
from contextlib import closing
import csv
from dataclasses import asdict
from datetime import date, timedelta
import json
from statistics import mean
import sqlite3

from analysis import daily, monitor, watch
from .attribute import window, source
from .quality import audit
from .panel import START, STOP, ROOT, DATA, OUT, OLD, NEW, read_json, digest, timeline

END = (date.fromisoformat(STOP) - timedelta(days=1)).isoformat()


def folder(arm):
    return ROOT / "data/attribution" / window(arm) / "v4"


def version():
    files = [DATA / "roster.json", ROOT/"scale160/selection.tsv"]
    for pattern in ("config/attention_*.json","sql/attention_*.sql","analysis/*.py",
                    "scale160/*.py","attribution/*.py","attribution/tree/*.py","attribution/*.txt",
                    "attribution/*.json","attribution/dev_labels.tsv","attribution/tree/*.tsv",
                    "attribution/tree/*.json","collection/*.py","storage/*.py"):
        files.extend(sorted(ROOT.glob(pattern)))
    for source in (OLD,NEW):
        files.extend(source / f for f in ("posts.json","coverage.csv","summary.json"))
    for arm in "AB":
        base = folder(arm)
        files.extend(sorted((base/"base").glob("*.*")))
        files += [base/"state.json",base/"posts.json",base/"attribution.sqlite"]
        files.extend(sorted((base/"batches").glob("*.json")))
        dest = ROOT / "outputs/attribution" / window(arm) / "v4"
        files += [dest/"boundaries.json",dest/"active_registry.json",dest/"crosswalk.json"]
    hashes = {str(f.relative_to(ROOT)):digest(f) for f in files if not f.name.startswith(".")}
    lock = DATA/"freeze.json"
    if lock.exists() and read_json(lock)["sha256"] != hashes:
        raise ValueError("Frozen experiment has changed; use an isolated new copy and version.")
    if lock.exists():
        return digest(lock)
    pending = DATA/"freeze.pending.json"
    timeline.write_json(pending, dict(sha256=hashes, frozen_at=timeline.stamp()))
    return digest(pending)


def hits(group, other, category):
    def dates(g):
        return [p for p in g[category] if p.get("status","emitted") == "emitted"]
    right = dates(other)
    result = []
    for p in dates(group):
        d = date.fromisoformat(p["target_date"])
        hits = [q["target_date"] for q in right if p["topic_id"] == q["topic_id"]
                and abs((date.fromisoformat(q["target_date"]) - d).days) <= 2]
        result.append(dict(day=p["target_date"],topic=p["topic"],hits=hits))
    return result


def simulate(arm, members, mode, days, rule, gate, version_id, *, exclude=None):
    directory = folder(arm)
    posts = {p["tweet_id"]:p for p in read_json(directory/"posts.json")}
    ids = {x["id"] for x in members}
    if (len(ids) != 80 or {p["researcher_id"] for p in posts.values()} - ids
            or not (directory/"state.json").is_file()):
        raise ValueError("Missing committed 80-person cohort")
    label = f"{arm}_{mode}_{days}d" + ("_complete" if exclude is not None else "")
    path = DATA / (label+".sqlite")
    with closing(sqlite3.connect(":memory:")) as db:
        daily.configure(db,mode,START,rule,current_days=days)
        daily.import_v4(db,directory,DATA/"source.sqlite",END)
        if exclude is not None:
            with db:
                db.executemany("DELETE FROM attributions WHERE researcher_id=?",[(uid,) for uid in sorted(exclude)])
            members = [p for p in members if p["id"] not in exclude]
            posts = {tid:p for tid,p in posts.items() if p["researcher_id"] not in exclude}
        db.executescript("""
          CREATE TABLE provenance(snapshot_id TEXT PRIMARY KEY,arm TEXT,mode TEXT,current_days INTEGER);
          CREATE TABLE panel(researcher_id TEXT PRIMARY KEY,handle TEXT,stratum TEXT,cohort TEXT,status TEXT);
        """)
        with db:
            db.execute("INSERT INTO provenance VALUES (?,?,?,?)",(version_id,arm,mode,days))
            db.executemany("INSERT INTO panel VALUES (?,?,?,?,?)",
                [(x["id"],x["handle"],x["experiment_track"],x["cohort"],x["status"]) for x in members])
            for a in db.execute("SELECT * FROM attributions"):
                p = posts[a["tweet_id"]]
                if (a["researcher_id"] != p["researcher_id"] or a["url"] != p["url"]
                    or a["posted_at"] != p["created_at"] or a["evidence_quote"] not in p["author_text"]):
                    raise ValueError("Post mismatch: " + a["tweet_id"])
        daily.advance(db,END)
        group = monitor.payload(db,START,END,"组 " + arm,len(members),gate)
        audit(db,posts,group,gate)
        visible = db.execute("SELECT count(DISTINCT event_id) FROM attention_votes_daily").fetchone()[0]
        counts = dict(members=len(members), posting=len({p["researcher_id"] for p in posts.values()}),
            posts=len(posts), evidence=group["raw"], visible_votes=visible, contributing=len(group["authors"]),
            daily_active=mean(d["current_authors"] for d in group["days"][days+13:]),
            watch=dict(Counter(r["status"] for r in group["watch"])),strong=len(group["alerts"]),
            attention_days=sum(d["current_authors"] > 0 for d in group["days"]))
        by_key = {(p["target_date"],p["topic_id"]):p for p in group["points"]}
        for alert in group["alerts"]+group["watch"]:
            point = by_key[alert["target_date"],alert["topic_id"]]
            alert.update({k:point[k] for k in ("quality","independent_proxy","low_sample","active_days","conversations","events","refs")})
        group["counts"] = counts
        with closing(sqlite3.connect(path.with_suffix(".tmp"))) as target:
            db.backup(target)
        path.with_suffix(".tmp").replace(path)
        if mode == "published":
            with (OUT/(label+".csv")).open("w",encoding="utf-8-sig",newline="") as fh:
                cursor = db.execute("SELECT * FROM attention_audit ORDER BY target_date,topic_id")
                writer = csv.writer(fh)
                writer.writerow([column[0] for column in cursor.description])
                writer.writerows(cursor)
            timeline.write_json(OUT/(label+"_alerts.json"),dict(watch=group["watch"],strong=group["alerts"]))
    return group


def coverage(people):
    indexed = {p["user_id"]: p for p in people}
    report = []
    source_ids = {}
    for directory in (OLD, NEW):
        members = {uid:p for uid,p in indexed.items() if (p["cohort"]=="panel") == (directory==OLD)}
        rows = source(directory,members,allow_partial=True)
        source_ids.update({p["tweet_id"]:p for p in rows})
        with (directory/"coverage.csv").open(encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                p = members[row["user_id"]]
                report.append(dict(row,arm=p["arm"],cohort=p["cohort"],stratum=p["experiment_track"],
                                   complete=row["outcome"] in ("timeline_end","crossed_start")))
    if {r["user_id"] for r in report} != set(indexed) or len(report)!=160:
        raise ValueError("Incomplete coverage ledger")
    for arm in "AB":
        expected = {k:v for k,v in source_ids.items() if indexed[v["user_id"]]["arm"]==arm}
        if {p["tweet_id"]:p for p in read_json(folder(arm)/"posts.json")} != expected:
            raise ValueError("Posts changed after inference")
    timeline.write_json(OUT/"coverage.json",report)
    return report


def run():
    OUT.mkdir(parents=True,exist_ok=True)
    people = read_json(DATA/"roster.json")
    if len({p["id"] for p in people}) != 160 or len(people) != 160:
        raise ValueError("Duplicate cohort members")
    rule = daily.Rule(**read_json(ROOT/"config/attention_rule.json"))
    gate = watch.Watch.load()
    ledger = coverage(people)
    complete = sum(r["complete"] for r in ledger)
    tag = "160 人实验" if complete==160 else f"覆盖不完整 · 仅探索 · 完整 {complete}/160"
    version_id = version()
    results = dict(start=START,end=END,rule=asdict(rule),gate=asdict(gate),version=version_id,complete=complete)
    exclude = {"xid_"+r["user_id"] for r in ledger if not r["complete"]}
    cases = [("observed",3,None),("published",7,None),("published",3,None)]
    if exclude:
        cases.append(("published",3,exclude))
    for mode,days,omit in cases:
        groups = [simulate(arm,[x for x in people if x["arm"] == arm],mode,days,rule,gate,version_id,
                           exclude=omit) for arm in "AB"]
        name = f"{mode}_{days}d" + ("_complete" if omit is not None else "")
        stats = monitor.comparison(*groups,current_days=days)
        for category in ("watch","alerts"):
            for direction, order in [("AB",groups),("BA",groups[::-1])]:
                stats[category+"_"+direction] = hits(*order,category)
        results[name] = dict(groups=[g["counts"] for g in groups],comparison=stats)
        print(name,results[name]["groups"],stats["n"],stats["overlap"],stats["offset"])
        if name=="published_3d":
            monitor.dashboard(OUT,groups,gate,tag+" / 按发帖日重建",stats)
    timeline.write_json(OUT/"comparison.json",results)
    from .validation import report
    report()
    if not (DATA/"freeze.json").exists():
        (DATA/"freeze.pending.json").replace(DATA/"freeze.json")
    print(OUT/"index.html")


if __name__ == "__main__":
    run()
