import json
import os
import sqlite3
import unittest
from unittest.mock import patch

from analysis.daily import Rule, advance, configure, decision, put, verified
from analysis.briefs import brief, send
from analysis.tuning import compare
from replay_engine import mock_events


class Attention(unittest.TestCase):
    def db(self,mode="observed",rule=Rule()):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        configure(db,mode,"2026-01-01",rule)
        return db

    def event(self,db,idx,day,author,topic,action="discuss",conversation=None,delay=None,available=None):
        def ts(d):return f"2026-01-{d:02d}T00:00:00Z"
        q="my evidence "+topic
        r=dict(event_id=str(idx),researcher_id=author,handle=author,conversation_id=conversation or str(idx),
               tweet_id=str(idx),created_at=ts(day),available_at=ts(available or day),
               extracted_at=ts(delay or day),linked_at=ts(delay or day),parent_id=topic,parent=topic,
               term_id=topic,term=topic,kind="topic",action=action,evidence_quote=q,surface=topic,
               url="https://example.invalid/"+str(idx))
        src=dict(r,author_text="test: "+q,collected_at=ts(delay or day))
        put(db,verified(r,src,ts(delay or day)))
        return r,src

    def metric(self,db,day="2026-01-17",topic="X"):
        return db.execute("SELECT * FROM attention_metrics_daily WHERE target_date=? AND topic_id=?",
                          (day,topic)).fetchone()

    def test_future_cannot_win_and_inactive_users_not_counted(self):
        db=self.db()
        self.event(db,1,1,"a","X")
        self.event(db,2,14,"b","Y")
        self.event(db,3,15,"a","X",conversation="one")
        self.event(db,4,16,"a","X","experiment",conversation="one")
        self.event(db,5,17,"a","Y","adopt")
        self.event(db,6,17,"b","Y","build")
        self.event(db,7,18,"a","X","build",conversation="one")
        self.event(db,8,17,"c","X","build",delay=18)
        self.event(db,9,16,"c","Future",available=18)
        advance(db,"2026-01-17")
        m=self.metric(db)
        self.assertEqual((m["breadth"],m["votes"],m["active_authors"]),(1,1,2))
        self.assertAlmostEqual(m["mean_share"],(2/5)/2)
        self.assertEqual(m["baseline_share"],.5)
        self.assertEqual(m["strong_ratio"],1)
        self.assertIsNone(self.metric(db,topic="Future"))
        advance(db,"2026-01-18")
        self.assertEqual(self.metric(db,"2026-01-18")["breadth"],2)
        self.assertEqual(dict(m),dict(self.metric(db)))

    def test_no_future_sources_in_published_mode(self):
        db=self.db("published")
        self.event(db,1,17,"a","X",delay=23)
        self.event(db,2,17,"b","X",available=18)
        advance(db,"2026-01-17")
        self.assertEqual(self.metric(db)["breadth"],1)

    def test_same_thread_across_windows_counts_once(self):
        db=self.db()
        self.event(db,1,14,"a","X",conversation="z")
        self.event(db,2,15,"a","X","build",conversation="z")
        self.event(db,3,13,"b","Y")
        advance(db,"2026-01-17")
        m=self.metric(db)
        self.assertEqual((m["baseline_breadth"],m["baseline_state"],m["passes"]),(0,"new_topic",0))
        self.assertIsNone(m["momentum"])

    def test_personal_normalization(self):
        db=self.db()
        for i in range(1,21):self.event(db,i,16,"a","X")
        self.event(db,21,16,"b","Y")
        advance(db,"2026-01-17")
        self.assertEqual(self.metric(db)["mean_share"],.5)
        self.assertEqual(self.metric(db)["votes"],20)

    def test_three_gates_and_warmup(self):
        for rule,result in [(Rule(),1),(Rule(min_breadth=4),0),(Rule(min_momentum=4),0),
                            (Rule(min_strong=.8),0)]:
            db=self.db(rule=rule)
            mock_events(db)
            advance(db,"2026-01-17")
            m=self.metric(db,topic="Inference")
            self.assertEqual(m["passes"],result)
            self.assertEqual(m["new_authors"],2)
            self.assertEqual(m["upgraded_authors"],1)
            self.assertEqual(self.metric(db,"2026-01-16","Inference")["baseline_state"],"warmup")

    def test_equal_thresholds(self):
        db=self.db()
        for i in range(6):self.event(db,i,3,str(i),"X" if i==0 else "Y")
        for i in range(10):self.event(db,10+i,17,str(i%3),"X","adopt" if i<3 else "discuss")
        for i in range(3,9):self.event(db,30+i,17,str(i),"Y")
        advance(db,"2026-01-17")
        m=self.metric(db)
        self.assertEqual((m["breadth"],m["momentum"],m["strong_ratio"],m["passes"]),(3,2,.3,1))

    def test_replay_is_identical_to_daily(self):
        a,b=self.db(),self.db()
        for db in (a,b):mock_events(db)
        advance(a,"2026-01-19")
        advance(b,"2026-01-17")
        advance(b,"2026-01-19")
        self.assertEqual(advance(b,"2026-01-19"),0)
        for table in ("attention_edges_daily","attention_metrics_daily","signals_log"):
            sql=f"SELECT * FROM {table} ORDER BY rowid"
            self.assertEqual(list(a.execute(sql)),list(b.execute(sql)))
        log=list(a.execute("SELECT * FROM signals_log ORDER BY target_date"))
        self.assertEqual([m["reason"] for m in log],["first","cooldown","accelerated"])
        self.assertEqual(log[-1]["previous_alert"],"2026-01-17")
        self.assertEqual(len(json.loads(log[0]["evidence_json"])),4)
        self.assertEqual(decision("2026-01-22",2,("2026-01-17",3),Rule()),("emitted","expired"))

    def test_reject_invalid_evidence_and_rule_change(self):
        db=self.db()
        r,src=self.event(db,1,4,"a","X")
        for change in [dict(author_text="not the source"),dict(researcher_id="b"),dict(url="bad")]:
            with self.assertRaises(ValueError):verified(r,dict(src,**change),r["created_at"])
        with self.assertRaises(ValueError):configure(db,"published","2026-01-01",Rule())

    def test_delivery_retries_without_duplicate_success(self):
        db=self.db()
        mock_events(db)
        advance(db,"2026-01-17")
        content=brief(db,"2026-01-17","demo")
        self.assertIn("新增关注",content)
        self.assertIn("强度跃升",content)
        with patch.dict(os.environ,ATTENTION_WEBHOOK_URL="https://example.invalid/test"),patch("analysis.briefs.HTTPSConnection") as mock:
            response=mock.return_value.getresponse.return_value
            response.status=503
            with self.assertRaises(RuntimeError):send(db,"2026-01-17",content,"demo")
            response.status=200
            self.assertTrue(send(db,"2026-01-17",content,"demo"))
            self.assertFalse(send(db,"2026-01-17",content,"demo"))
            self.assertEqual(mock.return_value.request.call_count,2)

    def test_labeled_sweep(self):
        try:import pandas as pd
        except ImportError:self.skipTest("optional pandas")
        db=self.db()
        mock_events(db)
        advance(db,"2026-01-19")
        metrics=pd.read_sql_query("SELECT * FROM attention_metrics_daily",db)
        labels={("2026-01-17","Inference"):1,("2026-01-19","Inference"):0}
        frame=compare(pd,metrics,"2026-01-17",{"min_breadth":[3,15]},labels)
        self.assertEqual(frame.iloc[0].alerts,2)
        self.assertAlmostEqual(frame.iloc[0].f1,2/3)
        with self.assertRaises(ValueError):compare(pd,metrics,"2026-01-17",{},{})

if __name__=="__main__":unittest.main()

