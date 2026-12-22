"""Adapter boundary: providers return canonical posts. No external requests here."""
import json
from storage.db import utc


def ingest(db, posts, source):
    now, inserted = utc(), 0
    with db:
        for post in posts:
            seen = utc(post.get("collected_at") or now)
            tid = str(post["tweet_id"])
            row = db.execute("SELECT researcher_id, author_text, created_at FROM tweets WHERE id=?", (tid,)).fetchone()
            identity = (post["researcher_id"], post["author_text"], utc(post["created_at"]))
            if row:
                if tuple(row) != identity:
                    raise ValueError(f"同 ID 的作者、正文或发布时间发生变化，需单独处理版本 {tid}")
                db.execute("UPDATE tweets SET last_seen_at=max(last_seen_at,?) WHERE id=?", (seen, tid))
                continue
            db.execute("INSERT INTO tweets VALUES (?,?,?,?,?,?,?,?)",
                       (tid, *identity[:2], post["url"], identity[2], seen, seen,
                        json.dumps(post, ensure_ascii=False)))
            inserted += 1
        db.execute("INSERT INTO run_logs(source,finished_at,input_count,inserted_count) VALUES (?,?,?,?)",
                   (source, utc(), len(posts), inserted))
    return {"received": len(posts), "new": inserted}
