"""DeepSeek extractor. Network is only used by this explicit command."""
import subprocess,re,argparse,concurrent.futures as futures,getpass,os,threading,time
from .prepare import HERE, WORK, load, json, hashlib, stamp, write_json

MODEL="deepseek-flash"
API="https://api.deepseek.com/chat/completions"
CACHE=WORK/'responses'
SCHEMA=load(HERE/'schema.json')
TAX=load(HERE/'taxonomy.json')
SYSTEM=(HERE/'prompt.txt').read_text(encoding="utf8")+"\n"+json.dumps(TAX['sectors'],ensure_ascii=False)
MAX_OUT=3000
lock=threading.Lock()
stop=threading.Event()

def validate(obj,schema=SCHEMA):
    if not isinstance(obj,dict) or set(obj)!={'targets'} or not isinstance(obj['targets'],list):
        raise ValueError('invalid root')
    s=schema['properties']['targets']
    if len(obj["targets"])>s["maxItems"]:raise ValueError('too many targets')
    fields=s['items']['properties']
    for t in obj["targets"]:
        if not isinstance(t,dict) or set(t)!=set(fields): raise ValueError("invalid target keys")
        for k,c in fields.items():
            v=t[k]
            if c["type"]=="integer":
                if type(v)!=int or v<c["minimum"]:raise ValueError(k)
            elif not isinstance(v,str) or not v.strip() or not c.get("minLength",1)<=len(v)<=c.get("maxLength",1000):
                raise ValueError(k)
            if "enum" in c and v not in c["enum"]:raise ValueError(k)
    return obj

def payload(u):
    ids=[p["tweet_id"] for p in u["author"]]
    context=[dict(part=ids.index(c["for_id"]),relation=c["relation"],text=c["text"][:2400]) for c in u["context"]]
    return json.dumps({"CONTEXT":context,"AUTHOR_TEXT":[p['author_text'] for p in u["author"]]},ensure_ascii=False)
def cachefile(u):
    sig=hashlib.sha256((MODEL+SYSTEM+json.dumps(SCHEMA)+payload(u)).encode()).hexdigest()[:16]
    return CACHE/(u['unit_id']+"-"+sig+".json")

class ApiError(Exception):
    def __init__(self,code):
        self.code=code

def request(key,data):
    if not re.fullmatch(r'[a-zA-Z0-9_.-]{8,200}',key):raise ApiError(401)
    # curl reads both user data and the credential from an anonymous pipe.
    spec='header = "Authorization: Bearer '+key+'"\n'
    spec+='data = '+json.dumps(data.decode(),ensure_ascii=False)+'\n'
    r=subprocess.run(['curl','-q','-sS','--proto','=https','--max-time','100','-H','Content-Type: application/json',
                      '--config','-','-w',r'\n%{http_code}',API],input=spec.encode(),capture_output=True)
    body,_,code=r.stdout.rpartition(b'\n')
    if r.returncode:raise OSError("Transport error "+str(r.returncode))
    if code!=b'200':raise ApiError(int(code or 0))
    return json.loads(body)

class Budget:
    def __init__(self,limit):
        self.limit=limit
        self.spent=0
        self.log=WORK/'usage.jsonl'
        if self.log.exists():
            self.spent=sum(json.loads(line)['upper_usd'] for line in self.log.read_text().splitlines())
    def reserve(self,fee):
        with lock:
            if self.spent+fee>self.limit:stop.set();return False
            self.spent+=fee
        return True
    def charge(self,fee,entry):
        with lock:
            self.spent+=entry['upper_usd']-fee
            with self.log.open('a',encoding='utf8') as f:f.write(json.dumps(entry)+'\n')

def extract(key,u,budget):
    file=cachefile(u)
    if file.exists():return 'cache'
    inp=payload(u)
    body=json.dumps(dict(model=MODEL,thinking={"type":"disabled"},temperature=0,max_tokens=MAX_OUT,
             response_format={"type":"json_object"},messages=[dict(role="system",content=SYSTEM),dict(role="user",content=inp)]),
             ensure_ascii=False).encode()
    for attempt in range(3):
        fee=((len(body)+256)*.30+MAX_OUT*1.20)/1e6
        if stop.is_set() or not budget.reserve(fee):return "stopped"
        item=dict(unit_id=u['unit_id'],at=stamp(),upper_usd=fee,status="unknown")
        try:
            raw=request(key,body)
            usage=raw['usage']
            item.update(prompt=usage['prompt_tokens'],completion=usage['completion_tokens'])
            item['upper_usd']=(item['prompt']*.3+item['completion']*1.2)/1e6
            decision=validate(json.loads(raw["choices"][0]["message"]["content"]))
            write_json(file,dict(unit_id=u["unit_id"],at=stamp(),model=raw.get("model",MODEL),usage=usage,decision=decision))
            item["status"]="ok"
            return "ok"
        except ApiError as ex:
            item['status']='http_'+str(ex.code)
            if ex.code in (400,401,402,403,404,429):stop.set()
        except (OSError,ValueError,KeyError,TypeError,IndexError) as ex:
            item['status']=type(ex).__name__
        finally:
            budget.charge(fee,item)
        if stop.is_set():break
        if attempt<2: time.sleep(2**(attempt+1))
    return item["status"]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--limit',type=int)
    parser.add_argument('--workers',type=int,default=8,choices=range(1,17))
    parser.add_argument('--budget',type=float,default=2)
    args=parser.parse_args()
    units=load(WORK/'units.json')
    ordered=sorted(units,key=lambda u:hashlib.sha256(u['unit_id'].encode()).digest())
    pick=[]
    for h in load(HERE/'pilot.json'):
        available=[u for u in ordered if u['handle']==h]
        if available: pick.append(max(available,key=lambda u:len(u['author'])))
    queue=[u for u in pick+[u for u in ordered if u not in pick] if not cachefile(u).exists()][:args.limit]
    budget=Budget(args.budget)
    print('requests',len(queue),'used_upper_usd',round(budget.spent,5),flush=True)
    if not queue:return
    key=os.environ.get('DEEPSEEK_API_KEY') or getpass.getpass("DeepSeek key (hidden): ")
    if not key:raise SystemExit("Missing key")
    CACHE.mkdir(parents=True,exist_ok=True)
    with futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        todo=[pool.submit(extract,key.strip(),u,budget) for u in queue]
        stats={}
        for i,job in enumerate(futures.as_completed(todo),1):
            status=job.result()
            stats[status]=stats.get(status,0)+1
            if i%50==0 or i==len(todo):print(i,stats,"upper_usd",round(budget.spent,5),flush=True)
    if len(queue)!=stats.get("ok",0):raise SystemExit(2)

if __name__=='__main__':main()
