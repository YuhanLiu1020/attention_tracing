"""Offline smoke test of the real collection parser, V4 gates, store and replay."""
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from collection import history, timeline
from storage.db import connect
from .tree import increment as inc
from .tree.consolidate import CACHE, DEST, BASE
from .prepare import ROOT, load, write_json, WINDOW

QUOTE = "Speculative decoding speeds up inference."
STAMP = "2026-01-02T00:00:00Z"


class Fixtures:
    """Only the external model is replaced. Its output goes through real validators."""

    def fill(self, tasks):
        for path, body, validate in tasks:
            stage = path.parent.name
            if stage == "incoming-v4":
                anchors = json.loads(body["messages"][-1]["content"])["ANCHORS"]
                if "Speculative Decoding" not in anchors:
                    raise ValueError("Demo anchor not retrieved")
                obj = dict(targets=[dict(part=0,kind="topic",surface="Speculative decoding",
                    name="speculative decoding",sector="infra",leaf="inference_engine",
                    role="focus",action="discuss",stance="neutral",relation="unknown",
                    evidence_quote=QUOTE,ref=-1)])
            elif stage == "checks":
                obj = {"rows":[[0,"discuss",0,"Speculative decoding",QUOTE]]}
            elif stage == "increment-links":
                obj = {"rows":[[0,"MERGE","Inference Efficiency","Speculative Decoding",""]]}
            else:
                raise ValueError(stage)
            validate(obj)
            write_json(path,dict(at=STAMP,decision=obj,synthetic=True))
        return set()


def run():
    if WINDOW!="2026-01-01_2026-01-01_demo":
        raise ValueError("Use python3 -m attribution demo")
    person=dict(user_id="1",id="xid_1",handle="demo",name="Synthetic",split="demo",cohort="panel",
                focus="ML",stratum="infra",collectable=True,affiliation="Example",x_url="")
    shutil.copytree(ROOT/"attribution/starter",BASE,dirs_exist_ok=True)
    write_json(BASE/"sample.json",[dict(user_id="1",seed_role="researcher")])
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)/"synthetic"
        write_json(folder/"panel.json",[person])
        manifest=history.panel_snapshot(folder/"panel.json",folder,"2026-01-01T00:00:00Z",STAMP)
        post=dict(id="9999",author=dict(id="1"),text=QUOTE,
                  created_timestamp=int(datetime(2026,1,1,12,tzinfo=timezone.utc).timestamp()))
        page=dict(cursor=None,collected_at=STAMP,response=dict(code=200,results=[post]))
        timeline.atomic(folder/"1/00000.json.gz",gzip.compress(json.dumps(page).encode()))
        states=timeline.run(folder,[person],manifest['start'],5,1,True)
        db=connect(folder/"demo.sqlite")
        try:
            history.load(db,folder,manifest,states,folder/"out")
        finally:
            db.close()
        posts=load(folder/"out/posts.json")
    if not (CACHE/"state.json").exists() and not (CACHE/"pending.json").exists():
        write_json(CACHE/"state.json",dict(seen=[],additions=[],new_roots=[]))
    inc.rebuild()
    for _ in range(2):
        state=inc.state()
        raw=inc.from_posts(posts,load(BASE/"sample.json"),set(state["seen"]))
        inc.ingest(raw,state,Fixtures())
    db=sqlite3.connect(CACHE/"attribution.sqlite")
    try:
        if db.execute("SELECT count(*) FROM lineage").fetchone()[0]!=1:
            raise ValueError("Demo lineage mismatch")
    finally:
        db.close()
    print("离线演示通过：1 条合成帖子，1 条证据，重复提交新增 0。",DEST/"index.html")

