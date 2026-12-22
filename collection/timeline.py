"""Fetch public user timelines, persist each successful page before following its cursor."""
import concurrent.futures as futures
import gzip
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

UTC=timezone.utc

def stamp():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def atomic(file,body):
    file.parent.mkdir(exist_ok=True,parents=True)
    tmp=file.with_suffix(file.suffix+".part")
    tmp.write_bytes(body)
    os.replace(tmp,file)

def write_json(path,data):
    atomic(path,(json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())

def published(post):
    ts=post.get("created_timestamp")
    if ts is not None:
        dt=datetime.fromtimestamp(int(ts),UTC)
    else:
        dt=datetime.strptime(post["created_at"],"%a %b %d %H:%M:%S %z %Y").astimezone(UTC)
    if ts is not None and post.get("created_at"):
        other=datetime.strptime(post["created_at"],"%a %b %d %H:%M:%S %z %Y").astimezone(UTC)
        if dt!=other: raise ValueError("Publication timestamps disagree")
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def own(post,uid):
    return str((post.get("author") or {}).get("id"))==uid and not post.get("reposted_by")

def read_page(file):
    return json.loads(gzip.decompress(file.read_bytes()))

def fetch(handle,cursor,stop,user_id):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,15}",handle): raise ValueError("Invalid handle")
    query={"count":100,"with_replies":"true"}
    if cursor: query["cursor"]=cursor
    url="https://api.fxtwitter.com/2/profile/"+handle.lower()+"/statuses?"+urlencode(query)
    for retry in range(3):
        if stop.is_set(): raise RuntimeError("paused")
        response=subprocess.run(["curl","-q","--proto","=https","-sS","--compressed","--max-time","35",
            "--max-filesize","16000000","-w",r"\n%{http_code}",url],capture_output=True)
        body,_,status=response.stdout.rpartition(b"\n")
        error="HTTP "+status.decode(errors="ignore")+" curl "+str(response.returncode)
        if status==b"429":
            stop.set()
            raise RuntimeError("rate_limit")
        if status in (b"401",b"403"): raise RuntimeError(error)
        if status==b"404" and user_id.isdigit():
            url="https://api.fxtwitter.com/2/profile/id:"+user_id+"/statuses?"+urlencode(query)
        if not response.returncode and status==b"200":
            try:
                data=json.loads(body)
                if data.get("code")==200 and isinstance(data.get("results"),list):
                    return dict(url=url,cursor=cursor,collected_at=stamp(),response=data)
            except (ValueError,AttributeError):
                pass
            error="unexpected JSON payload"
        if retry<2: stop.wait(1.5*2**retry)
    raise RuntimeError(error)

def walk(folder,person,start,limit,stop,offline=False):
    uid=person["user_id"]
    directory=folder/uid
    cursor=None
    seen_cursors=set()
    seen_ids=set()
    state=dict(handle=person["handle"],user_id=uid,pages=0,outcome="page_cap",earliest=None)
    older_pages=0
    for i in range(limit):
        path=directory/f"{i:05}.json.gz"
        try:
            if not path.exists():
                if offline:
                    state["outcome"]="incomplete_cache"
                    checkpoint=directory/"progress.json"
                    if checkpoint.exists():
                        saved=json.loads(checkpoint.read_text())
                        if saved["pages"]==i and saved["outcome"] in ("interrupted","page_cap"):
                            state.update(outcome=saved["outcome"],error=saved.get("error",""))
                    break
                page=fetch(person["handle"],cursor,stop,uid)
                atomic(path,gzip.compress(json.dumps(page,ensure_ascii=False).encode()))
                time.sleep(.25)
            else:
                page=read_page(path)
            if page["cursor"]!=cursor: raise ValueError("cursor chain mismatch")
            data=page["response"]
            posts=data["results"]
            state["pages"]+=1
            dates=[published(p) for p in posts if own(p,uid)]
            if dates:
                state["earliest"]=min(dates+[state["earliest"] or dates[0]])
                older_pages=older_pages+1 if max(dates)<start else 0
            ids={str(p["id"]) for p in posts}
            next_cursor=(data.get("cursor") or {}).get("bottom")
            if ids and ids.issubset(seen_ids):
                state["outcome"]="repeated_page"
                break
            seen_ids.update(ids)
            if older_pages>=2:
                state["outcome"]="crossed_start"
                break
            if not next_cursor or not posts:
                state["outcome"]="timeline_end" if seen_ids else "empty"
                break
            if next_cursor in seen_cursors:
                state["outcome"]="cursor_loop"
                break
            cursor=next_cursor
            seen_cursors.add(cursor)
        except (ValueError,RuntimeError,KeyError,TypeError,AttributeError,OSError) as exc:
            state.update(outcome="interrupted",error=str(exc))
            break
    if not offline: write_json(directory/"progress.json",state)
    return state

def run(folder,people,start,limit=100,workers=5,offline=False):
    stop=threading.Event()
    results=[]
    with futures.ThreadPoolExecutor(max_workers=workers) as pool:
        jobs=[pool.submit(walk,folder,p,start,limit,stop,offline) for p in people]
        for future in futures.as_completed(jobs):
            result=future.result()
            print(result["handle"],result["outcome"],result["pages"],result.get("error",""),flush=True)
            results.append(result)
    return sorted(results,key=lambda r:r["handle"].lower())

