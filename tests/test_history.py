from contextlib import redirect_stdout
from datetime import datetime
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from collection import history as h, timeline as t
from storage.db import connect

A="2026-09-22T00:00:00Z"
B="2026-12-21T00:00:00Z"
SEEN="2026-12-21T03:00:00Z"
PERSON=dict(user_id="21",id="xid_21",handle="researcher",name="Example",affiliation="Lab",
            split="validation",stratum="agents",focus="ML",x_url="https://x.com/researcher",
            collectable=True,cohort="panel")

def post(i,at=A,author="21",**attrs):
    return dict(id=str(i),author={"id":author},text="sample "+str(i),
                created_timestamp=int(datetime.fromisoformat(at.replace("Z","+00:00")).timestamp()),**attrs)

def page(rows,cursor=None,more=None):
    return dict(cursor=cursor,collected_at=SEEN,response={"code":200,"results":rows,"cursor":{"bottom":more}})

class History(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.folder=self.path/"test"
        self.db=connect(self.path/"history.sqlite")
        self.addCleanup(self.db.close)
        self.panel=self.path/"panel.json"
        self.panel.write_text(json.dumps([PERSON]))
        self.m=h.panel_snapshot(self.panel,self.folder,A,B)

    def walk(self,offline=False,limit=25):
        return t.walk(self.folder,PERSON,A,limit,threading.Event(),offline)

    def load(self,state):
        with redirect_stdout(io.StringIO()):
            return h.load(self.db,self.folder,self.m,[state],self.path/"out")

    def test_window(self):
        self.assertEqual(h.window(90,"2026-12-21"),(A,B))
        self.assertEqual(t.published({"created_at":"Tue Sep 22 08:00:00 +0800 2026"}),A)
        with self.assertRaises(ValueError):
            t.published(post(1,created_at="Tue Sep 22 08:00:01 +0800 2026"))

    def test_archive_and_resume(self):
        old="2026-09-21T23:59:59Z"
        one=page([post(1,old),post(2),post(3,B),post(4,author="9"),
                  post(5,reposted_by={"id":"21"}),post(6,replying_to={"status":"19"})],more="a")
        two=page([post(2),post(7,quote={"id":"27","text":"separate"})],"a","b")
        with patch.object(t,"fetch",side_effect=[one,RuntimeError("timeout")]),patch.object(t.time,"sleep"):
            first=self.walk()
        self.assertEqual(first["outcome"],"interrupted")
        self.assertEqual(self.load(first)["unique_posts"],2)
        with patch.object(t,"fetch",side_effect=[two,page([post(8,old)],"b","c"),page([post(9,old)],"c","d")]) as fetch,patch.object(t.time,"sleep"):
            second=self.walk()
            self.assertEqual(fetch.call_args_list[0].args[1],"a")
        self.assertEqual(second["outcome"],"crossed_start")
        result=self.load(second)
        self.assertEqual(result["unique_posts"],3)
        self.assertEqual(result["post_types"],{"original":1,"reply":1,"quote":1})
        with patch.object(t,"fetch",side_effect=AssertionError("network")):
            self.assertEqual(self.load(self.walk(True))["new"],0)
        rows=self.db.execute("select * from historical_posts order by tweet_id").fetchall()
        self.assertEqual([r["tweet_id"] for r in rows],["2","6","7"])
        self.assertEqual(rows[0]["created_at"],A)
        self.assertEqual(rows[0]["collected_at"],SEEN)
        self.assertEqual(rows[1]["reply_to_id"],"19")
        self.assertEqual(rows[2]["author_text"],"sample 7")
        self.assertEqual(rows[2]["quoted_id"],"27")
        self.assertFalse(self.db.execute("pragma foreign_key_check").fetchall())

    def test_empty_loop_limits(self):
        with patch.object(t,"fetch",return_value=page([],more=None)),patch.object(t.time,"sleep"):
            self.assertEqual(self.walk()["outcome"],"empty")
        self.assertEqual(self.load(self.walk(True))["unique_posts"],0)
        self.folder=self.path/"loop"
        with patch.object(t,"fetch",side_effect=[page([post(7)],more="x"),page([post(8)],"x","x")]),patch.object(t.time,"sleep"):
            self.assertEqual(self.walk(limit=1)["outcome"],"page_cap")
            self.assertEqual(self.walk()["outcome"],"cursor_loop")

    def test_duplicate_body_conflict(self):
        bad=post(1)
        bad["text"]="edited"
        with patch.object(t,"fetch",return_value=page([post(1),bad])),patch.object(t.time,"sleep"):
            self.assertEqual(self.load(self.walk())["errors"],1)
        self.assertEqual(self.db.execute("SELECT author_text FROM tweets").fetchone()[0],"sample 1")

    def test_overlapping_runs(self):
        # The same publication is fetched a day later along with a new post.
        source=page([post(12,"2026-12-20T22:12:00Z")])
        with patch.object(t,"fetch",return_value=source),patch.object(t.time,"sleep"):
            self.assertEqual(self.load(self.walk())["new"],1)
        self.folder=self.path/"next"
        self.m=h.panel_snapshot(self.panel,self.folder,"2026-12-20T00:00:00Z","2026-12-22T00:00:00Z")
        next_page=page(source["response"]["results"]+[post(13,"2026-12-21T22:11:59Z")])
        next_page["collected_at"]="2026-12-22T03:00:00Z"
        with patch.object(t,"fetch",return_value=next_page),patch.object(t.time,"sleep"):
            result=self.load(self.walk())
        self.assertEqual((result["unique_posts"],result["new"]),(2,1))
        saved=self.db.execute("select created_at,collected_at,last_seen_at from tweets where id='12'").fetchone()
        self.assertEqual(tuple(saved),("2026-12-20T22:12:00Z",SEEN,next_page["collected_at"]))
        self.assertEqual(self.db.execute("select count(*) from tweets").fetchone()[0],2)
        self.assertEqual(self.db.execute("select count(*) from history_posts").fetchone()[0],3)

    def test_freeze(self):
        self.panel.write_text("[]")
        self.assertEqual(h.panel_snapshot(self.panel,self.folder,A,B),self.m)
        with self.assertRaises(ValueError):h.panel_snapshot(self.panel,self.path/"other",A,B)

if __name__=="__main__": unittest.main()
