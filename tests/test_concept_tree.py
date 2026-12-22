import json
import os
import sqlite3
import unittest
from unittest.mock import patch

from attribution import second
from attribution.tree import incoming, pipeline as p, publish as pub
from attribution.tree.vector import clusters

class ConceptRules(unittest.TestCase):
    def test_lengths_and_options(self):
        for value in ['Fluid Intelligence','3D Object Tracking','Model Self-Verification','KV Cache Memory Growth']:
            self.assertEqual(p.valid(value),value)
        for value in ['LRM','This is a sentence','one two three four five','A/B issues','bad: label','a and b']:
            with self.assertRaises(ValueError):p.valid(value)
        check=p.link([dict(term='Test Label',concept_id='u',name='x',events=[],retrieved=[])],
                     {'ML Systems':{}},{})[2]
        check({'rows':[[0,'NEST','ML Systems','Data Pipeline']]})
        with self.assertRaises(ValueError):check({'rows':[[0,'RELATED','ML Systems','Data Pipeline']]})
        with self.assertRaises(ValueError):check({'rows':[[0,'MERGE','Invalid Parent','Data Pipeline']]})
    def test_promotion(self):
        self.assertTrue(pub.qualify(2,1))
        self.assertTrue(pub.qualify(1,3))
        self.assertFalse(pub.qualify(1,2))
        events=[dict(event_id=str(i),researcher_id='r',handle='u',conversation_id=cid,
                     available_at=str(i),created_at=str(i)) for i,cid in enumerate('aabc')]
        row=dict(parent_id='p',term_id='t',standard='Fluid Intelligence',parent='Machine Intelligence',events=events)
        nodes,m=pub.rollup([row],'term',{'Machine Intelligence':{'cn':'机器智能'}},{})
        self.assertEqual((nodes[0]['threshold_at'],len(m)),('3',3))
        self.assertEqual(m[0]['event_ids'],['0','1'])
    def test_clusters(self):
        vectors={1:{'x':1},2:{'x':1},3:{'y':1},4:{'y':1}}
        self.assertEqual(clusters(vectors,2),[[1,2],[3,4]])
        self.assertEqual(clusters(dict(reversed(list(vectors.items()))),2),[[1,2],[3,4]])
    def test_collision(self):
        item=dict(name='thing',status='candidate',first_at='0',term='Bad Alias',concept_id='x',proposal=['MERGE','Agent Evaluation','Bad Alias'])
        with self.assertRaises(ValueError):
            pub.finalize({'a':item},p.parents(),{'Bad Alias':'AI Safety'},{})
    def test_split_invalid(self):
        obj={'targets':[{},dict(part=0,kind='topic',surface='RL',name='Reinforcement Learning',sector='reasoning',
             leaf='reinforcement_learning',role='focus',action='discuss',stance='neutral',relation='unknown',evidence_quote='RL works',ref=-1)]}
        result=incoming.partition(obj)
        self.assertEqual(len(result['targets']),1)
        self.assertEqual(result['invalid'],[{}])

@unittest.skipUnless((p.CACHE/'attribution.sqlite').exists(),'Needs a built V3')
class Snapshot(unittest.TestCase):
    def test_coverage(self):
        db=sqlite3.connect((p.CACHE/'attribution.sqlite').as_uri()+'?mode=ro',uri=True)
        items=p.sources()
        try:
            self.assertFalse(list(db.execute('pragma foreign_key_check')))
            self.assertEqual(db.execute('pragma integrity_check').fetchone()[0],'ok')
            self.assertEqual({r[0] for r in db.execute('select concept_id from crosswalk')},set(items))
            original={e['event_id']:e['evidence_quote'] for x in items.values() for e in x['events']}
            self.assertEqual(dict(db.execute('select event_id,evidence_quote from lineage')),original)
            for level in ('term','parent'):
                events=[x for r in db.execute(f'select event_ids from {level}_mapping') for x in json.loads(r[0])]
                self.assertCountEqual(events,list(original))
                for r in db.execute(f'select name from {level}s'):p.valid(r[0])
            names=dict(db.execute("select original,term from lineage"))
            if 'theorem proving' in names and 'automated theorem proving' in names:
                self.assertNotEqual(names['theorem proving'],names['automated theorem proving'])
        finally:db.close()
    def test_retrieval(self):
        unit=dict(unit_id='sample',author=[dict(tweet_id='1',author_text='We studied fluid intelligence.')],context=[])
        path=p.OUTPUT/'anchors.json'
        with patch.dict(os.environ,{'ATTR_ANCHORS':str(path)}):
            job=second.recheck(unit)
        req=json.loads(job[1]['messages'][1]['content'])
        self.assertEqual(len(req['ANCHORS']),7)
        if 'Fluid Intelligence' in p.load(path):self.assertIn('Fluid Intelligence',req['ANCHORS'])
        self.assertNotIn('ANCHORS',json.loads(second.recheck(unit)[1]['messages'][1]['content']))
