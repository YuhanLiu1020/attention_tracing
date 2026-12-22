"""Rebuild one day's candidate snapshot. No outbound notifications."""
import json
from storage.db import ROOT, utc


def save(db, result, folder):
    day, mode = result["as_of"], result["mode"]
    with db:
        db.execute("DELETE FROM signals WHERE as_of=? AND mode=?", (day, mode))
        for c in result["candidates"]:
            metrics = {k: v for k,v in c.items() if k != "evidence"}
            fields = (day, mode, c["rule"], c["target_id"])
            sid = db.execute("""INSERT INTO signals(as_of,mode,rule,target_id,metrics_json,generated_at)
                                VALUES (?,?,?,?,?,?)""",
                             (*fields, json.dumps(metrics, ensure_ascii=False), utc())).lastrowid
            db.executemany("INSERT OR IGNORE INTO signal_evidence VALUES (?,?)",
                           [(sid, e["event_id"]) for e in c["evidence"]])
    out = ROOT / "outputs" / folder / mode
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{day}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
