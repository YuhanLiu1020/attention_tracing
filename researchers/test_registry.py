import unittest,json,sqlite3,tempfile,shutil,collections,datetime
from pathlib import Path
if __package__:
    from . import registry as reg, manage
else:
    import registry as reg, manage

class TestRegistry(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        shutil.copytree(reg.HERE/"inputs",self.root/"inputs")
        shutil.copy(reg.HERE/"template.html",self.root)
        reg.build(self.root)
        self.rows=reg.select(root=self.root)
        self.panel=[r for r in self.rows if r["cohort"]=="panel"]
        self.person=self.panel[0]

    def test_ids(self):
        self.assertLessEqual(len(self.panel),50)
        self.assertEqual(len({r["user_id"] for r in self.panel}),len(self.panel))
        self.assertTrue(all(r["bio"] and not r["protected"] for r in self.panel if r["collectable"]))
        self.assertEqual(len(reg.read(self.root/"roster.json")),sum(r["collectable"] for r in self.panel))
        baseline=reg.read(self.root/"inputs/baseline.json")
        for g in {r["stratum"] for r in baseline}:
            self.assertEqual(collections.Counter(p["split"] for p in baseline if p["stratum"]==g),dict(development=6,validation=2,test=2))

    def test_changes(self):
        old,new=next((a,b) for a in self.panel for b in self.rows if b["cohort"]=="reserve" and a["stratum"]==b["track"])
        snapshot=(self.root/"version.txt").read_text().strip()
        stamp=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        manage.record_change(self.root,old["handle"],new["handle"],"test rollover",stamp)
        self.assertTrue((self.root/"versions"/(snapshot+".json")).exists())
        db=sqlite3.connect(self.root/"candidates.sqlite")
        self.addCleanup(db.close)
        self.assertEqual(db.execute("select end_at from memberships where handle=? order by start_at desc limit 1",(old["handle"],)).fetchone()[0],stamp)
        self.assertEqual(db.execute("select split from panel where handle=?",(new["handle"],)).fetchone()[0],"external")
        self.assertEqual(db.execute("select count(*) from panel").fetchone()[0],len(self.panel))
        self.assertEqual(db.execute("pragma foreign_key_check").fetchall(),[])

    def test_identity_and_bio(self):
        log=self.root/"inputs/profiles.jsonl"
        h=self.person["handle"].lower()
        x=next(r for r in reversed(reg.read_log(log)) if r["requested"]==h and r["status"]=="ok")
        for changes,status in [({"bio":"new bio"},"profile_changed"),({"status":"unavailable"},"refresh_failed"),
                               ({"protected":True},"protected_or_unknown"),({"user_id":"99999999999999999999999999"},"identity_conflict")]:
            with log.open("a") as f:
                f.write(json.dumps(dict(x,observed_at="2099-01-01T00:00:00+00:00",**changes))+"\n")
            row=next(a for a in reg.compute(self.root)[0] if a["handle"].lower()==h)
            self.assertEqual(row["status"],status)
            self.assertFalse(row["collectable"])
            self.assertEqual(row["cohort"],"panel")

    def test_no_overfill(self):
        rows=reg.read(self.root/"inputs/baseline.json")
        with self.assertRaises(ValueError):
            reg.membership(rows,[dict(at="2026-12-21T03:50:00Z",reason="extra",user_id="8",stratum="infra",**{"in":"extra"})])

if __name__=="__main__":unittest.main()
