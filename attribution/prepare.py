"""Create author-only threads and separate reference text from frozen X pages."""
import os,argparse, collections, hashlib, json, re, subprocess, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collection.timeline import read_page, published, write_json, stamp

ROOT=Path(__file__).resolve().parents[1]
HERE=ROOT/'attribution'
WINDOW=os.environ.get('ATTR_WINDOW','2026-09-22_2026-12-21')
if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}-[0-9]{2}-[0-9]{2}(?:_[A-Za-z0-9_-]+)?',WINDOW):raise ValueError('Invalid window')
WORK=ROOT/'data/attribution'/WINDOW
OUT=ROOT/'outputs/attribution'/WINDOW
CACHED=WORK/'parents'
def load(p):
    return json.loads(p.read_text(encoding='utf8'))

def index(folder):
    found={}
    for page in sorted(folder.glob('*/*.gz')):
        raw=read_page(page)
        for item in raw['response']['results']:
            for p in [item,item.get("quote")]:
                if p and p.get("id") and p.get("author"):
                    try: ref=compact(p,raw["collected_at"])
                    except (KeyError,TypeError,ValueError):continue
                    old=found.get(ref["id"])
                    if not old or (old["via_quote"] and p is item) or (not old["text"] and ref["text"]):
                        found[ref["id"]]={**ref,"via_quote":p is not item}
    for f in sorted(CACHED.glob('*.json')):
        ref=load(f)
        found.setdefault(ref["id"],ref)
    return found

def compact(p,seen):
    return dict(id=str(p["id"]),uid=str(p["author"]["id"]),handle=p["author"]["screen_name"],
                text=p.get("text") or "",url=p["url"],parent=str((p.get("replying_to") or {}).get("status") or ""),
                created_at=published(p),collected_at=seen)

def supplement(tid):
    if not re.fullmatch(r'[0-9]+',tid):return False
    url="https://api.fxtwitter.com/2/status/"+tid
    for attempt in range(2):
        r=subprocess.run(["curl","-q","-sS","--compressed","--max-time","18","--max-filesize","4000000","-w",r"\n%{http_code}",url],capture_output=True)
        raw,_,code=r.stdout.rpartition(b"\n")
        if code==b"429":raise RuntimeError("Context provider rate limited")
        try:
            p=json.loads(raw)["status"]
            if code==b'200' and str(p["id"])==tid:
                write_json(CACHED/(tid+".json"),compact(p,stamp()))
                return True
        except (TypeError,KeyError,ValueError):pass
        time.sleep(1)
    return False

def greeting(text):
    s=re.sub(r'@\w+',' ',text)
    if re.search(r'https?://|[?？]|[0-9]',s):return False
    cleaned=' '.join(re.findall(r'\w+',s.casefold()))
    if not cleaned:
        return bool(re.search(r'[🙏👍🙌💯❤️😂🥰👏🤣🔥😍😊🤝😄🎉]',s))
    return bool(re.fullmatch(r'(?:thanks(?: a lot| so much)?|thank you(?: so much)?|many thanks|thx|ty|congrats|congratulations|great post|great work|nice work|happy birthday|you re welcome|谢谢|恭喜|感谢|不客气)(?: (?:for sharing|man|sir|again))?',cleaned))

def make_units(posts,refs):
    selected={p['tweet_id']:p for p in posts}
    def chain(p,self_only):
        current=p['tweet_id'];seen={current}
        parent=p['reply_to_id']
        while parent and parent not in seen:
            if self_only and (parent not in selected or selected[parent]["user_id"]!=p["user_id"]):break
            current=parent;seen.add(current)
            parent=refs.get(current,{}).get("parent")
        return current
    groups=collections.defaultdict(list)
    for p in posts:
        groups[(p["user_id"],chain(p,True))].append(p)
    units=[];excluded=[]
    for (uid,root),members in groups.items():
        members.sort(key=lambda p:(p["created_at"],int(p["tweet_id"])))
        first=selected[root]; parent=first['reply_to_id']
        external=parent and parent in refs and refs[parent]['uid']!=uid
        if len(members)==1 and external and not first["quoted_id"] and not first.get("has_media") and not first.get("article_id") and greeting(first["author_text"]):
            excluded.append(dict(**first,reason='external_courtesy'))
            continue
        ctx=[];missing=[]
        for p in members:
            for relation,tid in (("reply",p["reply_to_id"]),("quote",p["quoted_id"])):
                if not tid or tid in {m['tweet_id'] for m in members}:continue
                ref=refs.get(tid)
                if ref and ref['created_at']<=p["created_at"] and ref["text"]:
                    ctx.append(dict(relation=relation,for_id=p['tweet_id'],**ref))
                else:missing.append(dict(relation=relation,id=tid,for_id=p["tweet_id"]))
        units.append(dict(unit_id=root,user_id=uid,handle=first["handle"],researcher_id=first["researcher_id"],
            conversation_id=chain(first,False),author=members,context=ctx,missing=missing,
            available_at=max(p['created_at'] for p in members),
            observed_at=max([p['collected_at'] for p in members]+[c['collected_at'] for c in ctx])))
    return sorted(units,key=lambda x:(x['available_at'],x['unit_id'])),excluded

def prepare(fetch=False):
    folder=ROOT/'data/timelines'/WINDOW
    people={p["handle"]:p for p in load(folder/'manifest.json')['people']}
    pilot=load(HERE/'pilot.json')
    roles=load(HERE/'seed_roles.json')
    if len(set(pilot))!=len(pilot) or any(roles.get(h) not in ('researcher','technical_founder') for h in pilot):
        raise ValueError("Unreviewed researcher or technical founder")
    roster={h:{**people[h],"seed_role":roles[h],"weight":1} for h in pilot}
    if any(not p['collectable'] or p['split']!='development' for p in roster.values()):raise ValueError('Invalid pilot')
    posts=[p for p in load(ROOT/'outputs/history'/WINDOW/'posts.json') if p['handle'] in roster]
    if any(p['user_id']!=roster[p["handle"]]['user_id'] for p in posts):raise ValueError('ID conflict')
    refs=index(folder)
    missing={p[k] for p in posts for k in ('reply_to_id','quoted_id') if p[k] and p[k] not in refs}
    if fetch and missing:
        with ThreadPoolExecutor(max_workers=4) as pool:
            print('parents retrieved',sum(pool.map(supplement,sorted(missing))),'of',len(missing))
        refs=index(folder)
    units,excluded=make_units(posts,refs)
    write_json(WORK/'units.json',units)
    write_json(OUT/'excluded.json',excluded)
    write_json(OUT/'sample.json',list(roster.values()))
    stats=dict(authors=len(roster),posts=len(posts),excluded=len(excluded),units=len(units),
       self_threads=sum(len(x['author'])>1 for x in units),merged=sum(len(x['author'])-1 for x in units),
       contexts=sum(len(u['context']) for u in units),missing=sum(len(u['missing']) for u in units))
    write_json(OUT/'preparation.json',stats)
    print(stats)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--fetch-missing',action='store_true')
    prepare(ap.parse_args().fetch_missing)
