"""Publication-day simulation, conditional on cached per-unit focus judgments."""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
import json

from analysis import daily
from attribution.tree.naming import canonical_key
from attribution.tree.vector import Encoder, dot
from storage.db import ROOT, read_json, utc

STARTER = ROOT / "attribution/starter"
MIN_SIMILARITY = 0.30
MIN_MARGIN = 0.02


def candidates(source, end, begin=None):
    # Do not read the batch linker, its promoted terms or its final crosswalk.
    rows = source.execute("""
        SELECT detail FROM judgments
        WHERE role='focus' AND verdict IN ('eligible','proposed') AND kind IN ('topic','problem')
          AND json_extract(detail,'$.available_at') < date(?,'+1 day')||'T00:00:00Z'
          AND json_extract(detail,'$.available_at') >= coalesce(?,'')
        ORDER BY json_extract(detail,'$.available_at'),json_extract(detail,'$.event_id')
    """, (end,begin))
    for (detail,) in rows:
        yield json.loads(detail)


class Registry:
    def __init__(self):
        seeds = read_json(STARTER / "active_registry.json")
        self.active = {key: r["parent"] for key, r in seeds.items()}
        # Avoid importing the batch pipeline: it binds ATTR_WINDOW at import time.
        roots = {}
        for line in (ROOT/"attribution/tree/parents.tsv").read_text().splitlines():
            label, _, leaves, keywords = line.split("\t")
            roots[label] = dict(keywords=keywords, leaves=leaves.split(","))
        # Only starter parents are eligible. IDF never sees replay posts.
        labels = sorted(set(self.active.values()))
        docs = {p: roots.get(p, {"keywords": p, "leaves": []}) for p in labels}
        self.encoder = Encoder([p+" "+d["keywords"] for p,d in docs.items()], STARTER/"words.json.gz")
        self.pool = {p: self.encoder.encode(p,d["keywords"],d["leaves"]) for p,d in docs.items()}
        self.authors = defaultdict(set)
        self.threads = defaultdict(set)

    def restore(self, db):
        for key,parent in db.execute("SELECT term_key,topic FROM pit_terms WHERE status='promoted'"):
            self.active[key] = parent
        for key,parent,author,thread in db.execute("""
                SELECT d.term_key,d.topic,a.researcher_id,a.conversation_id
                FROM pit_decisions d JOIN attributions a USING(event_id)"""):
            self.authors[key,parent].add(author)
            self.threads[key,parent].add(thread)

    def resolve(self, key, row):
        if key in self.active:
            return self.active[key], "anchor", None, None
        vec = self.encoder.encode(row["name"], row["evidence_quote"], [row["leaf"]])
        ranked = sorted((dot(vec,v),p) for p,v in self.pool.items())
        score, parent = ranked[-1]
        margin = score - ranked[-2][0]
        if score < MIN_SIMILARITY or margin < MIN_MARGIN:
            return None, "uncertain", score, margin
        return parent, "nearest", score, margin

    def close_day(self, day, rows, posts):
        decisions, facts, changes = [], [], []
        touched = defaultdict(set)
        for r in rows:
            key = canonical_key(r["name"])
            if not key:
                raise ValueError("Empty candidate name: "+r["event_id"])
            parent, method, score, margin = self.resolve(key, r)
            decisions.append((day,r["event_id"],key,parent,method,score,margin))
            if not parent:
                continue
            topic_id = canonical_key(parent)
            event = dict(r, parent=parent, parent_id=topic_id, term=r["name"],
                         term_id=topic_id+":"+key, linked_at=None)
            facts.append(daily.verified(event, posts.get(r["tweet_id"]), None))
            self.authors[key,parent].add(r["researcher_id"])
            self.threads[key,parent].add(r["conversation_id"])
            touched[key].add(parent)

        # Resolve the whole day against yesterday's dictionary before promoting.
        for key in sorted(touched):
            for parent in sorted(touched[key]):
                authors = len(self.authors[key,parent])
                threads = len(self.threads[key,parent])
                status = "active" if key in self.active else "candidate"
                if status == "candidate" and (authors >= 2 or threads >= 3):
                    matches = [p for p in self.pool if len(self.authors.get((key,p),())) >= 2
                               or len(self.threads.get((key,p),())) >= 3]
                    if len(matches) == 1:
                        status = "promoted"
                    else:
                        status = "conflict"
                changes.append((day,key,parent,authors,threads,status))
        for _, key, parent, _, _, status in changes:
            if status == "promoted":
                self.active[key] = parent
        return decisions, facts, changes


def replay(databases, rows, posts, begin, end, *, resume=False):
    """Close the same stream in independent 3d/7d databases, including empty days."""
    registry = Registry()
    version = dict(linker="starter-cosine-v1", min_score=MIN_SIMILARITY, min_margin=MIN_MARGIN)
    for path in (STARTER/"active_registry.json", STARTER/"words.json.gz", ROOT/"attribution/tree/parents.tsv"):
        version[path.name] = sha256(path.read_bytes()).hexdigest()
    if resume:
        registry.restore(next(iter(databases)))
    for db in databases:
        if resume:
            stored = db.execute("SELECT settings FROM pit_config").fetchone()[0]
            if json.loads(stored) != version:
                raise ValueError("Dictionary or linker changed; run rebuild")
            continue
        db.executescript("""
            CREATE TABLE pit_config(settings TEXT NOT NULL);
            CREATE TABLE pit_decisions(target_date TEXT, event_id TEXT PRIMARY KEY, term_key TEXT,
                topic TEXT, method TEXT, similarity REAL, margin REAL);
            CREATE TABLE pit_terms(target_date TEXT, term_key TEXT, topic TEXT, authors INTEGER,
                conversations INTEGER, status TEXT, PRIMARY KEY(target_date,term_key,topic));
        """)
        db.execute("INSERT INTO pit_config VALUES(?)", (json.dumps(version,sort_keys=True),))

    by_day = defaultdict(list)
    for row in rows:
        visible = utc(row["available_at"])[:10]
        if visible <= end and (not resume or visible >= begin):
            by_day[max(begin,visible)].append(row)
    day = begin
    while day <= end:
        decisions, facts, changes = registry.close_day(day, by_day[day], posts)
        for db in databases:
            with db:
                db.executemany("INSERT INTO pit_decisions VALUES(?,?,?,?,?,?,?)", decisions)
                db.executemany("INSERT INTO pit_terms VALUES(?,?,?,?,?,?)", changes)
                for fact in facts:
                    daily.put(db, fact)
            daily.advance(db, day)
        day = (date.fromisoformat(day)+timedelta(days=1)).isoformat()
