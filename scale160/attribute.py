"""Independent V4 deployments, with one shared spending ledger."""
import argparse
import fcntl
import getpass
import math
import os
import shutil
import subprocess
import sys
from .panel import DATA, ROOT, START, STOP, OLD, NEW, WINDOW, read_json, timeline, history


def window(arm):
    return f"{START}_{START}_scale160{arm}"


def downloaded(members):
    directory = ROOT / "data/timelines" / (WINDOW+"_scale160")
    manifest = read_json(directory/"manifest.json")
    posts = []
    for person in manifest["people"]:
        uid = person["user_id"]
        if uid not in members:
            raise ValueError("Unexpected cached identity")
        path = directory / uid
        count = len(list(path.glob("*.json.gz")))
        rows, _, issues = history.extract(directory,person,{"pages":count},manifest["start"],manifest["end"])
        if issues:
            raise ValueError("Source conflicts")
        posts.extend(rows)
    return sorted(posts, key=lambda p:(p["created_at"],p["tweet_id"]))


def source(directory, members, allow_partial=False):
    report = read_json(directory / "summary.json")
    allowed = {"crossed_start", "timeline_end"}
    if allow_partial:
        allowed.update(["interrupted","page_cap","empty","repeated_page","cursor_loop"])
    if (report["errors"] or set(report["outcomes"]) - allowed
            or report["start_utc"][:10] != START or report["end_exclusive_utc"][:10] != STOP):
        raise ValueError("Incomplete history: " + str(directory))
    rows = read_json(directory / "posts.json")
    if report["members"] != len(members) or len(rows) != report["unique_posts"]:
        raise ValueError("Coverage mismatch")
    for p in rows:
        if members[p["user_id"]]["handle"] != p["handle"] or not START <= p["created_at"][:10] < STOP:
            raise ValueError("Unexpected post")
    return rows


def worker(args):
    arm = args.arm
    os.environ["ATTR_WINDOW"] = window(arm)
    from attribution import infer
    from attribution.tree import increment as inc
    infer.WORK = DATA
    people = read_json(DATA / "roster.json")
    selected = {p["user_id"] for p in people if p["arm"] == arm}
    roster = [dict(user_id=uid, seed_role="researcher") for uid in sorted(selected)]
    if len(roster) != 80:
        raise ValueError("Expected 80 per arm")
    if not inc.BASE.exists():
        shutil.copytree(ROOT / "attribution/starter", inc.BASE)
        timeline.write_json(inc.BASE / "sample.json", roster)
    if read_json(inc.BASE / "sample.json") != roster:
        raise ValueError("Roster changed")
    inc.rebuild()
    runner = inc.Runner(args)
    if args.online:
        runner.key = sys.stdin.readline().strip()
        if not runner.key:
            raise ValueError("Missing key")
    all_posts, units = [], []
    for directory in ([NEW] if args.prefetch else [OLD] if args.warm else [OLD, NEW]):
        members = {p["user_id"]: p for p in people if (p["cohort"] == "panel") == (directory == OLD)}
        raw = downloaded(members) if args.prefetch else source(directory, members, args.allow_partial)
        posts = [p for p in raw if p["user_id"] in selected]
        all_posts.extend(posts)
        units.extend(inc.from_posts(posts, roster, set()))
    units.sort(key=lambda u: (u["available_at"], u["unit_id"]))
    print(arm, len(all_posts), "posts", len(units), "units", flush=True)
    if inc.state()["seen"]:
        if set(inc.state()["seen"]) != {p["tweet_id"] for u in units for p in u["author"]}:
            raise ValueError("Different batch, refusing to update published snapshot")
        return
    if args.warm or args.prefetch:
        for i in range(0, len(units), 400):
            inc.extract(units[i:i+400], runner)
        return
    timeline.write_json(inc.CACHE / "posts.json", all_posts)
    inc.ingest(units, inc.state(), runner, block_size=150)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=list("AB"), help=argparse.SUPPRESS)
    parser.add_argument("--warm", action="store_true", help="Pre-cache extraction of the original 50 during backfill")
    parser.add_argument("--prefetch", action="store_true", help="Cache extraction on downloaded backfill pages only")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--allow-partial", action="store_true", help="Exploratory snapshot only")
    parser.add_argument("--budget", type=float, default=10)
    parser.add_argument("--workers", type=int, choices=range(1,17), default=6)
    args = parser.parse_args()
    if (DATA/"freeze.json").exists():
        parser.error("Already frozen; replay with python3 -m scale160.")
    if not math.isfinite(args.budget) or args.budget < 0:
        parser.error("Expected finite nonnegative budget")
    if args.arm:
        return worker(args)
    with (DATA / "model.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        key = ""
        if args.online:
            key = os.environ.get("DEEPSEEK_API_KEY") or getpass.getpass("DeepSeek key (hidden): ")
        for arm in "AB":
            cmd = [sys.executable, "-B", "-m", "scale160.attribute", *sys.argv[1:], "--arm", arm]
            result = subprocess.run(cmd, input=key + "\n", text=True, cwd=ROOT)
            if result.returncode:
                raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
