import json
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from tracking import scheduler as sched


class SchedulerTests(TestCase):
    slot = datetime(2026, 12, 22, 8, 30, tzinfo=sched.BEIJING)

    def test_first_slot_and_restart(self):
        slot = self.slot
        self.assertEqual(sched.next_run(slot-timedelta(seconds=1),None),slot)
        self.assertEqual(sched.next_run(slot+timedelta(hours=2),None),slot)
        last = dict(until="2026-12-22", code=0, attempt=1)
        self.assertEqual(sched.next_run(slot,last),slot+timedelta(days=1))
        self.assertEqual(sched.next_run(slot+timedelta(days=5,hours=1),last),
                         slot+timedelta(days=5))

    def test_failure_retries_and_stops_at_three(self):
        clock = [self.slot]
        def wait(_):
            clock[0] += timedelta(minutes=10)
            if clock[0] > self.slot+timedelta(minutes=20):
                (sched.HOME/"stop").touch()

        with TemporaryDirectory() as tmp, mock.patch.object(sched,"HOME",Path(tmp)), \
                mock.patch.object(sched,"now",side_effect=lambda: clock[0]), \
                mock.patch.object(sched.time,"sleep",side_effect=wait), \
                mock.patch.object(sched,"run_daily",return_value=1) as run:
            sched.serve(2,4)
            self.assertEqual(run.call_args_list,[mock.call("2026-12-22",2,4)]*3)
            records = [json.loads(r) for r in (sched.HOME/"history.jsonl").read_text().splitlines()]
            self.assertEqual([r["attempt"] for r in records],[1,2,3])
            self.assertEqual([r["started"][11:16] for r in records],["08:30","08:40","08:50"])
            state=json.loads((sched.HOME/"state.json").read_text())
            self.assertEqual(state["next_run"],"2026-12-23T08:30:00+08:00")

    def test_daily_command(self):
        with mock.patch.object(sched.subprocess,"run",return_value=mock.Mock(returncode=0)) as run:
            self.assertEqual(sched.run_daily("2026-12-22",5,6),0)
            command = run.call_args.args[0]
            self.assertEqual(command[3:],["daily","--online","--until","2026-12-22",
                                          "--budget","5","--workers","6"])

    def test_does_not_launch_without_credentials(self):
        with TemporaryDirectory() as tmp, mock.patch.object(sched,"HOME",Path(tmp)), \
                mock.patch.dict(sched.os.environ,{},clear=True), \
                mock.patch.object(sched.sys.stdin,"isatty",return_value=False), \
                mock.patch.object(sched.subprocess,"Popen") as launch:
            with self.assertRaisesRegex(SystemExit,"DEEPSEEK_API_KEY"):
                sched.main(["start"])
            launch.assert_not_called()

