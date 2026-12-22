"""Fixed retrospective experiment. Never enroll candidates in the live panel."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256

from collection import history, timeline
from storage.db import ROOT, read_json

START, STOP = "2026-09-22", "2026-12-21"
WINDOW = START + "_" + STOP
DATA = ROOT / "data/scale160"
OUT = ROOT / "outputs/scale160"
NEW = ROOT / "outputs/history" / (WINDOW + "_scale160")
OLD = ROOT / "outputs/history" / WINDOW


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def groups():
    with (ROOT / "scale160/selection.tsv").open() as f:
        extra = {p["user_id"]: p for p in csv.DictReader(f, delimiter="\t")}
    buckets = defaultdict(list)
    for p in read_json(ROOT / "researchers/candidates.json"):
        x = extra.get(p["user_id"])
        if x:
            if p["status"] != "needs_review" or any(x[k] != p[k] for k in ("handle", "bio_sha256")):
                raise ValueError("Recheck candidate: " + p["handle"])
        elif p["cohort"] not in ("panel", "reserve"):
            continue
        elif p["status"] != "approved" or (p["cohort"] == "panel" and not p["collectable"]):
            raise ValueError("Check roster: " + p["handle"])
        if p["protected"] is not False or not p["bio"] or not p["source_urls"]:
            raise ValueError("Missing public evidence: " + p["handle"])
        track = x["stratum"] if x else p["track"]
        buckets[p["cohort"], track].append(dict(p, experiment_track=track))
    rows = []
    for key in sorted(buckets):
        for p in sorted(buckets[key], key=lambda p: sha256(("scale160-v1:" + p["id"]).encode()).digest()):
            rows.append(dict(p, arm="AB"[len(rows) % 2]))
    if (Counter(p["cohort"] for p in rows) != dict(panel=50, reserve=28, pool=82)
            or len({p["id"] for p in rows}) != 160 or len({p["handle"].lower() for p in rows}) != 160):
        raise ValueError("Expected 160 distinct identities")
    return rows


def freeze():
    rows = groups()
    # The collection adapter is scoped to the backfill, not researchers/panel.json.
    new = [dict(p, original_collectable=p["collectable"], original_cohort=p["cohort"],
                cohort="panel", split=p["arm"], stratum=p["experiment_track"], collectable=True)
           for p in rows if p["cohort"] != "panel"]
    for file, items in [("roster.json", rows), ("backfill.json", new)]:
        path = DATA / file
        if path.exists() and read_json(path) != items:
            raise ValueError("Snapshot changed: " + file)
        timeline.write_json(path, items)
    print(Counter((p["experiment_track"], p["arm"]) for p in rows), flush=True)


def collect():
    freeze()
    history.main(["--days", "90", "--until", STOP, "--batch", "scale160", "--workers", "8",
                  "--panel", str(DATA / "backfill.json"), "--db", str(DATA / "source.sqlite")])

