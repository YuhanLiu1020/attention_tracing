"""Offline by default. Full run: python3 -m scale160 --online --budget 10."""
import argparse
import subprocess
import sys
from .panel import collect, DATA, ROOT
from .study import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--budget", type=float, default=10)
    parser.add_argument("--workers", type=int, choices=range(1,17), default=6)
    args = parser.parse_args()
    if args.online:
        if (DATA/"freeze.json").exists():
            parser.error("Already frozen. Use offline replay or a new isolated working copy.")
        collect()
        subprocess.run([sys.executable,"-B","-m","scale160.attribute","--online","--budget",str(args.budget),
                        "--workers",str(args.workers)],check=True,cwd=ROOT)
    run()


if __name__ == "__main__":
    main()
