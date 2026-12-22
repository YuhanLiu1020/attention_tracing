import json, sqlite3, unittest
from attribution import publish,concepts,refine,second,adjudicate,build
from analysis import pilot
from test_attribution import target,post,refs,p,WHEN

class RefineTests(unittest.TestCase):
    def resolve(self,text,action,judge,quote=None,**kwargs):
        a=post("1","20",text)
        u=p.make_units([a],refs([a]))[0][0]
        v=target(action=action,evidence_quote=quote or text,**kwargs)
        return refine.resolve(u,dict(v,source='second',at=WHEN),([judge,0,v['surface'],text],WHEN),0)
    def test_action_evidence(self):
        row=self.resolve("Their service uses vLLM for inference.","adopt","discuss")
        self.assertEqual((row['verdict'],row['action'],row['strength']),('eligible','discuss',1))
        self.assertEqual(self.resolve("We use vLLM for inference.","discuss","discuss")['action'],'adopt')
        for q in ["If we use vLLM it could be faster.", "They tested vLLM.","We did not use vLLM.","We hope to use vLLM."]:
            self.assertEqual(self.resolve(q,"adopt","discuss")['action'],'discuss')
        self.assertEqual(self.resolve("We use vLLM.","adopt","adopt",role='context')['verdict'],'excluded')
        self.assertNotEqual(self.resolve("A great idea!","build","discuss","We built vLLM.")['verdict'],'eligible')
    def test_kind(self):
        for k in ('benchmark','dataset'):second.check(dict(targets=[target(kind=k)]))
        self.assertEqual(refine.typed(target(kind='paper',name='ProgramBench',surface='programbench'))['kind'],'benchmark')
        self.assertEqual(refine.typed(target(kind='model',name='Claude Code',surface='Claude Code'))['kind'],'product')
    def test_concepts(self):
        def key(name,kind='topic'):
            r=dict(canonical=name,kind=kind,sector='reasoning',leaf='reasoning',verdict='eligible')
            concepts.normalize(r)
            return r['concept_id']
        self.assertEqual(key('LRMs'),key('Large Reasoning Model'))
        self.assertEqual(key('proactive bug discovery','problem'),key('proactive bug finding'))
        self.assertNotEqual(key('theorem proving'),key('automated theorem proving'))
        self.assertNotEqual(key('KV cache sharing'),key('KV cache compression'))
        self.assertNotEqual(key('test-time compute scaling'),key('reinforcement learning'))
    def test_judge_validation(self):
        task=adjudicate.judge(dict(unit_id='1',author=[dict(author_text='x')]),[target(),target()])
        for bad in ([[0,'context']],[[0,'context'],[0,'mention']],[[1,'bad'],[0,'mention']]):
            with self.assertRaises(ValueError):task[2]({'rows':bad})
    def test_trigger(self):
        r=dict(observed_weeks=4,dimension='entity',active_authors=4,breadth=2,conversations=2,non_own=1,breadth_delta=2,momentum=.1)
        self.assertTrue(pilot.trigger(r))
        for k,v in [('observed_weeks',3),('breadth',1),('conversations',1),('non_own',0),('dimension','subsector'),('momentum',.01)]:
            self.assertFalse(pilot.trigger(dict(r,**{k:v})))

    def test_sql_share_is_equal_weight(self):
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        db.execute('CREATE TABLE daily_focus(first_at,dimension,researcher_id,focus_id,label)')
        for author,events in [('a','xxxy'),('b','y')]:
            db.executemany("INSERT INTO daily_focus VALUES ('2026-12-20','entity',?,?,?)",[(author,t,t) for t in events])
        for dt in ('2026-12-13','2026-12-06','2026-11-29','2026-11-22','2026-11-15'):
            db.execute("INSERT INTO daily_focus VALUES (?,'entity','b','x','x')",(dt,))
        x,y=list(db.execute(pilot.SQL,dict(day='2026-12-20')))
        self.assertEqual((x['share'],x['baseline'],x['breadth'],y['share']),(.375,1,1,.625))
        db.close()

@unittest.skipUnless(publish.DB.exists() and publish.WINDOW=='2026-09-22_2026-12-21','No pilot snapshot')
class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(publish.DB.as_uri()+'?mode=ro',uri=True)
        self.db.row_factory=sqlite3.Row
    def tearDown(self):self.db.close()
    def test_pilot(self):
        db=self.db
        for r in db.execute("SELECT * FROM decisions JOIN units USING(unit_id) WHERE verdict IN ('eligible','proposed')"):
            text=json.loads(r['payload'])['author'][r['part']]['author_text']
            self.assertEqual(text[r['quote_start']:r['quote_end']],r['evidence_quote'])
            self.assertIn(r['surface'],r['evidence_quote'])
            self.assertEqual(r['role'],'focus')
            self.assertNotEqual(r['action'],'mention')
        for r in db.execute("SELECT * FROM focus_mapping"):
            self.assertIn(r['event_id'],json.loads(r['evidence_events']))
        self.assertEqual([x[0] for x in db.execute("SELECT action FROM mapping WHERE canonical='SGLang' ORDER BY created_at")],['discuss','adopt'])
        self.assertEqual(db.execute("SELECT action FROM mapping WHERE canonical='Siren'").fetchone()[0],'discuss')
        self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
    def test_replay(self):
        day='2026-12-20T23:59:59Z'
        self.assertFalse(publish.snapshot(self.db,day,'observed'))
        rows=publish.snapshot(self.db,'2026-11-18T23:59:59Z')
        self.assertTrue(rows)
        self.assertTrue(all(r['evidence_at']<='2026-11-18T23:59:59Z' for r in rows))
        self.assertEqual(len({r['handle'] for r in rows if r['label']=='Gemini 4 Neon'}),2)
        self.assertEqual(len(publish.snapshot(self.db,day)),self.db.execute('SELECT count(*) FROM focus_mapping').fetchone()[0])
