"""Point-in-time calculations. This module deliberately imports no attribution code."""
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from storage.db import ROOT, read_json, utc

SQL = ROOT / "sql"
QUERIES = [(SQL / f"attention_{name}.sql").read_text() for name in ("votes","edges","metrics")]


@dataclass(frozen=True)
class Rule:
    min_breadth: int = 3
    min_momentum: float = 2.0
    min_strong: float = 0.30
    cooldown: int = 5
    repeat_multiple: float = 2.0

    def __post_init__(self):
        if (type(self.min_breadth) is not int or self.min_breadth < 1
                or type(self.cooldown) is not int or self.cooldown < 0
                or not 0 <= self.min_strong <= 1 or not 0 < self.min_momentum < math.inf
                or not 1 <= self.repeat_multiple < math.inf):
            raise ValueError("Invalid thresholds")


def configure(db, mode, begin, rule, *, current_days=3):
    if mode not in ("observed","published"):
        raise ValueError(mode)
    db.row_factory = sqlite3.Row
    db.executescript((SQL/"attention_daily_schema.sql").read_text())
    if type(current_days) is not int or current_days not in (3, 7):
        raise ValueError("Invalid current window")
    config = dict(version=1,mode=mode,begin=begin,rule=asdict(rule))
    if current_days != 3:
        config["current_days"] = current_days
    settings = json.dumps(config,sort_keys=True)
    with db:
        db.execute("INSERT OR IGNORE INTO run_config VALUES(1,?)",(settings,))
        if db.execute("SELECT settings FROM run_config").fetchone()[0] != settings:
            raise ValueError("Cannot mix cutoffs or rules in one database")


def verified(row, post, decision_at):
    if not post or any(row[k] != post[k] for k in ("researcher_id","created_at","url")):
        raise ValueError("Missing or mismatched source: "+row["event_id"])
    text, q = post["author_text"], row["evidence_quote"]
    if not q.strip() or q not in text or not row["surface"].strip() or row["surface"] not in q:
        raise ValueError("Quote did not match the author: "+row["event_id"])
    posted = utc(row["created_at"])
    collected = utc(post["collected_at"])
    available = utc(row["available_at"])
    known = max(utc(t) for t in (post.get("known_at"),collected,available,decision_at,
                                 row["extracted_at"],row["linked_at"]) if t)
    return (row["event_id"],row["researcher_id"],row["handle"],row["conversation_id"],
            row["tweet_id"],posted[:10],posted,available,collected,known,row["parent_id"],
            row["parent"],row["term_id"],row["term"],row["kind"],row["action"],q,
            row["surface"],row["url"],text.index(q),hashlib.sha256(text.encode()).hexdigest(),1)


def put(db, values):
    fields = "event_id,researcher_id,handle,conversation_id,tweet_id,post_date,posted_at,available_at,collected_at,known_at,topic_id,topic,term_id,term,kind,action,evidence_quote,surface,url,quote_start,source_hash,verified"
    old = db.execute(f"SELECT {fields} FROM attributions WHERE event_id=?",(values[0],)).fetchone()
    if old is not None:
        if tuple(old) != values:
            raise ValueError("Changed attribution, use an isolated replay: "+values[0])
        return
    closed=db.execute("SELECT max(target_date) FROM daily_runs").fetchone()[0]
    if closed and values[9][:10]<=closed:
        raise ValueError("New evidence predates a closed observed day. Run an isolated replay.")
    db.execute(f"INSERT INTO attributions({fields}) VALUES({','.join('?' for _ in values)})",values)


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)


def import_v4(db, folder, tweets, end):
    """Read only source evidence; never reuse end-of-window aggregates or Active status."""
    if (folder/"pending.json").exists():
        raise ValueError("Incomplete V4 publication: run attribution rebuild")
    state = read_json(folder/"state.json") if (folder/"state.json").exists() else {}
    sources = state.get("evidence_sources",{})
    base = read_json(folder/"base/boundaries.json")
    reviewed = {b["name"]:b.get("reviewed_at") for b in base}
    frozen = {e["event_id"] for r in read_json(folder/"base/crosswalk.json") for e in r["events"]}
    with closing(readonly(folder/"attribution.sqlite")) as v4, closing(readonly(tweets) if tweets.exists()
                 else sqlite3.connect(":memory:")) as raw, db:
        v4.row_factory = raw.row_factory = sqlite3.Row
        query = """SELECT l.*,c.extracted_at,c.linked_at FROM lineage l
                   JOIN crosswalk c USING(concept_id)
                   WHERE substr(l.created_at,1,10)<=? ORDER BY l.created_at,l.event_id"""
        seen = set()
        for r in v4.execute(query,(end,)):
            eid = r["event_id"]
            post = sources.get(eid)
            if post is None and tweets.exists():
                found = raw.execute("SELECT * FROM tweets WHERE id=?",(r["tweet_id"],)).fetchone()
                post = dict(found) if found else None
            stamp = reviewed.get(r["parent"]) if eid in frozen else (post or {}).get("known_at")
            if not stamp:
                raise ValueError("Missing attribution availability: "+eid)
            put(db,verified(r,post,stamp))
            seen.add(eid)
        old = {r[0] for r in db.execute("SELECT event_id FROM attributions WHERE post_date<=?",(end,))}
        if old != seen:
            raise ValueError("Previously committed evidence is missing in V4")
    return len(seen)


def decision(day, momentum, previous, rule):
    if previous is None:
        return "emitted","first"
    delta = (date.fromisoformat(day)-date.fromisoformat(previous[0])).days
    if delta >= rule.cooldown:
        return "emitted","expired"
    if momentum >= rule.repeat_multiple * previous[1]:
        return "emitted","accelerated"
    return "suppressed","cooldown"


def alerts(db,day,rule):
    emitted = suppressed = 0
    for m in db.execute("SELECT * FROM attention_metrics_daily WHERE target_date=? AND passes=1 ORDER BY topic_id",(day,)):
        topic = m["topic_id"]
        prev = db.execute("""SELECT target_date,momentum FROM alerts WHERE topic_id=?
                             AND target_date<? ORDER BY target_date DESC LIMIT 1""",(topic,day)).fetchone()
        status,why = decision(day,m["momentum"],prev,rule)
        emitted += status=="emitted"
        suppressed += status=="suppressed"
        details = [dict(r) for r in db.execute("""
            SELECT a.event_id,a.researcher_id,a.handle,a.tweet_id,a.post_date,a.term,a.action,
                   a.action_score,a.evidence_quote,a.url,e.change,e.previous_peak,e.peak_score
            FROM attention_votes_daily v JOIN attributions a USING(event_id)
            JOIN attention_edges_daily e ON e.topic_id=a.topic_id AND e.researcher_id=a.researcher_id
              AND e.period=v.period AND e.target_date=v.target_date
            WHERE v.target_date=? AND v.period='current' AND a.topic_id=? AND a.post_date<=?
            ORDER BY a.action_score DESC,a.posted_at,a.event_id""",(day,topic,day))]
        changes = {r["researcher_id"]:{k:r[k] for k in ("handle","change","previous_peak","peak_score")}
                   for r in details if r["change"]}
        db.execute("INSERT INTO signals_log VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (day,topic,m["topic"],status,why,m["breadth"],m["momentum"],m["mean_share"],
                    m["baseline_share"],m["strong_ratio"],*(prev or (None,None)),
                    json.dumps(changes,ensure_ascii=False),json.dumps(details,ensure_ascii=False)))
    return emitted,suppressed


def advance(db, end):
    config = json.loads(db.execute("SELECT settings FROM run_config").fetchone()[0])
    rule = Rule(**config["rule"])
    last = db.execute("SELECT max(target_date) FROM daily_runs").fetchone()[0]
    day = date.fromisoformat(last)+timedelta(days=1) if last else date.fromisoformat(config["begin"])
    total = 0
    while day <= date.fromisoformat(end):
        target = day.isoformat()
        params = dict(target_date=target,begin=config["begin"],mode=config["mode"],
                      current_days=config.get("current_days",3),**asdict(rule))
        with db:
            for query in QUERIES:
                db.execute(query,params)
            emitted,suppressed = alerts(db,target,rule)
            db.execute("""INSERT INTO daily_runs
                SELECT ?,coalesce(max(active_authors),0),coalesce(max(baseline_authors),0),
                       count(CASE WHEN passes=1 THEN 1 END),?,?
                FROM attention_metrics_daily WHERE target_date=?""",(target,emitted,suppressed,target))
        total += 1
        day += timedelta(days=1)
    return total

