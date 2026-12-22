"""Resume from closed daily ledgers. All writes happen on private SQLite copies."""
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
import json
import sqlite3

from analysis import daily, watch
from scale160.quality import assess
from .source import DATA, START

FILES = {"3":"3d.sqlite", "7":"7d.sqlite", "pit3":"pit3d.sqlite",
         "pit7":"pit7d.sqlite", "observed":"observed.sqlite"}


def seed(folder, day, replay):
    prior = (date.fromisoformat(day)-timedelta(days=1)).isoformat()
    for key, name in FILES.items():
        with closing(daily.readonly(DATA/"settled"/name)) as src, \
                closing(sqlite3.connect(folder/name)) as db:
            src.backup(db)
            db.execute("PRAGMA foreign_keys=ON")
            if replay:
                # Never rewind the real cursor or change the archived judgments.
                with db:
                    for table in ("watch_log","signals_log","evidence_quality","attention_edges_daily",
                                  "attention_votes_daily","attention_metrics_daily","daily_runs"):
                        db.execute(f"DELETE FROM {table} WHERE target_date>=?",(day,))
                    if key.startswith("pit"):
                        for table in ("pit_terms","pit_decisions"):
                            db.execute(f"DELETE FROM {table} WHERE target_date>=?",(day,))
                    db.execute("DELETE FROM attributions WHERE available_at>=?",(day,))
                    if key=="3":
                        db.execute("DELETE FROM tweets WHERE created_at>=?",(day,))
                        db.execute("DELETE FROM judgments WHERE json_extract(detail,'$.available_at')>=?",(day,))
            last, count = db.execute("SELECT max(target_date),count(*) FROM daily_runs").fetchone()
            if last != prior or count != (date.fromisoformat(day)-date.fromisoformat(START)).days:
                raise ValueError(f"Incomplete checkpoint for {day}: {name}. Run rebuild.")


def before_day(folder, day, gate):
    summary = dict(day=(date.fromisoformat(day)-timedelta(days=1)).isoformat(),
                   preview=False,watch_gate=vars(gate),signals={})
    for key,name in FILES.items():
        with closing(daily.readonly(folder/name)) as db:
            if key=="3":
                summary["members"]=db.execute("SELECT count(*) FROM sample").fetchone()[0]
                summary["posts"],summary["posting"]=db.execute(
                    "SELECT count(*),count(DISTINCT researcher_id) FROM tweets").fetchone()
            if key in ("3","pit3"):
                n,authors,topics=db.execute("""SELECT count(*),count(DISTINCT researcher_id),
                    count(DISTINCT topic) FROM attributions""").fetchone()
                target = summary if key=="3" else summary.setdefault("simulation",{})
                target.update(events=n,contributing=authors,topics=topics)
            summary["signals"][key]=[db.execute("SELECT count(*) FROM watch_log WHERE status='emitted'").fetchone()[0],
                                     db.execute("SELECT count(*) FROM alerts").fetchone()[0]]
    return summary


def append_audit(db, posts, day, gate):
    grouped = defaultdict(list)
    for r in db.execute("""SELECT a.* FROM attention_votes_daily v JOIN attributions a USING(event_id)
            WHERE target_date=? AND period='current' ORDER BY posted_at,event_id""",(day,)):
        grouped[r["topic_id"]].append(r)
    with db:
        for p in db.execute("SELECT * FROM attention_metrics_daily WHERE target_date=?",(day,)):
            key = p["topic_id"]
            meta = assess(grouped[key],posts)
            thin = (p["active_authors"] < gate.min_active or p["baseline_authors"] < 2
                    or p["breadth"] < 2 or meta["conversations"] < 2)
            db.execute("INSERT INTO evidence_quality VALUES(?,?,?,?,?,?,?,?,?)",
                       (day,key,meta["conversations"],meta["active_days"],meta["independent_proxy"],
                        thin,meta["quality"],json.dumps(meta["events"]),json.dumps(meta["refs"])))
        for row in db.execute(watch.QUERY,dict(start=day,end=day,**vars(gate))):
            topic = row["topic_id"]
            last = db.execute("""SELECT target_date,momentum FROM watch_log JOIN attention_metrics_daily
                USING(target_date,topic_id) WHERE topic_id=? AND target_date<? AND status!='suppressed'
                ORDER BY target_date DESC LIMIT 1""",(topic,day)).fetchone()
            status,reason = daily.decision(day,row["momentum"],last,gate)
            if db.execute("SELECT 1 FROM alerts WHERE topic_id=? AND target_date=?",(topic,day)).fetchone():
                status,reason = "escalated","strong"
            db.execute("INSERT INTO watch_log VALUES(?,?,?,?)",(day,topic,status,reason))


def dashboard_rows(db):
    # Read the existing series for the standalone HTML, without evaluating old gates.
    points = [dict(p) for p in db.execute("SELECT * FROM attention_audit ORDER BY target_date,topic_id")]
    by_key = {(p["target_date"],p["topic_id"]):p for p in points}
    for day,topic,eid,change in db.execute("""SELECT v.target_date,a.topic_id,a.event_id,e.change
            FROM attention_votes_daily v JOIN attributions a USING(event_id)
            JOIN attention_edges_daily e ON e.target_date=v.target_date AND e.researcher_id=a.researcher_id
            AND e.topic_id=a.topic_id AND e.period=v.period WHERE v.period='current'
            ORDER BY a.action_score DESC,a.posted_at,a.event_id"""):
        by_key[day,topic].setdefault("refs",[]).append([eid,change])
    decisions = [dict(r) for r in db.execute("""SELECT *,max(CASE WHEN status!='suppressed' THEN target_date END)
        OVER (PARTITION BY topic_id ORDER BY target_date ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
        AS previous_watch FROM watch_log""")]
    return dict(days=[dict(r) for r in db.execute("SELECT * FROM daily_runs ORDER BY target_date")],
                points=points,watch=decisions,alerts=list(db.execute("SELECT 1 FROM alerts")))
