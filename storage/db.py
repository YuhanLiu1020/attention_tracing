import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def utc(value=None):
    dt = datetime.now(timezone.utc) if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("时间戳须带 UTC 偏移量")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def connect(path):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript((ROOT / "sql/schema.sql").read_text())
    registry = read_json(ROOT / "config/topics.json")
    with db:
        for item in registry["topics"] + registry["entities"]:
            db.execute("INSERT OR IGNORE INTO targets VALUES (?,?,?,?,?)",
                       (item["id"], item["name"], item.get("type","topic"),
                        item.get("sector"), registry["version"]))
            db.executemany("INSERT OR IGNORE INTO target_aliases VALUES (?,?)",
                           [(item["id"], name) for name in item["aliases"]])
    return db
