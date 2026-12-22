import json,sqlite3,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from attribution.tree import clean,increment,incoming,consolidate,registry
from attribution.tree.naming import title,canonical_key,same_node
from attribution.tree.pipeline import load
from attribution.tree.consolidate import BASE,CACHE,DEST

class Rules(unittest.TestCase):
    def test_style(self):
        for v in ['test time compute scaling','TEST – TIME compute   scaling','Test-Time Compute Scaling']:
            self.assertEqual(title(v),'Test-Time Compute Scaling')
            self.assertEqual(canonical_key(v),'testtimecomputescaling')
        self.assertEqual(title('ai-assisted formal methods'),'AI-Assisted Formal Methods')
        self.assertEqual(title('rlhf for llm agents'),'RLHF for LLM Agents')
        self.assertEqual(title('VLA  model'),'VLA Model')
        self.assertEqual(title('a.i. agents'),'AI Agents')
        self.assertEqual(canonical_key('AI. AGENTS'),'aiagents')
        with self.assertRaises(ValueError):title('one two three four five')
    def test_self(self):
        for a,b in [('Agent Harnesses','Agent Harness'),('World Models','world-model'),('coding agents','Coding Agent'),('VLA Policies','vla policy')]:
            self.assertTrue(same_node(a,b))
        self.assertFalse(same_node('AI Safety','AI Safety Evaluation'))
        self.assertFalse(same_node('Software Testing','Software Engineering'))
    def test_gate(self):
        n=dict(terms=3,authors=2,conversations=1)
        self.assertEqual(clean.structural_gate(n,True),[])
        self.assertEqual(clean.structural_gate(dict(n,terms=2),True),['children'])
        self.assertEqual(clean.structural_gate(dict(n,authors=1,conversations=3),True),[])
        self.assertEqual(clean.structural_gate(n,False),['boundary'])
        self.assertEqual(clean.structural_gate(dict(n,authors=1),True),['frequency'])
    def test_overlap(self):
        def a(tid,day):return dict(tweet_id=tid,created_at=day+'T12:00:00Z',collected_at='now',researcher_id='xid_1')
        u=dict(unit_id='u',researcher_id='xid_1',context=[],author=[a('1','2026-12-20'),a('2','2026-12-21'),a('3','2026-12-22')])
        self.assertEqual([x['tweet_id'] for x in increment.unseen([u,u],['2'])[0]['author']],['3'])
        self.assertEqual(increment.unseen([u],['2','3']),[])
    def test_boundary_validation(self):
        validate=consolidate.review_job([[0,'Agent Evaluation','x',[]],[1,'Coding Agents','x',[]]])[2]
        with self.assertRaises(ValueError):validate({'rows':[[0,1,True,'a test'],[1,0,True,'a test']]})
        with self.assertRaises(ValueError):validate({'rows':[[0,0,True,'a test']]})
        self.assertEqual(validate({'rows':[[0,0,True,'keep boundary'],[1,0,True,'same object']]})[1][0],0)
    def test_merged_alias_keeps_direct_mentions(self):
        survivor='Model Architectures'
        alias='Network Architectures'
        bounds=[dict(name=n,target=survivor) for n in (survivor,alias)]
        rows=[dict(parent=alias,term='Network Architecture',standard='Network Architecture',term_id='old')]
        row=clean.prepare(rows,[],bounds)[0][0]
        self.assertTrue(row['is_self_anchor'])
        self.assertEqual(row['standard'],survivor)

    def test_unique_children_gate_and_promotion(self):
        parent='Robot Control'
        bounds=[dict(name=parent,target=parent,definition='Scope',excludes='Exclusions',clear=True)]
        rows=[]
        def export():
            prepared,roots,policy=clean.prepare(rows,[],bounds)
            pn,_,tn,_=clean.summarize(prepared,roots,policy)
            return pn[0],clean.lexicon(pn,tn)
        for i,label in enumerate(['Robot Controls','Motion Planning','Motion-Planning','Force Feedback','Object Tracking']):
            event=dict(event_id=str(i),handle=str(i),researcher_id=str(i),conversation_id=str(i),
                       available_at=str(i),created_at=str(i))
            rows.append(dict(parent=parent,term=label,standard=label,term_id=str(i),operation='NEST',events=[event]))
            if i==3:
                p,v=export()
                self.assertEqual((p['terms'],p['blocked_by'],v),(2,['children'],{}))
        p,v=export()
        self.assertEqual((p['terms'],p['direct_mentions'],p['status']),(3,1,'active'))
        self.assertEqual(set(v),{'robotcontrol','motionplanning'})

    def test_reverse_merge_preserves_published_name(self):
        old=dict(name='Robot Control',definition='Scope',target='Robot Control',reviewed_at='before')
        new=dict(name='Robot Controls',definition='Synonym',target='Robot Controls')
        result={0:(1,True,'same target'),1:(1,True,'scope exclusions')}
        with patch.object(increment,'load',return_value=[]),patch.object(increment.second,'read',return_value=(result,'now')),patch.object(increment.Runner,'fill'):
            reviewed=increment.review_new([old,new],[],increment.Runner)
        self.assertEqual(reviewed['robotcontrols']['target'],old['name'])
        self.assertEqual(reviewed['robotcontrol'],old)
    def test_prompt_clean(self):
        valid=dict(part=0,kind='topic',surface='RLHF',name='rlhf training',sector='reasoning',leaf='post_training',
                   role='focus',action='discuss',stance='neutral',relation='unknown',evidence_quote='RLHF training',ref=-1)
        result=incoming.partition(dict(targets=[valid,dict(valid,kind='model',name='GPT-5.2')]))
        self.assertEqual(result['targets'][0]['name'],'RLHF Training')
        self.assertEqual(result['targets'][1]['name'],'GPT-5.2')
        self.assertEqual(result['targets'][0]['evidence_quote'],'RLHF training')
    def test_blocked_child(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'active_registry.json'
            path.write_text(json.dumps(dict(x=dict(status='candidate'),testterm=dict(name='Test Term',kind='term',status='active',
                parent='Test Parent',definition='known',excludes='other',canonical_key='testterm'))))
            self.assertEqual(registry.read_active(path),{})

@unittest.skipUnless((DEST/'summary.json').exists(),'V4 snapshot required')
class Snapshot(unittest.TestCase):
    def test_active_only(self):
        nodes=load(DEST/'parents.json')
        vocab=registry.read_active(DEST/'active_registry.json')
        self.assertEqual(len(vocab),len(load(DEST/'anchors.json')))
        active={p['name'] for p in nodes if p['status']=='active'}
        for p in nodes:
            self.assertEqual(p['status']=='active',not clean.structural_gate(p,p['boundary_clear']))
            self.assertEqual(p['canonical_key'] in vocab,p['status']=='active')
        for k,r in vocab.items():
            self.assertEqual(k,canonical_key(r['name']))
            self.assertIn(r['parent'],active)
            self.assertEqual(r['name'],title(r['name']))
            if r['kind']=='term':self.assertFalse(same_node(r['name'],r['parent']))
    def test_evidence(self):
        db=sqlite3.connect((CACHE/'attribution.sqlite').as_uri()+'?mode=ro',uri=True)
        try:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(list(db.execute('PRAGMA foreign_key_check')))
            old={e['event_id']:e for r in load(BASE/'crosswalk.json') for e in r['events']}
            new={e['event_id']:e for r in load(DEST/'crosswalk.json') for e in r['events']}
            for k,v in old.items():self.assertEqual(v,new[k])
            self.assertEqual(len(new),db.execute('select count(*) from lineage').fetchone()[0])
            for p,n in db.execute('select parent_id,terms from parents'):
                self.assertEqual(n,db.execute('select count(*) from child_terms where parent_id=?',(p,)).fetchone()[0])
            self.assertEqual(db.execute('select count(*) from direct_mentions').fetchone()[0],load(DEST/'summary.json')['direct_evidence'])
        finally:db.close()
    def test_new_batch_offline(self):
        # Exercise post -> unit -> verified decision -> same-name -> direct bucket, without network or retrieval.
        day='2026-12-23T00:00:00Z'
        post=dict(tweet_id='999',user_id='1',researcher_id='xid_1',handle='sample',created_at=day,collected_at=day,
                  author_text='Agent coordination needs testing.',reply_to_id=None,quoted_id=None,url='https://x.com/sample/status/999')
        unit=increment.from_posts([post],[dict(user_id='1',seed_role='researcher')],[])
        self.assertEqual(len(unit),1)
        p=next(x for x in load(DEST/'parents.json') if x['status']=='active')
        row=load(BASE/'crosswalk.json')[0]
        row.update(parent=p['name'],standard=p['name'].lower(),concept_id='synthetic')
        rows,roots,policy=clean.prepare([row],load(BASE/'parents.json'),load(DEST/'boundaries.json'))
        self.assertTrue(rows[0]['is_self_anchor'])
        self.assertEqual(clean.summarize(rows,roots,policy)[0][0]['terms'],0)
    def test_no_raw_read_or_recompute(self):
        with patch('attribution.tree.pipeline.sources',side_effect=AssertionError),patch('attribution.tree.vector.clusters',side_effect=AssertionError),patch('attribution.tree.incoming.recall',side_effect=AssertionError):
            meta=consolidate.metadata()
            self.assertTrue(all(len(r)==4 and len(r[3])<=5 for r in meta))
            body=consolidate.review_job(meta)[1]
            self.assertNotIn('evidence_quote',str(body))
            self.assertNotIn('x.com/',str(body))

class PortableWorkflow(unittest.TestCase):
    def test_synthetic_ingest_and_replay(self):
        self.check_flow(daily=False)

    def test_daily_two_windows_with_interruption(self):
        self.check_flow(daily=True)

    def check_flow(self,daily):
        from datetime import datetime,timezone
        from collection import history,timeline
        from attribution.tree.pipeline import second,write_json
        from contextlib import ExitStack,redirect_stdout
        from io import StringIO
        import sys
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            tmp=Path(temp)
            cache=tmp/'cache'
            result=tmp/'outputs'/'trial'/'v4'
            write_json(cache/'base/sample.json',[dict(user_id='1',seed_role='researcher')])
            text='Speculative decoding speeds up inference.'
            sample=dict(tweet_id='9999',user_id='1',researcher_id='xid_1',handle='demo',created_at='2026-12-22T00:00:00Z',
                 collected_at='2026-12-23T00:00:00Z',author_text=text,reply_to_id=None,quoted_id=None,url='https://x.com/demo/status/9999')
            write_json(tmp/'batch.json',[sample,sample])
            for m in (clean,increment):
                stack.enter_context(patch.object(m,'DEST',result))
                stack.enter_context(patch.object(m,'CACHE',cache))
            stack.enter_context(patch.object(consolidate,'CACHE',cache))
            stack.enter_context(patch.object(increment,'BASE',cache/'base'))
            stack.enter_context(patch.object(second,'CACHE',tmp/'responses'))
            stack.enter_context(patch('attribution.tree.pipeline.CACHE',tmp/'cache2'))
            starter=Path(__file__).resolve().parents[1]/'attribution/starter'
            stack.enter_context(patch.object(clean,'BASE',starter))
            (cache/'base/words.json.gz').symlink_to(starter/'words.json.gz')
            stack.enter_context(patch.object(incoming,'BASE',cache/'base'))
            if daily:
                # Exercise real timeline paging, SQL import, active retrieval and publishing.
                for folder in ('sql','collection'):
                    (tmp/folder).symlink_to(history.ROOT/folder,target_is_directory=True)
                stack.enter_context(patch.object(history,'ROOT',tmp))
                stack.enter_context(patch.object(increment.prepare,'ROOT',tmp))
                now=stack.enter_context(patch.object(history,'datetime'))
                now.now.return_value=datetime(2026,12,23,tzinfo=timezone.utc)
                person=dict(user_id='1',id='xid_1',handle='demo',cohort='panel',name='Demo',
                            affiliation='Lab',split='development',stratum='infra',focus='ML',
                            x_url='https://x.com/demo',collectable=True)
                write_json(tmp/'researchers/panel.json',[person])
                stamp=int(datetime(2026,12,21,12,tzinfo=timezone.utc).timestamp())
                page=dict(cursor=None,collected_at='2026-12-22T00:00:00Z',
                          response=dict(code=200,results=[dict(id='9999',author=dict(id='1'),
                                                               text=text,created_timestamp=stamp)]))
                fetch=stack.enter_context(patch.object(timeline,'fetch',side_effect=[RuntimeError('offline'),page,page]))
                stack.enter_context(patch.object(timeline.time,'sleep'))
                stack.enter_context(patch.object(sys,'argv',['demo','--daily','--online']))
            else:
                stack.enter_context(patch.object(sys,'argv',['demo','--posts',str(tmp/'batch.json')]))
            stack.enter_context(patch('attribution.infer.request',side_effect=AssertionError('unexpected network')))
            def simulate(jobs):
                for path,body,validate in jobs:
                    self.assertTrue(path.is_relative_to(cache))
                    stage=path.parent.name
                    if stage=='incoming-v4':
                        choices=json.loads(body['messages'][-1]['content'])['ANCHORS']
                        self.assertIn('Speculative Decoding',choices)
                        self.assertNotIn('World Models',choices)
                        obj=dict(targets=[dict(part=0,kind='topic',surface='Speculative decoding',name='speculative decoding',
                            sector='infra',leaf='inference_engine',role='focus',action='discuss',stance='neutral',
                            relation='unknown',evidence_quote=text,ref=-1)])
                    elif stage=='checks':obj={'rows':[[0,'discuss',0,'Speculative decoding',text]]}
                    elif stage=='increment-links':obj={'rows':[[0,'MERGE','Inference Efficiency','Speculative Decoding','']]}
                    else:raise AssertionError(stage)
                    validate(obj)
                    write_json(path,dict(decision=obj,at='2026-12-24T00:00:00Z'))
            stack.enter_context(redirect_stdout(StringIO()))
            with patch.object(increment.Runner,'fill',side_effect=simulate):
                if daily:
                    with self.assertRaises(SystemExit):increment.main()
                    self.assertFalse((cache/'state.json').exists())
                    with patch.object(clean,'render',side_effect=OSError('publication interrupted')):
                        with self.assertRaises(OSError):increment.main()
                    self.assertTrue((cache/'pending.json').exists())
                    self.assertFalse((cache/'state.json').exists())
                    with patch.object(increment.Runner,'fill',side_effect=AssertionError):increment.main()
                    self.assertFalse((cache/'pending.json').exists())
                    self.assertEqual(load(cache/'state.json')['until'],'2026-12-23')
                else:
                    increment.main()
            self.assertEqual(load(cache/'state.json')['seen'],['9999'])
            self.assertEqual(load(result/'summary.json')['evidence'],1)
            self.assertEqual(len(load(result/'active_registry.json')),50)
            # No historical tweets database: the private batch input must suffice.
            from analysis.daily import configure, import_v4, Rule
            for name in ('boundaries.json','crosswalk.json'):
                (cache/'base'/name).symlink_to(starter/name)
            analysis=sqlite3.connect(':memory:')
            try:
                configure(analysis,'observed','2026-12-21',Rule())
                self.assertEqual(import_v4(analysis,cache,tmp/'no-db.sqlite','2026-12-23'),1)
                record=analysis.execute('SELECT action_score,verified,evidence_quote FROM attributions').fetchone()
                self.assertEqual(tuple(record),(1,1,text))
            finally:
                analysis.close()
            with patch.object(increment.Runner,'fill',side_effect=AssertionError):increment.main()
            self.assertEqual(len(load(cache/'state.json')['additions']),1)
            if daily:self.assertEqual(fetch.call_count,3)
