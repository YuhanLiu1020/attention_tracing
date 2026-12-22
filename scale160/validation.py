"""Fixed entity regression and a separate, initially unlabelled signal review."""
from collections import Counter, defaultdict
from hashlib import sha256
import csv
import json
import re
import sqlite3
from contextlib import closing

from .panel import DATA, OUT, ROOT, read_json, timeline
from .attribute import window


def norm(label):
    return re.sub(r"[\W_]", "", label.casefold())


def score(truth, predicted):
    return ("TP" if predicted else "FN") if truth else ("FP" if predicted else "TN")


def totals(rows):
    counts = Counter(r["result"] for r in rows)
    tp = counts["TP"]
    return dict(counts=counts, precision=tp/(tp+counts["FP"]) if tp+counts["FP"] else None,
                recall=tp/(tp+counts["FN"]) if tp+counts["FN"] else None)


def regression(posts, decisions):
    by_id = defaultdict(list)
    for r in decisions:
        if r.get("role") == "focus" and r.get("verdict") == "eligible":
            by_id[r["tweet_id"]].append(r)
    records = []
    with (ROOT/"attribution/dev_labels.tsv").open() as file:
        for row in csv.DictReader(file,delimiter="\t"):
            tid = row["tweet_id"]
            predictions = {r["action"] for r in by_id[tid] if r["kind"] == row["kind"] and
                           norm(row["name"]) in {norm(r[k]) for k in ("canonical","name","surface")}}
            result = score(row["action"] != "-", bool(predictions))
            stage = ("collection" if tid not in posts else "extraction" if result in ("FP","FN") else
                     "action" if result=="TP" and row["action"] not in predictions else "ok")
            records.append(dict(row,predicted=sorted(predictions),result=result,stage=stage))
    return {**totals(records),"stages":Counter(r["stage"] for r in records),"records":records}


def candidates(db):
    return db.execute("""SELECT m.*,s.status FROM attention_audit m LEFT JOIN signals_log s
            USING(target_date,topic_id) WHERE m.baseline_state!='warmup' AND m.breadth>0""")


def sample(arm, posts):
    rows = defaultdict(list)
    with closing(sqlite3.connect((DATA/f"{arm}_published_3d.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory = sqlite3.Row
        attributed = {r[0] for r in db.execute("SELECT DISTINCT tweet_id FROM attributions")}
        for r in candidates(db):
            pred = r["status"] == "emitted"
            stratum = "signal" if pred else "near" if r["breadth"] >= 2 else "thin"
            rows[stratum].append(dict(arm=arm,day=r["target_date"],topic=r["topic"],topic_id=r["topic_id"],
                                      predicted=pred, stratum=stratum))
        for tid,p in posts.items():
            if tid not in attributed:
                rows["no_topic"].append(dict(arm=arm,day=p["created_at"][:10],tweet_id=tid,
                                             predicted=False,stratum="no_topic"))
        for group,items in sorted(rows.items()):
            for item in items:
                item["id"] = sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()[:16]
            for item in sorted(items,key=lambda p:p["id"])[:10]:
                if group == "no_topic":
                    evidence = [posts[item["tweet_id"]]]
                else:
                    evidence = [posts[r[0]] for r in db.execute("""SELECT DISTINCT a.tweet_id
                        FROM attention_votes_daily v JOIN attributions a USING(event_id)
                        WHERE v.target_date=? AND a.topic_id=? AND v.period='current' ORDER BY a.tweet_id""",
                        (item["day"],item["topic_id"]))]
                yield dict(item,evidence=[{k:p[k] for k in ("url","handle","author_text","created_at")}
                                          for p in evidence])


def grade(items, labels):
    expected = {p["id"]:p for p in items}
    if len(labels) != len(expected) or {p["id"] for p in labels} != set(expected):
        raise ValueError("Unexpected review sample")
    results = []
    for label in labels:
        item = expected[label["id"]]
        if label["truth"] is None:
            continue
        if type(label["truth"]) is not bool or not label["reviewer"].strip() or not label["reason"].strip():
            raise ValueError("Require boolean truth, human reviewer, and reason")
        result = score(label["truth"], item["predicted"])
        if result in ("FP","FN") and label["stage"] not in ("collection","extraction","attribution","trigger"):
            raise ValueError("Identify the first failing stage")
        results.append(dict(label, stratum=item["stratum"],result=result))
    signals = [r for r in results if r["stratum"] != "no_topic"]
    return dict(total=len(items),reviewed=len(results),signal_sample=totals(signals),
                error_stages=Counter(r["stage"] for r in results if r["result"] in ("FP","FN")),results=results)


def report():
    decisions, items, all_posts = [], [], {}
    for arm in "AB":
        path = ROOT/"data/attribution"/window(arm)/"v4"
        for batch in sorted((path/"batches").glob("*.json")):
            decisions.extend(read_json(batch)["audit"])
        posts = {p["tweet_id"]:p for p in read_json(path/"posts.json")}
        items.extend(sample(arm,posts))
        all_posts.update(posts)
    timeline.write_json(OUT/"entity_check.json",regression(all_posts,decisions))
    path = DATA/"review.json"
    if not path.exists():
        timeline.write_json(path,[dict(id=p["id"],truth=None,stage="",reason="",reviewer="") for p in items])
    timeline.write_json(OUT/"review_cases.json",
                        [{k:v for k,v in p.items() if k not in ("stratum","predicted","topic_id")} for p in items])
    timeline.write_json(OUT/"review_score.json",grade(items,read_json(path)))


if __name__=="__main__":
    report()
