from collections import Counter
import sqlite3
import unittest

from analysis.daily import Rule, advance, configure
from scale160.panel import groups
from scale160.quality import assess
from scale160.study import hits
from scale160.validation import candidates, grade


class Study(unittest.TestCase):
    def test_sample_stage(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        configure(db,"published","2026-01-01",Rule())
        db.execute("CREATE VIEW attention_audit AS SELECT * FROM attention_metrics_daily")
        self.assertEqual(list(candidates(db)), [])

    def test_panel(self):
        members = groups()
        self.assertEqual(len({p["id"] for p in members}), 160)
        self.assertEqual(Counter(p["arm"] for p in members),dict(A=80,B=80))
        self.assertEqual(Counter(p["cohort"] for p in members if p["arm"]=="A"),
                         dict(panel=25,reserve=14,pool=41))

    def example(self, shared=True, same=False):
        rows = [dict(researcher_id=str(i),tweet_id=str(i),post_date="2026-01-0"+str(i),
                     conversation_id=str(i),event_id=str(i)) for i in (1,2)]
        posts = {str(i):dict(tweet_id=str(i),author_text="We trained the model with data set "+str(1 if same else i),
                             quoted_id="123" if shared else None) for i in (1,2)}
        return assess(rows,posts)

    def test_shared(self):
        m=self.example()
        self.assertEqual((m["quality"],m["independent_proxy"],m["active_days"]),("event",1,2))
        self.assertEqual(m["events"][0]["distinct_commenters"],2)

    def test_copy(self):
        m=self.example(same=True)
        self.assertEqual(m["quality"],"shared")
        self.assertEqual(m["independent_proxy"],0)

    def test_topic(self):
        m=self.example(shared=False)
        self.assertEqual((m["quality"],m["conversations"],m["independent_proxy"]),("topic",2,2))

    def test_7day_cutoff(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        configure(db,"published","2026-01-01",Rule(),current_days=7)
        with self.assertRaises(ValueError):
            configure(db,"published","2026-01-01",Rule())
        for i in (1,14,15,21,22):
            d=f"2026-01-{i:02}"
            t=d+"T12:00:00Z"
            db.execute("INSERT INTO attributions VALUES ("+",".join(["?"]*22)+")",
                (str(i),"r","h",str(i),str(i),d,t,t,t,t,"p","Topic","t","Term","topic","discuss","q","q","url",0,"hash",1))
        advance(db,"2026-01-21")
        r=db.execute("SELECT period,count(*) FROM attention_votes_daily WHERE target_date='2026-01-21' GROUP BY period")
        self.assertEqual(dict(r),dict(current=2,baseline=2))
        self.assertEqual(db.execute("SELECT baseline_state FROM attention_metrics_daily ORDER BY target_date DESC LIMIT 1").fetchone()[0],"ready")

    def test_review_and_unknown(self):
        items=[dict(id="1",predicted=False,stratum="near")]
        labels=[dict(id="1",truth=None)]
        self.assertIsNone(grade(items,labels)["signal_sample"]["recall"])
        labels[0].update(truth=True, reviewer="test",reason="test",stage="attribution")
        self.assertEqual(grade(items,labels)["error_stages"],{"attribution":1})

    def test_two_way(self):
        def alert(d):
            return dict(topic_id="p",topic="T",target_date=d)
        a=dict(alerts=[alert("2026-01-01"),alert("2026-01-07")])
        b=dict(alerts=[alert("2026-01-03")])
        self.assertEqual([len(r["hits"]) for r in hits(a,b,"alerts")],[1,0])
        self.assertEqual(len(hits(b,a,"alerts")),1)

