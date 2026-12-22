"""Score the published evidence only; no model or additional network requests."""
from collections import defaultdict
from hashlib import sha256
import json
import re
import unicodedata
from urllib.parse import urlsplit

LINK = re.compile(r"https?://[^\s<>]+", re.I)


def source_key(post):
    if post.get("quoted_id"):
        return "post:" + post["quoted_id"]
    if post.get("reply_to_id"):
        return "post:" + post["reply_to_id"]
    for link in LINK.findall(post["author_text"]):
        try:
            url = urlsplit(link.rstrip(".,):;!?"))
            host = (url.hostname or "").removeprefix("www.")
        except ValueError:
            continue
        if host in ("x.com","twitter.com"):
            m = re.search(r"/status/(\d+)", url.path)
            if m:
                return "post:" + m[1]
        elif host and host != "t.co" and url.path.strip("/"):
            return "url:" + host + url.path.rstrip("/")
    return "post:" + post["tweet_id"]


def comment(text):
    plain = re.sub(r"@\w+", " ", LINK.sub(" ", text))
    plain = " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", plain).casefold()))
    if len(plain.replace(" ", "")) < 15 or re.match(r"^\s*RT\s+@", text, re.I):
        return None
    return sha256(plain.encode()).hexdigest()


def assess(rows, posts):
    origins = defaultdict(set)
    texts = defaultdict(set)
    items = []
    for r in rows:
        post = posts[r["tweet_id"]]
        key = source_key(post)
        sig = comment(post["author_text"])
        origins[key].add(r["researcher_id"])
        texts[sig].add(r["researcher_id"])
        items.append((r,key,sig))
    seen_sources, seen_threads, independent, dates = set(), set(), set(), set()
    supporters = defaultdict(list)
    refs = {}
    for r,key,sig in items:
        who = r["researcher_id"]
        shared = len(origins[key]) > 1
        if sig is None:
            tag = "short"
        elif len(texts[sig]) > 1:
            tag = "copy"
        else:
            tag = "shared" if shared else "distinct"
            supporters[key].append(r)
            if (who not in independent and key not in seen_sources
                    and r["conversation_id"] not in seen_threads):
                independent.add(who)
                seen_threads.add(r["conversation_id"])
                seen_sources.add(key)
                dates.add(r["post_date"])
        refs[r["event_id"]] = dict(origin=key, relation=tag, shared=shared)
    events = []
    for key, people in origins.items():
        if len(people) < 2:
            continue
        valid = supporters[key]
        events.append(dict(origin=key, authors=len(people),
                           distinct_commenters=len({r["researcher_id"] for r in valid}),
                           comment_days=len({r["post_date"] for r in valid}),
                           evidence=[r["event_id"] for r,k,_ in items if k == key]))
    sustained = any(e["distinct_commenters"] >= 2 and e["comment_days"] >= 2 for e in events)
    kind = ("event" if sustained else "topic" if len(independent) >= 2 and len(dates) >= 2
            else "shared" if events else "thin")
    return dict(conversations=len({r["conversation_id"] for r in rows}),
                active_days=len({r["post_date"] for r in rows}),
                independent_proxy=len(independent), quality=kind, events=events, refs=refs)


def audit(db, posts, group, gate):
    db.executescript("""
        CREATE TABLE evidence_quality(
            target_date TEXT, topic_id TEXT, conversations INTEGER, active_days INTEGER,
            independent_proxy INTEGER, low_sample INTEGER, quality TEXT, events_json TEXT, refs_json TEXT,
            PRIMARY KEY(target_date,topic_id));
        CREATE VIEW attention_audit AS SELECT m.*, q.conversations,q.active_days,q.independent_proxy,
            q.low_sample,q.quality,q.events_json,q.refs_json FROM attention_metrics_daily m
            JOIN evidence_quality q USING(target_date,topic_id);
    """)
    grouped = defaultdict(list)
    for r in db.execute("""SELECT v.target_date,a.* FROM attention_votes_daily v
            JOIN attributions a USING(event_id) WHERE v.period='current' AND a.post_date<=v.target_date
            ORDER BY v.target_date,a.posted_at,a.event_id"""):
        grouped[r["target_date"],r["topic_id"]].append(r)
    with db:
        for point in group["points"]:
            key = point["target_date"], point["topic_id"]
            meta = assess(grouped[key], posts)
            thin = (point["active_authors"] < gate.min_active or point["baseline_authors"] < 2
                    or point["breadth"] < 2 or meta["conversations"] < 2)
            refs = meta.pop("refs")
            point.update(meta, low_sample=thin, provenance=refs)
            db.execute("INSERT INTO evidence_quality VALUES(?,?,?,?,?,?,?,?,?)",
                       (*key,meta["conversations"],meta["active_days"],meta["independent_proxy"],
                        thin,meta["quality"],json.dumps(meta["events"]),json.dumps(refs)))
