import json, unittest, tempfile
from pathlib import Path
from attribution import prepare as p, build as b, infer

def post(tid,uid,text,parent=None,quote=None):
    return dict(tweet_id=tid,user_id=uid,researcher_id='xid_'+uid,handle='u'+uid,author_text=text,
        url='https://x.com/u'+uid+'/status/'+tid,created_at='2026-10-0'+tid+'T00:00:00Z',collected_at='2026-12-21T00:00:00Z',
        reply_to_id=parent,quoted_id=quote)
def refs(posts):
    return {a['tweet_id']:dict(id=a['tweet_id'],uid=a['user_id'],parent=a["reply_to_id"],
        text=a["author_text"],created_at=a["created_at"],collected_at=a["collected_at"]) for a in posts}
def target(**k):
    return dict(dict(kind="project",name="vLLM",surface="vLLM",role="focus",action="discuss",stance="neutral",
                relation="unknown",part=0,ref=-1,sector="infra",leaf="inference_engine",evidence_quote="We tested vLLM."),**k)
WHEN="2026-12-22T00:00:00Z"

class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.a=post("1","20","We tested vLLM.")
        self.u=p.make_units([self.a],refs([self.a]))[0][0]
    def check(self,**attrs):
        return b.checked(self.u,target(**attrs),WHEN,0)
    def test_thread(self):
        a=post("2","20","Thanks!","1")
        reply=post("3","25","Thanks!","1")
        tech=post("4","25","vLLM latency?","1")
        quote=post("5","25","Thanks!",None,"1")
        posts=[self.a,a,reply,tech,quote]
        units,excluded=p.make_units(posts,refs(posts))
        self.assertEqual(len(units),3)
        self.assertEqual(len(units[0]["author"]),2)
        self.assertEqual(units[0]["available_at"],a["created_at"])
        self.assertEqual([r["tweet_id"] for r in excluded],["3"])
        self.assertEqual(units[1]['context'][0]['text'],self.a["author_text"])
        self.assertEqual(units[2]['context'][0]['relation'],'quote')

    def test_author_only(self):
        quoted=post("2","26","I disagree with this.",None,"1")
        self.u=p.make_units([quoted],refs([self.a,quoted]))[0][0]
        self.assertEqual(self.check(ref=0)["verdict"],"review")
        self.assertEqual(self.check(ref=0,evidence_quote="I disagree with this.")["verdict"],"review")
        self.assertEqual(self.check(part=1)["verdict"],"review")

    def test_validation(self):
        self.assertEqual(self.check(action='experiment')['verdict'],'eligible')
        self.assertEqual(self.check(action='adopt')['verdict'],'review')
        self.assertEqual(self.check(role="context")["verdict"],"excluded")
        self.assertEqual(self.check(action='mention')['verdict'],'excluded')
        self.assertEqual(self.check(name='vLLM 2.0')['verdict'],'review')
        self.assertEqual(self.check(kind="topic",leaf='new')['verdict'],'proposed')
        self.assertEqual(self.check(leaf="made_up")["verdict"],"review")
        self.assertEqual(self.check(evidence_quote="We tested vLLM!")["verdict"],"review")
        self.assertNotEqual(b.tag('product','ABC'),b.tag('company','ABC'))
        self.assertEqual(b.tag('model','GPT-6.3'),b.tag('model','GPT 6.3'))
        self.assertNotEqual(b.tag('model','GPT-6.3'),b.tag('model','GPT-6.2'))
        with self.assertRaises(ValueError):b.registry([["model","A","X"],["model","B","X"]])
        with self.assertRaises(ValueError):infer.validate({"targets":[target(action="made_up")]})
        with self.assertRaises(ValueError):infer.validate({"targets":[target(extra="bad")]})

    def test_filter_before_rank(self):
        parent=post("1","19","Parent")
        early=post("2","20","We tested vLLM.","1")
        late=post("3","20","We tested vLLM.","1")
        units,_=p.make_units([early,late],refs([parent,early,late]))
        events=[b.checked(u,target(action=act),WHEN,i) for i,(u,act) in enumerate(zip(units,("discuss","experiment")))]
        with tempfile.TemporaryDirectory() as tmp:
            db=b.database(Path(tmp)/"check.db",units,events)
            try:
                rows=b.snapshot(db,early['created_at'],"published")
                self.assertEqual([r["action"] for r in rows],["discuss"])
                self.assertFalse(b.snapshot(db,late["created_at"],"observed"))
                rows=b.snapshot(db,WHEN,"observed")
                self.assertEqual([r["action"] for r in rows],["experiment"])
            finally:db.close()

if __name__=="__main__":unittest.main()
