"""Public profile metadata only. No timelines, cookies or paid credentials."""
import argparse, datetime as dt, json, re, subprocess, time, concurrent.futures
from pathlib import Path
HERE = Path(__file__).resolve().parent

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def check_handle(h):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,15}",h):
        raise ValueError("Invalid X handle: "+repr(h))
    return h.lower()

def fetch(handle):
    key=check_handle(handle)
    url="https://api.fxtwitter.com/2/profile/"+key
    result=dict(requested=key, url=url)
    for attempt in range(2):
        res=subprocess.run(["curl","-q","--proto","=https","-sS","--compressed","--max-time","11",
                            "--max-filesize","200000","-w",r"\n%{http_code}",url],capture_output=True)
        body,_,status=res.stdout.rpartition(b"\n")
        result.update(observed_at=now(),http_status=int(status or 0),status="unavailable")
        if status==b"429":
            result.update(status="rate_limited")
            break
        if status in (b"400",b"401",b"403",b"404"): break
        try:
            data=json.loads(body)
            u=data.get("user") or {}
            if not res.returncode and status==b"200" and str(u.get("id","")).isdigit() and u.get("screen_name","").lower()==key:
                result.update(status="ok",user_id=str(u["id"]),handle=u["screen_name"],
                              provider_timestamp=u.get("fetched_on"),name=u.get("name") or "",bio=u.get("description") or "",
                              protected=u.get("protected"),website=(u.get("website") or {}).get("url"))
                break
        except (ValueError,TypeError,AttributeError):
            pass
        if attempt<1: time.sleep(1.5*(attempt+1))
    return result

def read_log(path):
    if not path.exists(): return []
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()]

def collect(seedfile,log,ttl,limit=None):
    seeds=json.loads(seedfile.read_text(encoding="utf8"))
    handles={check_handle(p["handle"]):p["handle"] for p in seeds}
    last={e["requested"]:e for e in read_log(log)}
    cutoff=dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=ttl)
    queue=[h for k,h in handles.items() if k not in last or last[k]["status"]!="ok" or
           dt.datetime.fromisoformat(last[k]["observed_at"])<cutoff][:limit]
    log.parent.mkdir(parents=True,exist_ok=True)
    print("profiles requested",len(queue),flush=True)
    with log.open("a",encoding="utf8") as f, concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        pending=iter(queue)
        tasks={pool.submit(fetch,h) for h in [next(pending,None) for _ in range(6)] if h}
        n=0
        while tasks:
            done,tasks=concurrent.futures.wait(tasks,return_when=concurrent.futures.FIRST_COMPLETED)
            for job in done:
                row=job.result()
                f.write(json.dumps(row,ensure_ascii=False)+"\n")
                f.flush()
                if row["status"]=="rate_limited":
                    raise SystemExit("Rate limited. Retry later.")
                n+=1
                if n%40==0: print(n,flush=True)
                h=next(pending,None)
                if h:
                    time.sleep(.22)
                    tasks.add(pool.submit(fetch,h))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds",type=Path,default=HERE/"inputs/seeds.json")
    ap.add_argument("--log",type=Path,default=HERE/"inputs/profiles.jsonl")
    ap.add_argument("--ttl-hours",type=float,default=168)
    ap.add_argument("--limit",type=int)
    ap.add_argument("--build",action="store_true",help="Refresh default registry after fetching")
    args=ap.parse_args()
    if args.build and (args.seeds!=HERE/"inputs/seeds.json" or args.log!=HERE/"inputs/profiles.jsonl"):
        ap.error("--build requires default inputs")
    if args.limit is not None and args.limit<=0: ap.error("Positive limit required")
    try:
        collect(args.seeds,args.log,args.ttl_hours,args.limit)
    finally:
        if args.build:
            if __package__: from .registry import build
            else: from registry import build
            build()
