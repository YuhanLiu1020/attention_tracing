"""Python 3.10+; standard library only."""
import argparse
from storage.db import ROOT, connect, read_json
from collection.ingest import ingest
from judgment.validate import validate_and_store
from replay.run import run


def load_people(db, path):
    with db:
        for person in read_json(path):
            db.execute("""INSERT INTO researchers VALUES
                         (:id,:handle,:institution,:verification_url,:inclusion_reason)
                         ON CONFLICT(id) DO NOTHING""", person)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("demo")
    for cmd in ("ingest", "judge"):
        sub.add_parser(cmd).add_argument("file")
    replay = sub.add_parser("replay")
    replay.add_argument("start")
    replay.add_argument("end")
    replay.add_argument("--mode", choices=["observed", "published"], default="observed")
    args = parser.parse_args()
    demo = args.cmd == "demo"
    db = connect(ROOT / "data" / ("demo.sqlite" if demo else "attention.sqlite"))
    try:
        src = ROOT / ("examples" if demo else "config")
        load_people(db, src / "researchers.json")
        if demo:
            print(ingest(db, read_json(src / "posts.json"), "synthetic"))
            validate_and_store(db, read_json(src / "decisions.json"))
            for mode in ("published", "observed"):
                run(db, "2026-12-19", "2026-12-21", mode, "demo")
        elif args.cmd == "ingest":
            print(ingest(db, read_json(args.file), args.file))
        elif args.cmd == "judge":
            validate_and_store(db, read_json(args.file))
        elif args.cmd == "replay":
            run(db, args.start, args.end, args.mode, "local")
        else:
            print("已初始化", ROOT / "data/attention.sqlite")
    finally:
        db.close()


if __name__ == "__main__":
    main()
