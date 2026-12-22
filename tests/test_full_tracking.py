from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import sqlite3

from tracking import source
from tracking.publish import assemble


class Boundaries(TestCase):
    def test_not_allowed_to_close_today(self):
        with TemporaryDirectory() as tmp, mock.patch.object(source,"DATA",Path(tmp)), \
                mock.patch.object(source,"approved",return_value=[]), \
                mock.patch.object(source,"current_day",return_value=source.STOP), \
                mock.patch.object(source.timeline,"run") as fetch:
            with self.assertRaises(ValueError):
                source.capture(source.STOP,False,4)
            fetch.assert_not_called()

    def test_incomplete_does_not_commit(self):
        person=dict(user_id="1",id="xid_1",cohort="panel",handle="one",name="One",split="full",
                    stratum="test",affiliation="",collectable=True,focus="",x_url="")
        state=dict(user_id="1",pages=0,outcome="interrupted")
        with TemporaryDirectory() as tmp, mock.patch.object(source,"DATA",Path(tmp)), \
                mock.patch.object(source,"approved",return_value=[person]), \
                mock.patch.object(source.timeline,"run",return_value=[state]):
            with self.assertRaises(SystemExit):
                source.capture("2026-01-01",False,1)
            self.assertFalse(list(Path(tmp).rglob("batch.json")))

    def test_preview_isolated(self):
        row=dict(tweet_id="1",created_at=source.STOP+"T00:00:00Z")
        batch=dict(preview=True,day=source.STOP,posts=[row])
        posts,profiles,_=assemble({},source.STOP,batch)
        self.assertEqual(len(posts),1)
        self.assertNotIn(source.LIVE,profiles)
        with self.assertRaises(ValueError):
            assemble(posts,source.STOP,batch)
        with self.assertRaises(ValueError):
            assemble({},source.STOP,dict(batch,preview=False))


class FullResults(TestCase):
    def database(self,width):
        path=source.DATA/"settled"/(width+".sqlite")
        if not path.exists():
            self.skipTest("Needs a full snapshot")
        return closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True))

    def test_combined_votes(self):
        with self.database("3d") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sample").fetchone()[0],160)
            r=db.execute("""SELECT breadth,active_authors,strong_votes,votes,passes
                FROM attention_metrics_daily WHERE target_date='2026-10-23' AND topic='Training Data'""")
            self.assertEqual(r.fetchone(),(4,13,1,4,0))

    def test_time_and_cooldown(self):
        with self.database("7d") as db:
            rows=db.execute("""SELECT status FROM signals_log WHERE topic='Model Compression'
                AND target_date BETWEEN '2026-11-06' AND '2026-11-08' ORDER BY target_date""")
            self.assertEqual([r[0] for r in rows],["emitted","suppressed","suppressed"])
        with self.database("observed") as db:
            self.assertEqual(db.execute("SELECT count(*) FROM attention_votes_daily WHERE target_date<?",
                                        (source.STOP,)).fetchone()[0],0)

    def test_full_panel_watch_gate(self):
        with self.database("3d") as db:
            rows = db.execute("""SELECT w.status, m.breadth, m.mean_share-m.baseline_share
                FROM watch_log w JOIN attention_metrics_daily m USING(target_date,topic_id)
                WHERE w.target_date<?""",(source.STOP,)).fetchall()
            self.assertEqual(sum(s=="emitted" for s,_,_ in rows),30)
            self.assertEqual(sum(s=="suppressed" for s,_,_ in rows),17)
            self.assertTrue(all(n>=3 and delta>=0.10 for _,n,delta in rows))

    def test_preview_does_not_rewrite_history(self):
        for name in ("3d","7d","observed","pit3d","pit7d"):
            path=source.DATA/"provisional"/(name+".sqlite")
            if not path.exists():
                self.skipTest("Needs a provisional snapshot")
            with self.database(name) as db:
                db.execute("ATTACH DATABASE ? AS preview",(path.as_uri()+"?mode=ro",))
                for table in ("daily_runs","attention_metrics_daily","signals_log","watch_log"):
                    for left,right in (("main","preview"),("preview","main")):
                        r=db.execute(f"""SELECT * FROM {left}.{table} WHERE target_date<?
                            EXCEPT SELECT * FROM {right}.{table} WHERE target_date<?""",
                            (source.STOP,source.STOP))
                        self.assertIsNone(r.fetchone(),(table,name,left))

