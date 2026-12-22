"""Local daily scheduler. The existing daily command owns data and publication."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import getpass
import json
import math
import os
import subprocess
import sys
import time

from .source import DATA, ROOT, timeline

HOME = DATA / ".scheduler"
BEIJING = timezone(timedelta(hours=8))
RETRY = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def now():
    return datetime.now(BEIJING).replace(microsecond=0)


def next_run(current, last):
    """Coalesce missed slots: daily fills all unclosed UTC dates itself."""
    slot = current.replace(hour=8, minute=30, second=0, microsecond=0)
    if not last:
        return slot
    target = last["until"]
    if target < slot.date().isoformat():
        if current >= slot:
            return slot
        if last["code"] and last["attempt"] < MAX_ATTEMPTS:
            return min(slot, datetime.fromisoformat(last["finished"]) + RETRY)
        return slot
    if last["code"] and last["attempt"] < MAX_ATTEMPTS:
        return datetime.fromisoformat(last["finished"]) + RETRY
    return slot + timedelta(days=1)


def run_daily(until, budget, workers):
    command = [sys.executable, "-B", str(ROOT/"update_attention.py"), "daily", "--online",
               "--until", until, "--budget", str(budget), "--workers", str(workers)]
    try:
        return subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL).returncode
    except OSError:
        return 127


def serve(budget, workers):
    last_file = HOME/"last.json"
    last = json.loads(last_file.read_text()) if last_file.exists() else None
    while not (HOME/"stop").exists():
        when = next_run(now(), last)
        state = dict(pid=os.getpid(), budget=budget, workers=workers,
                     status="waiting", next_run=when.isoformat(), last=last)
        timeline.write_json(HOME/"state.json", state)
        while now() < when:
            if (HOME/"stop").exists():
                return
            time.sleep(1)
        if (HOME/"stop").exists():
            return
        current = now()
        # On wake, use the latest scheduled cutoff instead of an obsolete retry.
        until = (current - timedelta(hours=8, minutes=30)).date().isoformat()
        attempt = last["attempt"]+1 if last and last["until"] == until else 1
        state.update(status="updating", next_run=None, until=until, attempt=attempt)
        timeline.write_json(HOME/"state.json", state)
        code = run_daily(until, budget, workers)
        last = dict(until=until, attempt=attempt, started=current.isoformat(),
                    finished=now().isoformat(), code=code)
        timeline.write_json(last_file, last)
        with (HOME/"history.jsonl").open("a", encoding="utf-8") as log:
            print(json.dumps(last), file=log)


def available(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def start(lock, args):
    env = os.environ.copy()
    if not env.get("DEEPSEEK_API_KEY", "").strip():
        if sys.stdin.isatty():
            env["DEEPSEEK_API_KEY"] = getpass.getpass("DeepSeek key (hidden): ").strip()
        if not env.get("DEEPSEEK_API_KEY"):
            raise SystemExit("Set DEEPSEEK_API_KEY before starting the scheduler.")
    (HOME/"stop").unlink(missing_ok=True)
    (HOME/"state.json").unlink(missing_ok=True)
    # Pass the locked file description, not a PID file. Crashes release the lock.
    proc = subprocess.Popen(
        [sys.executable, "-B", "-m", "tracking.scheduler", str(lock.fileno()),
         str(args.budget), str(args.workers)], cwd=ROOT, env=env,
        start_new_session=True, pass_fds=(lock.fileno(),), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if proc.poll() is not None:
            raise SystemExit("Scheduler failed to start. Check the runtime directory.")
        if (HOME/"state.json").exists():
            print("Started: daily at 08:30 UTC+08:00, PID", proc.pid)
            return
        time.sleep(0.05)
    (HOME/"stop").touch()
    raise SystemExit("Scheduler startup timed out.")


def main(argv):
    parser = argparse.ArgumentParser(prog="update_attention.py schedule")
    commands = parser.add_subparsers(dest="action", required=True)
    launch = commands.add_parser("start", help="Run daily at 08:30 Beijing time")
    launch.add_argument("--budget", type=float, default=5)
    launch.add_argument("--workers", type=int, choices=range(1,9), default=6)
    commands.add_parser("status")
    commands.add_parser("stop")
    args = parser.parse_args(argv)
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (HOME/"worker.lock").open("a") as lock:
        stopped = available(lock)
        if args.action == "start":
            if not math.isfinite(args.budget) or args.budget <= 0:
                parser.error("Budget must be positive and finite")
            if stopped:
                start(lock, args)
            else:
                print("Scheduler already running.")
        elif args.action == "stop":
            if not stopped:
                (HOME/"stop").touch()
                for _ in range(30):
                    if available(lock):
                        break
                    time.sleep(0.05)
                else:
                    print("Stop requested. Waiting for the current update to finish.")
                    return
            print("Scheduler stopped.")
        elif stopped:
            print("Scheduler stopped.")
        else:
            path = HOME/"state.json"
            state = json.loads(path.read_text()) if path.exists() else {"status":"starting"}
            if (HOME/"stop").exists():
                state["status"] = "stopping"
            print(json.dumps(state, indent=2))


if __name__ == "__main__":
    with os.fdopen(int(sys.argv[1]), "a") as inherited:
        serve(float(sys.argv[2]), int(sys.argv[3]))
