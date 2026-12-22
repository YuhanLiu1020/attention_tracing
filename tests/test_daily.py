"""Failure-mode tests that do not require local history or an API key."""
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch

from attribution.tree import increment as inc, review
from attribution.tree.runner import Runner
from attribution import infer, second
from attribution.prepare import write_json


class Failures(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.runner=Runner(SimpleNamespace(online=True,budget=5,workers=1))
        self.runner.key='offline-fixture'
        self.runner.budget.log=self.folder/'usage.jsonl'
        self.runner.budget.spent=0
        self.addCleanup(infer.stop.clear)

    def task(self):
        return (self.folder/'incoming-v4'/'test.json',
                {'messages':[{'content':'prompt'}],'max_tokens':10},inc.incoming.partition)

    def test_format_recovery_revalidates_and_caches(self):
        calls=[]
        def execute(task, *_):
            calls.append(task)
            if len(calls)==1:return 'ValueError'
            self.assertIn('JSON',task[1]['messages'][0]['content'])
            write_json(task[0],dict(decision={'targets':[]},at='now'))
            return 'ok'
        task=self.task()
        with patch.object(second,'execute',side_effect=execute):
            self.assertFalse(self.runner.fill([task,task]))
            self.assertFalse(self.runner.fill([task]))
        self.assertEqual(len(calls),2)
        self.assertEqual(second.read(task)[0]['targets'],[])

    def test_invalid_unit_is_not_an_empty_decision(self):
        u={'unit_id':'1','author':[{'tweet_id':'1'}]}
        with patch.object(inc.incoming,'task',return_value=self.task()),patch.object(second,'execute',return_value='ValueError'):
            accepted,audit=inc.extract([u],self.runner)
        self.assertEqual(accepted,[])
        self.assertEqual(audit[0]['issue'],'invalid_output')
        self.assertEqual(audit[0]['ids'],['1'])

    def test_outage_and_offline_cache_miss_abort(self):
        with patch.object(second,'execute',return_value='http_429'):
            with self.assertRaises(SystemExit):self.runner.fill([self.task()])
        self.runner.args.online=False
        with self.assertRaises(SystemExit):self.runner.fill([self.task()])

    def test_invalid_service_envelope_aborts(self):
        with patch.object(infer,'request',return_value={}),patch.object(second.time,'sleep'):
            with self.assertRaises(SystemExit):self.runner.fill([self.task()])

    def test_failed_group_splits_without_dropping_valid_siblings(self):
        rows=[dict(canonical=x,evidence_quote=x) for x in ['New Term','Bad Term']]
        audit=[]
        def fill(tasks):
            bad=set()
            for path,body,_ in tasks:
                self.assertIn('JSON',body['messages'][0]['content'])
                items=json.loads(body['messages'][1]['content'])['items']
                if len(items)>1 or items[0][1]=='Bad Term':bad.add(path)
            return bad
        with patch.object(self.runner,'fill',side_effect=fill):
            resolved=list(inc.resolve_groups([rows],{},self.runner,audit))
        self.assertEqual(resolved[0][0],[rows[0]])
        self.assertEqual(audit[0]['event'],rows[1])

    def test_new_conflicting_assignments_quarantined_symmetrically(self):
        a=dict(standard='Action-Native Training',parent='Robot Learning')
        b=dict(standard='Action Native Training',parent='Training Data')
        c=dict(standard='Motion Planning',parent='Robot Learning')
        bounds=[dict(name=p,target=p) for p in ('Robot Learning','Training Data')]
        audit=[]
        self.assertEqual(review.partition([a,b,c],[],bounds,{},audit),[c])
        self.assertEqual(len(audit),2)
        self.assertEqual(review.partition([b,c,a],[a],bounds,{},[]),[c,a])

    def test_conflicting_post_ids_fail_closed(self):
        post=dict(user_id='1',researcher_id='xid_1',tweet_id='1',created_at='2099-01-01T00:00:00Z',author_text='a')
        with self.assertRaises(ValueError):inc.from_posts([post,dict(post,author_text='b')],[],set())

    def test_failed_publication_does_not_mutate_caller_cursor(self):
        state=dict(seen=[],new_roots=[],additions=[],until='2026-12-21')
        with patch.object(inc,'unseen',return_value=[{}]),patch.object(inc,'extract',side_effect=SystemExit('interrupted')):
            with self.assertRaises(SystemExit):inc.ingest([],state,self.runner,'2026-12-22')
        self.assertEqual(state['until'],'2026-12-21')

