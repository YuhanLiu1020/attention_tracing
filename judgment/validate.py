"""Import reviewed or model-generated decisions. Keep uncertain cases for review."""
from storage.db import utc

VERSION = "v1"


def validate_and_store(db, decisions):
    with db:
        for item in decisions:
            post = db.execute("SELECT * FROM tweets WHERE id=?", (item["tweet_id"],)).fetchone()
            if post is None:
                raise ValueError(f"找不到原帖 {item['tweet_id']}")
            extracted = utc(item.get("extracted_at"))
            if extracted < post["collected_at"]:
                raise ValueError("提取时间早于首次采集")
            for t in item["targets"]:
                known = db.execute("SELECT id FROM targets WHERE id=? AND kind=?",
                                   (t.get("id"), t["type"])).fetchone()
                status = t["decision"]
                evidence = t["evidence"].strip()
                if status == "accept" and (not known or not evidence or evidence not in post["author_text"]):
                    status = "needs_review"
                db.execute("""INSERT INTO attention_events
                    (tweet_id,target_id,surface,question,role,action,stance,relation,evidence,decision,extracted_at,version)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    (post["id"], known["id"] if known else None, t["surface"], t.get("question"),
                     t["role"], t["action"], t["stance"], t["relation"], evidence, status, extracted, VERSION))
