"""Independent second pass. No credentials or network access during offline builds."""
import argparse, concurrent.futures, copy, getpass, hashlib, json, os, time
from . import infer
from .prepare import HERE, WORK, load, write_json, stamp

CACHE = WORK / 'v2'
SYSTEM = (HERE / 'recheck.txt').read_text() + json.dumps(infer.TAX['sectors'],ensure_ascii=False)
SCHEMA = copy.deepcopy(infer.SCHEMA)
SCHEMA['properties']['targets']['items']['properties']['kind']['enum'].extend(['benchmark','dataset'])
SCHEMA['properties']['targets']['maxItems'] = 12

def check(obj):
    return infer.validate(obj,SCHEMA)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def job(stage,uid,system,user,schema,limit,validate):
    body=dict(model=infer.MODEL,thinking={'type':'disabled'},temperature=0,max_tokens=limit,
              response_format={'type':'json_object'},messages=[dict(role='system',content=system),dict(role='user',content=user)])
    sig=digest([body,schema])
    return CACHE/stage/(uid+'-'+sig[:20]+'.json'),body,validate

def recheck(u):
    # Opt in with a frozen earlier lexicon. No change to V2 cache keys by default.
    if os.environ.get("ATTR_ANCHORS"):
        from .tree.incoming import task
        return task(u, os.environ["ATTR_ANCHORS"])
    return job('responses',u['unit_id'],SYSTEM,infer.payload(u),SCHEMA,4000,check)

def read(task):
    path,_,validate=task
    obj=load(path)
    return validate(obj['decision']),obj['at']

def execute(task,key,budget):
    path,body,validate=task
    if path.exists():
        read(task)
        return 'cached'
    encoded=json.dumps(body,ensure_ascii=False).encode()
    fee=((len(encoded)+256)*.30+body['max_tokens']*1.20)/1e6
    for attempt in range(3):
        if infer.stop.is_set() or not budget.reserve(fee):
            return 'stopped'
        entry=dict(job=path.stem,stage=path.parent.name,at=stamp(),upper_usd=fee,status='unknown')
        content_received=False
        try:
            result=infer.request(key,encoded)
            usage=result['usage']
            entry.update(prompt=usage['prompt_tokens'],completion=usage['completion_tokens'])
            entry['upper_usd']=(entry['prompt']*.3+entry['completion']*1.2)/1e6
            content=result['choices'][0]['message']['content']
            content_received=isinstance(content,str) and bool(content.strip())
            decision=json.loads(content)
            validate(decision)
            write_json(path,dict(at=stamp(),model=result.get('model'),usage=usage,decision=decision))
            entry['status']='ok'
            return 'ok'
        except infer.ApiError as exc:
            entry['status']='http_'+str(exc.code)
            if exc.code in (400,401,402,403,404,429):
                infer.stop.set()
        except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
            entry['status']=type(exc).__name__ if content_received else 'transport_or_envelope'
        finally:
            budget.charge(fee,entry)
        if infer.stop.is_set(): break
        time.sleep(1+attempt)
    return entry['status']

def run(tasks,args):
    tasks=[task for task in tasks if not task[0].exists()][:args.limit]
    if not tasks: return
    budget=infer.Budget(args.budget)
    print('pending',len(tasks),'used_upper_usd',round(budget.spent,5),flush=True)
    key=os.environ.get('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek key (hidden): ')
    if not key: raise SystemExit('Missing key')
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending=[pool.submit(execute,t,key.strip(),budget) for t in tasks]
        counts={}
        for n,f in enumerate(concurrent.futures.as_completed(pending),1):
            status=f.result()
            counts[status]=counts.get(status,0)+1
            if n%40==0 or n==len(tasks):print(n,counts,round(budget.spent,5),flush=True)
    if counts.get('ok')!=len(tasks): raise SystemExit(2)

def arguments():
    p=argparse.ArgumentParser()
    p.add_argument('--limit',type=int)
    p.add_argument('--workers',type=int,choices=range(1,17),default=8)
    p.add_argument('--budget',type=float,default=5)
    return p.parse_args()

if __name__=='__main__':
    units=load(WORK/'units.json')
    run([recheck(u) for u in sorted(units,key=lambda u:digest(u['unit_id']))],arguments())
