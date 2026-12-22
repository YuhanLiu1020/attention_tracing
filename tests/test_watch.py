import sqlite3
import unittest
from analysis.watch import Watch,evaluate
from analysis.daily import Rule,advance,configure
from analysis.monitor import comparison
from replay_engine import mock_events

class WatchTests(unittest.TestCase):
    def test_thin_window_and_prior_alert(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        configure(db,'observed','2026-01-01',Rule(min_breadth=100))
        mock_events(db)
        advance(db,'2026-01-19')
        gate=Watch.load()
        log=evaluate(db,gate,'2026-01-18','2026-01-19')
        self.assertEqual([r['status'] for r in log],['suppressed','emitted'])
        self.assertEqual(log[0]['previous_watch'],'2026-01-17')
        db.execute('UPDATE attention_metrics_daily SET active_authors=2')
        self.assertEqual(evaluate(db,gate,'2026-01-17','2026-01-19'),[])

    def test_avoid_double_delivery(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        configure(db,'observed','2026-01-01',Rule())
        mock_events(db)
        advance(db,'2026-01-19')
        rows=evaluate(db,Watch.load(),'2026-01-17','2026-01-19')
        self.assertEqual([r['status'] for r in rows],['escalated','suppressed','escalated'])

    def test_zero_support_is_not_agreement(self):
        days=[dict(target_date=f'2026-01-{i:02}',current_authors=2,baseline_authors=3) for i in range(1,18)]
        def sample(topic):
            return dict(days=days,watch=[],points=[dict(target_date='2026-01-17',topic=topic,topic_id=topic,
                                                       mean_share=1,baseline_share=.1)])
        self.assertEqual(comparison(sample('x'),sample('y'))['overlap'],0)
        self.assertEqual(comparison(sample('x'),sample('x'))['overlap'],1)
        days[-1]['current_authors']=1
        self.assertIsNone(comparison(sample('x'),sample('x'))['overlap'])

