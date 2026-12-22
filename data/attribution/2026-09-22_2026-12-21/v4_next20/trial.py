"""Frozen V4 cross-author backtest. Run in the isolated project copy only."""
from collections import Counter
from pathlib import Path
import copy,json,os,getpass
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import argparse
from attribution.tree import increment as inc, clean
from attribution.tree.consolidate import CACHE,BASE,DEST
from attribution.tree.pipeline import load,write_json,Runner
from attribution.prepare import WINDOW,ROOT

project=Path('/Users/yuhan/Documents/internship/attention_tracing')
report=ROOT/'results'
assert ROOT.resolve()!=project.resolve()
inc.LINK+='\n只输出符合上面结构的 JSON 对象。'

class TrialRunner(Runner):
    def fill(self,tasks):
        missing=[t for t in tasks if not t[0].exists()]
        if not missing:return
        stage=missing[0][0].parent.name
        if stage=='increment-links' and len(missing)==1 and len(tasks)>1:
            path,body,fn=missing[0]
            items=json.loads(body['messages'][1]['content'])['items']
            registry=inc.read_active(DEST/'active_registry.json')
            jobs=[inc.grouping([dict(canonical=t,evidence_quote=q)],registry) for i,t,q in items]
            unique=list({j[0]:j for j in jobs}.values())
            super().fill([j for j in unique if j[0]!=path])
            rows=[]
            for i,j in enumerate(jobs):
                d,at=inc.second.read(j)
                rows.append([i,*d[0]])
            obj=dict(rows=rows)
            fn(obj)
            write_json(path,dict(at=at,decision=obj,split=[j[0].name for j in jobs]))
            return
        if stage=='increment-links' and len(missing)==len(tasks):
            super().fill(missing[:1])
        if stage!='incoming-v4':
            try:return super().fill(tasks)
            except SystemExit:
                if not self.key or not self.args.online or inc.second.infer.stop.is_set():raise
        if not self.args.online:raise SystemExit('Missing caches')
        if not self.key:self.key=os.environ.get('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek key (hidden): ')
        pending=[t for t in missing if not t[0].exists()]
        def retry(task):
            path,request,validate=task
            body=copy.deepcopy(request)
            fmt='严格按规定的 JSON 结构、字段类型、枚举和数组长度输出。不要 Markdown。逐项检查编号、字段和英文单词数，技术名称仅限2至4个空格分隔的英文单词。'
            if stage=='incoming-v4':fmt+='输出规范：'+json.dumps(inc.second.SCHEMA,ensure_ascii=False)
            body['messages'][0]['content']+='\n'+fmt
            repair=CACHE/'retry'/stage/path.name
            code=inc.second.execute((repair,body,validate),self.key.strip(),self.budget)
            if code in ('ok','cached'):
                answer=load(repair)
                validate(answer['decision'])
                write_json(path,dict(answer,format_retry=True))
            return code
        with ThreadPoolExecutor(max_workers=self.args.workers) as pool:
            print('Format retry',stage,Counter(pool.map(retry,pending)),flush=True)
        if any(not t[0].exists() for t in pending):raise SystemExit('Retry failed: '+stage)
def prepare():
    people=load(project/'researchers/panel.json')
    posts=load(project/'outputs/history'/WINDOW/'posts.json')
    counts=Counter(p['user_id'] for p in posts)
    old={p['user_id'] for p in load(BASE/'sample.json')}
    eligible=[p for p in people if p['cohort']=='panel' and p['collectable'] and p['user_id'] not in old
              and 0<counts[p['user_id']]<=600]
    sample=[]
    for group in sorted({p['stratum'] for p in eligible}):
        options=sorted([p for p in eligible if p['stratum']==group],
                       key=lambda p:(['development','validation','test'].index(p['split']),-counts[p['user_id']],p['handle']))
        for p in options[:4]:
            row={k:p[k] for k in ('user_id','id','handle','name','stratum','split','listed_role')}
            row.update(posts=counts[p['user_id']],seed_role='technical_founder' if 'founder' in (p['listed_role'] or '').lower() else 'researcher')
            sample.append(row)
    ids={p['user_id'] for p in sample}
    assert len(ids)==len(sample)==20 and not old&ids
    selected=[p for p in posts if p['user_id'] in ids]
    assert all(p['researcher_id']=='xid_'+p['user_id'] and WINDOW[:10]<=p['created_at'][:10]<WINDOW[11:21] for p in selected)
    assert len({p['tweet_id'] for p in selected})==len(selected)
    write_json(report/'sample.json',sample)
    write_json(CACHE/'trial_posts.json',selected)
    write_json(report/'initial_registry.json',load(DEST/'active_registry.json'))
    print('People',len(ids),'overlap',len(ids&old),'posts',len(selected),Counter(p['split'] for p in sample))
    print([(p['handle'],p['posts']) for p in sample])

def batch(online=False,plan=False):
    # Replay the same real dates with an earlier lower bound in this process only.
    inc.WINDOW=WINDOW[:10]+'_'+WINDOW[:10]
    sample=load(report/'sample.json')
    posts=load(CACHE/'trial_posts.json')
    if (CACHE/'pending.json').exists():clean.rebuild()
    s=inc.state()
    raw=inc.from_posts(posts,sample,set(s['seen']))
    failed=[u for u in raw if u['unit_id'] in {'2106070869269533141','2121275938247733758'}]
    if failed:write_json(report/'failed.json',[dict(unit=u['unit_id'],handle=u['handle'],url=u['author'][0]['url'],stage='incoming-v4',reason='ValueError') for u in failed])
    raw=[u for u in raw if u not in failed]
    units=inc.unseen(raw,s['seen'])
    print('Units',len(units),'author posts',sum(len(u['author']) for u in units),
          'authors',len({u['researcher_id'] for u in units}),'missing refs',sum(len(u['missing']) for u in units))
    if plan:
        assert len({u['researcher_id'] for u in units})==20
        return
    assert s['seen'] or load(DEST/'active_registry.json')==load(report/'initial_registry.json')
    inc.ingest(raw,s,TrialRunner(SimpleNamespace(online=online,budget=1.5,workers=8)))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--online',action='store_true')
    args=parser.parse_args()
    if args.prepare:prepare()
    batch(args.online,args.prepare)
