"""One illustrative collective attention rule. Weeks 1–4 exclude current week."""
from collections import defaultdict
from judgment.validate import VERSION
from storage.db import ROOT, read_json

QUERY = (ROOT / "sql/attention.sql").read_text()


def snapshot(db, day, mode):
    params = {"as_of": day, "mode": mode, "version": VERSION}
    mapping = [dict(row) for row in db.execute(QUERY, params)]
    rules = read_json(ROOT / "config/rules.json")
    grouped = defaultdict(list)
    for row in mapping:
        if row["depth"] >= 2 and row["relation"] != "own":
            grouped[row["target_id"]].append(row)
    candidates = []
    for target, rows in grouped.items():
        current = [r for r in rows if r["week_no"] == 0]
        weekly = [len({r["researcher_id"] for r in rows if r["week_no"] == w}) for w in range(5)]
        count, baseline = weekly[0], sum(weekly[1:]) / 4
        orgs = {r["institution"] for r in current if r["institution"]}
        days = {r["day"] for r in current}
        if (count >= rules["min_researchers"] and len(orgs) >= rules["min_institutions"]
                and len(days) >= rules["min_days"] and count - baseline >= rules["min_increase"]
                and count >= rules["min_multiple"] * baseline):
            candidates.append(dict(target_id=target, name=current[0]["name"], researchers=count,
                                   baseline=baseline, weeks=weekly, institutions=len(orgs),
                                   active_days=len(days), rule=rules["rule_id"],
                                   evidence=[{k: r[k] for k in ("event_id","researcher_id","day","url","evidence")}
                                             for r in current]))
    return {"as_of": day, "mode": mode, "mapping": mapping, "candidates": candidates}
