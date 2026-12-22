from contextlib import closing, ExitStack
import sqlite3
from unittest import TestCase

from analysis import daily, watch
from tracking import pit, publish, source


class PublicationReplay(TestCase):
    def test_cross_day_unit_waits_for_last_post(self):
        start, end = "2026-09-22", "2026-09-23"
        post = dict(researcher_id="author", created_at=start+"T21:00:00Z", url="test",
                    author_text="Training data", collected_at="2026-12-21T01:00:00Z")
        row = dict(post, tweet_id="1", event_id="evt", handle="one", conversation_id="c",
                   available_at=end+"T00:00:00Z", extracted_at="2026-12-21T02:00:00Z",
                   name="Training Data", surface="data", evidence_quote="Training data",
                   action="discuss", kind="topic")
        with closing(sqlite3.connect(":memory:")) as db:
            daily.configure(db, "published", start, daily.Rule())
            pit.replay([db], [row], {"1":post}, start, end)
            days = db.execute("SELECT target_date FROM attention_votes_daily")
            self.assertEqual([d for (d,) in days], [end])
            fact = db.execute("SELECT post_date,known_at FROM attributions").fetchone()
            self.assertEqual(tuple(fact), (start,row["extracted_at"]))

    def test_truncated_history_matches_full_run(self):
        cutoff = "2026-11-10"
        paths = {w: source.DATA/"settled"/f"pit{w}d.sqlite" for w in (3,7)}
        if not source.BASELINE.exists() or not all(p.exists() for p in paths.values()):
            self.skipTest("Needs a full simulation snapshot")
        rule = daily.Rule(**source.read_json(source.ROOT/"config/attention_rule.json"))
        gate = watch.Watch(**source.read_json(source.ROOT/"tracking/watch.json"))
        posts = {i:p for i,p in source.frozen().items() if p["created_at"][:10] <= cutoff}
        with ExitStack() as stack:
            base = stack.enter_context(closing(daily.readonly(source.BASELINE)))
            dbs = {w:publish.scoring_db(stack,":memory:","published",rule,w) for w in paths}
            pit.replay(dbs.values(),pit.candidates(base,cutoff),posts,source.START,cutoff)
            for width, db in dbs.items():
                publish.calculate(db,posts,cutoff,gate,"simulation")
                db.execute("ATTACH DATABASE ? AS snapshot",(paths[width].as_uri()+"?mode=ro",))
                for table in ("pit_terms","pit_decisions","attention_votes_daily",
                              "attention_edges_daily","attention_metrics_daily","daily_runs",
                              "evidence_quality","watch_log","signals_log","attributions"):
                    day = "substr(available_at,1,10)" if table=="attributions" else "target_date"
                    actual = f"SELECT * FROM main.{table}"
                    expected = f"SELECT * FROM snapshot.{table} WHERE {day}<=?"
                    for left,right in ((actual,expected),(expected,actual)):
                        diff = db.execute(f"{left} EXCEPT {right} LIMIT 1",(cutoff,)).fetchone()
                        self.assertIsNone(diff,(width,table))
                if width == 3:
                    row = db.execute("""SELECT breadth,strong_votes,votes,status FROM watch_log
                        JOIN attention_metrics_daily USING(target_date,topic_id)
                        WHERE target_date=? AND topic='Agent Orchestration'""",(cutoff,)).fetchone()
                    self.assertEqual(tuple(row),(4,1,7,"emitted"))
