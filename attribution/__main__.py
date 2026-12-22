"""Public commands. Resolve the deployment before importing window-bound modules."""
import argparse
from datetime import date, datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "attribution/starter"
DATA = ROOT / "data/attribution"
ORIGINAL = "2026-09-22_2026-12-21"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def roster(path):
    members = read(ROOT / "researchers/panel.json")
    current = {p["user_id"]: p for p in members if p["cohort"] == "panel" and p["collectable"]}
    rows = read(path)
    ids = [p["user_id"] for p in rows]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("名单为空或包含重复 user_id")
    for p in rows:
        if p["user_id"] not in current or p["seed_role"] not in ("researcher", "technical_founder"):
            raise ValueError("名单包含未获许可的 ID 或角色："+str(p["user_id"]))
    return rows


def initialize(args, pointer):
    if pointer.exists() or (args.profile=="default" and (DATA / ORIGINAL / "v4/base").exists()):
        raise ValueError("此工作区已初始化。请直接运行 daily，或用 --profile 指定新名称。")
    start = args.start.isoformat()
    window = f"{start}_{start}_{args.profile}"
    dest = DATA / window
    rows = roster(args.roster or STARTER / "sample.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise ValueError("窗口已存在，拒绝覆盖")
    from collection.timeline import write_json
    with tempfile.TemporaryDirectory(dir=DATA) as temp:
        base = Path(temp) / "v4/base"
        shutil.copytree(STARTER, base)
        write_json(base/"sample.json", rows)
        Path(temp).rename(dest)
    write_json(pointer, {"window":window})
    print(f"已初始化 {args.profile}：{len(rows)} 人，从 {start} UTC 起，空历史。")


def check(base):
    from .tree.registry import read_active
    from .tree.vector import vocabulary
    if not shutil.which("curl"):
        raise ValueError("缺少 curl")
    rows = roster(base / "sample.json")
    for file in ("crosswalk.json", "parents.json", "terms.json", "boundaries.json"):
        if not isinstance(read(base / file), list):
            raise ValueError(file)
    vocabulary(base / "words.json.gz", [], False)
    for file in ("config/topics.json", "sql/schema.sql", "sql/history.sql", "collection/history.html",
                 "attribution/tree/dashboard_v4.html"):
        if not (ROOT / file).is_file():
            raise FileNotFoundError(file)
    if (base/"active_registry.json").exists():
        print("初始锚点:",len(read_active(base/"active_registry.json")))
    print("本地环境检查通过。名单:",len(rows),"人；DEEPSEEK_API_KEY:",
          "已设置" if os.environ.get("DEEPSEEK_API_KEY") else "未设置（离线不需要）")


def main():
    parser = argparse.ArgumentParser(description="公开帖子采集与技术关注归因")
    commands = parser.add_subparsers(dest="cmd", required=True)
    for name, help_text in [
        ("check","离线检查环境与名单"), ("demo","隔离的合成数据演示"),
        ("init","初始化独立名单和起始日"), ("daily","采集并按 UTC 日归因"),
        ("batch","导入采集器 posts.json"), ("rebuild","离线重建已提交的结果")]:
        sub = commands.add_parser(name, help=help_text)
        if name != "demo":
            sub.add_argument("--profile",default="default",help="隔离的任务名，默认 default")
        if name == "init":
            sub.add_argument("--start",type=date.fromisoformat,default=datetime.now(timezone.utc).date()-timedelta(days=1))
            sub.add_argument("--roster",type=Path,help="含 user_id 和 seed_role 的 JSON 数组")
        if name == "batch":
            sub.add_argument("posts",type=Path)
        if name == "daily":
            sub.add_argument("--until",help="不含当日的 UTC 日期 YYYY-MM-DD")
            sub.add_argument("--attention",action="store_true",help="仅在归因成功后计算已结束日期的 Attention")
            sub.add_argument("--push",action="store_true",help="同时推送最近完整日的报警（需要 --online --attention）")
        if name in ("daily","batch"):
            sub.add_argument("--online",action="store_true",help="允许联网及模型计费")
            sub.add_argument("--budget",type=float,default=5,help="当前任务累计估算美元上限")
            sub.add_argument("--workers",type=int,default=6,choices=range(1,17))
    args = parser.parse_args()
    if args.cmd=="daily" and args.push and not (args.online and args.attention):
        parser.error("--push requires --attention --online")
    if args.cmd == "demo":
        os.environ["ATTR_WINDOW"]="2026-01-01_2026-01-01_demo"
        from .demo import run
        return run()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,30}",args.profile) or args.profile=="demo":
        parser.error("无效任务名，demo 为保留名称")
    pointer = DATA/"profiles"/(args.profile+".json")
    if args.cmd=="init":
        return initialize(args,pointer)
    window = read(pointer)["window"] if pointer.exists() else ORIGINAL
    if not pointer.exists() and args.profile!="default":
        parser.error("请先用 init --profile 初始化任务")
    os.environ["ATTR_WINDOW"]=window
    from .tree import increment
    if args.cmd=="check":
        if not increment.BASE.exists():
            print("尚未初始化，检查随包资源。完成后请运行 python3 -m attribution init")
            return check(STARTER)
        check(increment.BASE)
        state=increment.state()
        print("工作区:",window,"下次起日:",state.get("until",window.split("_")[1]),
              "上次批次:",state.get("last_batch","无"))
        if (increment.CACHE/"pending.json").exists():print("有发布中断，执行 rebuild 恢复")
        return
    if not increment.BASE.exists():
        parser.error("未初始化，请先运行 python3 -m attribution init")
    options=[]
    if args.cmd in ("daily","batch"):
        options=["--daily"] if args.cmd=="daily" else ["--posts",str(args.posts)]
        if getattr(args,"until",None):options+=["--until",args.until]
        if args.online:options.append("--online")
        options+=["--budget",str(args.budget),"--workers",str(args.workers)]
    increment.main(require_batch=False,argv=options)
    if args.cmd=="daily" and args.attention:
        import subprocess
        cmd=[sys.executable,str(ROOT/"replay_engine.py"),"daily","--profile",args.profile]
        if args.until:
            cmd+=["--end",(date.fromisoformat(args.until)-timedelta(days=1)).isoformat()]
        if args.push:cmd.append("--push")
        raise SystemExit(subprocess.call(cmd,cwd=ROOT))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"执行失败：{exc}")

