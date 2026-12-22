"""Local candidate registry. All reads are offline. No auto-enrollment."""
import argparse
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = {"agents":"AI 智能体", "training":"训练与推理", "infra":"AI 基础设施", "other":"其他或待细分"}


def select(track=None, priority=None, linked_only=False, query="", limit=None):
    rows = json.loads((HERE / "candidates.json").read_text(encoding="utf-8"))
    result = []
    for r in rows:
        if track and r["track"] != track:
            continue
        if priority and r["priority"] != priority:
            continue
        if linked_only and not r["profile_url"]:
            continue
        text = " ".join(str(r[k] or "") for k in ("name", "handle", "listed_affiliation", "listed_role", "focus"))
        if query.strip().lstrip("@").casefold() in text.casefold():
            result.append(r)
    return result[:limit]


def export_db(rows, path):
    # Separate file, never replace an existing selection or the main database.
    path = Path(path)
    with path.open("xb"):
        pass
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        CREATE TABLE candidates (
            id TEXT PRIMARY KEY, handle TEXT COLLATE NOCASE UNIQUE NOT NULL, name TEXT NOT NULL,
            x_url TEXT, listed_affiliation TEXT, listed_role TEXT, track TEXT, focus TEXT,
            profile_url TEXT, identity_evidence TEXT, priority TEXT,
            status TEXT, activity_status TEXT, as_of TEXT
        );
        CREATE TABLE candidate_sources(
            id TEXT REFERENCES candidates(id), url TEXT NOT NULL, PRIMARY KEY(id,url)
        );
        CREATE INDEX candidate_selection ON candidates(priority,track);
        CREATE VIEW pilot AS SELECT * FROM candidates WHERE priority='A';
        """)
        with db:
            for r in rows:
                db.execute("""INSERT INTO candidates VALUES (
                    :id,:handle,:name,:x_url,:listed_affiliation,:listed_role,:track,:focus,
                    :profile_url,:identity_evidence,:priority,:status,:activity_status,:as_of)""", r)
                db.executemany("INSERT INTO candidate_sources VALUES (?,?)", [(r["id"],u) for u in r["source_urls"]])
    finally:
        db.close()


def main():
    ap = argparse.ArgumentParser(description="按方向和证据筛选候选账号，默认输出 JSON 到标准输出")
    ap.add_argument("--track", choices=LABELS)
    ap.add_argument("--priority", choices=["A","B","C"])
    ap.add_argument("--linked-only", action="store_true")
    ap.add_argument("--query", default="")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--format", choices=["json","handles","roster"], default="json")
    ap.add_argument("--sqlite", metavar="NEW_FILE")
    args = ap.parse_args()
    if args.limit is not None and args.limit < 1:
        ap.error("limit 必须为正整数")
    rows = select(args.track,args.priority,args.linked_only,args.query,args.limit)
    if args.sqlite:
        export_db(rows,args.sqlite)
        return
    if args.format=="handles":
        rows = [r["handle"] for r in rows]
    elif args.format=="roster":
        if not (args.priority=="A" or args.linked_only):
            ap.error("导出待复核名单请指定 --priority A 或 --linked-only")
        rows = [dict(id=r["id"],handle=r["handle"], institution=r["listed_affiliation"],
                     verification_url=r["profile_url"],inclusion_reason=f"试采候选 · {r['name']} · {LABELS[r['track']]} · {r['focus']}")
                for r in rows]
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
