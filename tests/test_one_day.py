from contextlib import closing, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, mock
import json
import sqlite3

from analysis import daily
from tracking import publish, source
import update_attention as cli


class OneDay(TestCase):
    def test_latest_only_matches_committed_results(self):
        day = publish.previous(cli.next_day())
        if not (source.DATA/"daily"/day/"batch.json").exists():
            self.skipTest("Needs a closed daily batch")
        calls = []
        advance = daily.advance

        def check(db, end):
            self.assertEqual(end,day)
            self.assertEqual(db.execute("SELECT max(target_date) FROM daily_runs").fetchone()[0],
                             publish.previous(day))
            calls.append(advance(db,end))
            return calls[-1]

        with TemporaryDirectory() as tmp, ExitStack() as stack:
            out = Path(tmp)/"reports"
            for module in (cli,publish):
                stack.enter_context(mock.patch.object(module,"OUT",out))
            stack.enter_context(mock.patch.object(publish,"ROOT",Path(tmp)))
            for name in ("tracking","config"):
                (Path(tmp)/name).symlink_to(source.ROOT/name,target_is_directory=True)
            stack.enter_context(mock.patch.object(daily,"advance",side_effect=check))
            stack.enter_context(mock.patch.object(cli,"attribute",side_effect=AssertionError))
            stack.enter_context(mock.patch.object(cli,"capture",side_effect=AssertionError))
            r = cli.demo(source.frozen(),cli.next_day())
            self.assertEqual(calls,[1]*5)
            self.assertEqual(r["computed_days"],[day])
            self.assertEqual(r["before"]["day"],publish.previous(day))
            self.assertEqual(r["after"]["posts"]-r["before"]["posts"],r["after"]["batch_posts"])
            self.assertEqual(r,source.read_json(out/"demo/update.json"))
            page=(out/"demo/index.html").read_text()
            data,_=json.JSONDecoder().raw_decode(page.split("const data=",1)[1])
            for key,series in data["series"].items():
                with closing(daily.readonly(source.DATA/"settled"/publish.checkpoint.FILES[key])) as db:
                    db.row_factory=sqlite3.Row
                    expected = [dict(row) for row in db.execute("SELECT * FROM daily_runs ORDER BY target_date")]
                    self.assertEqual(series["days"],expected)
                    saved = db.execute("""SELECT target_date,topic,breadth,mean_share,baseline_share,
                        momentum,strong_ratio FROM attention_metrics_daily ORDER BY target_date,topic_id""")
                    self.assertEqual([tuple(row) for row in saved],
                                     [tuple(p[k] for k in ("d","t","a","p","h","x","r")) for p in series["points"]])

    def test_settled_day_is_a_noop(self):
        with mock.patch.object(cli,"current_day",return_value=cli.next_day()), \
                mock.patch.object(cli,"capture") as capture, mock.patch.object(cli,"attribute") as attribute, \
                mock.patch.object(cli,"publish") as publish_mock:
            result=cli.run(SimpleNamespace(mode="daily",until=None,online=True))
            self.assertEqual(result["status"],"up_to_date")
            capture.assert_not_called()
            attribute.assert_not_called()
            publish_mock.assert_not_called()
