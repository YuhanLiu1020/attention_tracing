"""Deterministic attention calculations; no collection, inference or remote calls by default."""
import argparse
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, date, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from analysis.daily import Rule, advance, configure, import_v4, put, verified
from analysis.briefs import brief, send
from analysis.tuning import compare
from analysis.watch import Watch, evaluate, notice
from analysis.monitor import dashboard, payload
from storage.db import ROOT, read_json


def mock_events(db):
    def add(day, user, topic, action):
        when=f"2026-01-{day:02d}T12:00:00Z"
        uid=f"demo{user}"
        tid=f"{day:02d}{user:03d}"
        quote=f"Synthetic {action} example for {topic}."
        row=dict(event_id=tid, researcher_id=uid,handle=uid,conversation_id=tid,tweet_id=tid,
                 created_at=when,available_at=when,extracted_at=when,linked_at=when,
                 parent_id=topic,parent=topic,term_id=topic,term=topic,kind="topic",action=action,
                 evidence_quote=quote,surface=topic,url="https://example.invalid/"+tid)
        put(db,verified(row,dict(row,author_text=quote,collected_at=when),when))
    with db:
        for user in range(10):
            add(10,user,"Inference" if user==0 else "Other","discuss")
        add(16,0,"Inference","discuss")
        for user in range(9):
            add(17,user,"Inference" if user<3 else "Other","experiment" if user<3 else "discuss")
        for user in range(9,18):
            add(19,user,"Inference","build")


def export(db, folder, start, end, tag, incremental=False):
    import csv
    folder.mkdir(parents=True,exist_ok=True)
    gate=Watch.load()
    log=evaluate(db,gate,start,end)
    issued={}
    with (folder/'watch_log.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames="target_date topic_id topic breadth active_authors mean_share baseline_share delta momentum strong_ratio status reason previous_watch".split())
        writer.writeheader()
        for event in log:
            writer.writerow(event)
            if event['status']=='emitted':
                issued.setdefault(event['target_date'],[]).append(event)
    for table in ("daily_runs","attention_metrics_daily","attention_edges_daily","signals_log"):
        rows=db.execute(f"SELECT * FROM {table} WHERE target_date BETWEEN ? AND ? ORDER BY target_date,rowid",
                        (start,end))
        with (folder/(table+".csv")).open("w",encoding="utf-8-sig",newline="") as out:
            writer=csv.writer(out)
            writer.writerow([r[0] for r in rows.description])
            writer.writerows(rows)
    days=list(db.execute("SELECT * FROM daily_runs WHERE target_date BETWEEN ? AND ? ORDER BY target_date",(start,end)))
    counts=dict(days=len(days),emitted=sum(d["emitted"] for d in days),suppressed=sum(d["suppressed"] for d in days))
    peak=db.execute("""SELECT coalesce(max(breadth),0) FROM attention_metrics_daily
                      WHERE target_date BETWEEN ? AND ?""",(start,end)).fetchone()[0]
    records=db.execute("""SELECT count(DISTINCT event_id) FROM attention_votes_daily
                          WHERE target_date BETWEEN ? AND ?""",(start,end)).fetchone()[0]
    config=json.loads(db.execute("SELECT settings FROM run_config").fetchone()[0])
    info=dict(tag=tag,start=start,end=end,**counts,peak_breadth=peak,unique_winning_events=records,
              watch=asdict(gate),watch_count=sum(map(len,issued.values())),**config)
    (folder/"summary.json").write_text(json.dumps(info,ensure_ascii=False,indent=2))
    briefs=folder/"briefs"
    briefs.mkdir(exist_ok=True)
    for row in days:
        when=row["target_date"]
        path=briefs/(when+".md")
        if not incremental or not path.exists() or when==end:
            path.write_text(brief(db,when,tag)+notice(db,issued.get(when,[])))
    print(json.dumps(info,ensure_ascii=False))
    print(folder)
    if end in issued:
        print('关注提醒:',notice(db,issued[end]))
    return days,issued


def grid(db,args,folder,start):
    try:
        import pandas as pd
    except ImportError:
        raise SystemExit("参数扫描需要 pandas，请在当前 Python 环境安装 requirements-attention.txt")
    metrics=pd.read_sql_query("SELECT * FROM attention_metrics_daily ORDER BY target_date,topic_id",db)
    labels=None
    if args.labels:
        frame=pd.read_csv(args.labels,dtype={"target_date":str,"topic_id":str})
        frame=frame.set_index(["target_date","topic_id"])
        if (not frame.index.is_unique or not frame.relevant.isin([0,1]).all()
            or any(not start<=d<=args.end.isoformat() for d,_ in frame.index)):
            raise ValueError("Labels must be unique 0/1 judgments inside the requested period")
        labels=frame.relevant.to_dict()
    frame=compare(pd,metrics,start,read_json(args.grid),labels)
    frame.to_csv(folder/"thresholds.csv",index=False,encoding="utf-8-sig")
    print(len(frame),"组参数，按 F1 排序" if labels is not None else "组参数；无独立标签，仅统计信号量。")


def window_for(profile):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,30}",profile):
        raise ValueError("Invalid profile")
    pointer=ROOT/"data/attribution/profiles"/(profile+".json")
    if pointer.exists():
        window=read_json(pointer)["window"]
        if not re.fullmatch(r"\d{4}-\d\d-\d\d_\d{4}-\d\d-\d\d_[a-zA-Z0-9_-]{1,30}",window):
            raise ValueError("Invalid window")
        return window
    if profile!="default":
        raise ValueError("Unknown profile")
    return "2026-09-22_2026-12-21"


def run(args):
    rule=Rule(**read_json(args.rule))
    daily=args.command=="daily"
    demo=args.command=="demo"
    window="synthetic" if demo else window_for(args.profile)
    begin="2026-01-01" if demo else window[:10]
    source=ROOT/"data/attribution"/window/"v4"
    mode=args.mode
    tag="合成演示" if demo else ("当时已知" if mode=="observed" else "按发帖日回看，非当时可见")
    yesterday=datetime.now(timezone.utc).date()-timedelta(days=1)
    if demo:
        start,end="2026-01-16","2026-01-19"
    else:
        if not (source/"attribution.sqlite").exists():
            raise ValueError("缺少归因发布结果。先运行 python3 -m attribution rebuild 或 daily。")
        start=args.start.isoformat() if args.start else begin
        end=(args.end or yesterday).isoformat()
        if not begin<=start<=end<=yesterday.isoformat():
            raise ValueError("日期应在任务起点至最后一个已结束 UTC 日之间（含首尾）")
    fingerprint=hashlib.sha256(json.dumps(asdict(rule),sort_keys=True).encode()).hexdigest()[:10]
    name="daily" if daily else ("demo" if demo else f"{args.command}_{mode}_{start}_{end}_{fingerprint}")
    if args.command=="sweep":
        digest=hashlib.sha256(args.grid.read_bytes())
        if args.labels:digest.update(args.labels.read_bytes())
        name+="_"+digest.hexdigest()[:8]
    folder=ROOT/"outputs/attention"/window/name
    store=ROOT/"data/attention_daily"/window
    store.mkdir(exist_ok=True,parents=True)
    path=store/(name+".sqlite")
    lock_path=store/"update.lock" if demo else source/"update.lock"
    with lock_path.open("a") as lock, tempfile.TemporaryDirectory(dir=store) as tmp:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if daily:
            if args.push and end != yesterday.isoformat():
                raise ValueError("只允许推送最近完整 UTC 日")
            state=read_json(source/"state.json") if (source/"state.json").exists() else {}
            until=state.get("until",window.split("_")[1])
            if end>=until:
                raise ValueError(f"V4 只完成了 {until} 之前的日期，请先运行归因日更。")
        file=path if daily else Path(tmp)/"replay.sqlite"
        with closing(sqlite3.connect(file)) as db:
            configure(db,mode,begin,rule)
            if daily:
                last=db.execute("SELECT max(target_date) FROM daily_runs").fetchone()[0]
                if last and last>end:
                    raise ValueError("Daily runs cannot move backwards; use replay.")
            if demo:
                mock_events(db)
            else:
                print("已校验证据",import_v4(db,source,ROOT/"data/attention.sqlite",end))
            print("新增计算日",advance(db,end))
            days,issued=export(db,folder,start,end,tag,incremental=daily)
            if args.command!="sweep":
                n=18 if demo else len(read_json(source/"base/sample.json"))
                gate=Watch.load()
                group=payload(db,start,end,"Demo" if demo else args.profile,n,gate)
                dashboard(folder,[group],gate,tag)
            if args.command=="sweep":
                grid(db,args,folder,start)
            if daily and args.push:
                if days[-1]["emitted"] or end in issued:
                    content=(folder/"briefs"/(end+".md")).read_text()
                    print("推送完成" if send(db,end,content,window) else "已推送，不重复发送")
                else:
                    print("无新增报警，跳过推送")
        if not daily:
            os.replace(file,path)
    print(path)


def parse():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    for name in ("daily","replay","sweep","demo"):
        p=subs.add_parser(name)
        p.set_defaults(mode="observed",start=None,end=None,profile="default")
        p.add_argument("--rule",type=Path,default=ROOT/"config/attention_rule.json")
        if name!="demo":
            p.add_argument("--profile",default="default")
            p.add_argument("--end",type=date.fromisoformat,required=name!="daily",help="last UTC day, inclusive")
        if name in ("replay","sweep"):
            p.add_argument("--mode",choices=("observed","published"),default="observed")
            p.add_argument("--start",type=date.fromisoformat,required=True)
        if name=="sweep":
            p.add_argument("--grid",type=Path,default=ROOT/"config/attention_grid.json")
            p.add_argument("--labels",type=Path)
        if name=="daily":
            p.add_argument("--push",action="store_true")
    return parser.parse_args()


if __name__=="__main__":
    try:
        run(parse())
    except (ValueError,KeyError,OSError,sqlite3.Error,RuntimeError) as exc:
        sys.exit(f"Attention failed: {exc}")

