"""Optional prompt-time retrieval on raw units, before any technical labels exist."""
from functools import lru_cache
from pathlib import Path
import argparse,json
from .pipeline import valid, Runner, load, write_json, second, infer, build
from .consolidate import BASE,DEST,job
from .vector import Encoder, dot, tokens
from .registry import read_active,CORRECTION
from .naming import title, canonical_key

def partition(obj):
    if not isinstance(obj,dict) or not isinstance(obj.get('targets'),list) or len(obj['targets'])>12:
        raise ValueError('invalid targets')
    out={'targets':[],'invalid':[]}
    for r in obj['targets']:
        try:
            second.check(dict(targets=[r]))
            if r['kind'] in ('topic','problem'):r=dict(r,name=valid(title(r['name'])))
        except (TypeError,ValueError):
            out['invalid'].append(r)
        else:
            out['targets'].append(r)
    if obj['targets'] and not out['targets']:raise ValueError('all targets rejected')
    return out

@lru_cache(maxsize=4)
def _index(names,vector_path):
    enc=Encoder([k+' '+v for k,v in names],Path(vector_path))
    return enc,{name:enc.encode(name,kws,[]) for name,kws in names}

def index(path,vector_path):
    registry=read_active(path)
    names=tuple((r['name'],r['parent'] if r['kind']=='term' else r['name']) for r in registry.values())
    return _index(names,vector_path)

def recall(u,path):
    path=Path(path)
    enc,pool=index(path,BASE/'words.json.gz')
    text=' '.join(a['author_text'] for a in u['author'])
    v=enc.text(text)
    plain=' '.join(tokens(text))
    def score(n):
        return dot(v,pool[n])+.65*(' '+' '.join(tokens(n))+' ' in ' '+plain+' ')
    return sorted(pool,key=lambda n:(-score(n),n))[:7]

def task(u,path):
    candidates=recall(u,path)
    inp=json.loads(infer.payload(u))
    active=read_active(path)
    inp["ANCHORS"]=candidates
    inp["BOUNDARIES"]=[{k:active[canonical_key(n)][k] for k in ('name','parent','definition','excludes')} for n in candidates]
    system=second.SYSTEM+"""
ANCHORS 是只从作者原文召回的词表，不是作者证据。先判断是否有焦点，禁止据此新增话题。仅 topic 和 problem 的 name 必须为 2–4 个空格分隔的英文名词短语，单词内允许数字和连字符。仅当含义和粒度相等才原样复用锚点，否则提取新的精确术语，禁止只因相近而替换成上位词。surface 和 evidence_quote 必须保留作者原文。实体名称与行为规则不变。"""
    system+=CORRECTION
    return job('incoming-v4',second.digest(u['unit_id'])[:14],system,inp,3600,partition)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--anchors',type=Path,default=DEST/'active_registry.json')
    p.add_argument('--units',type=Path,required=True)
    p.add_argument('--online',action='store_true')
    p.add_argument('--workers',type=int,choices=range(1,17),default=5)
    p.add_argument('--budget',type=float,default=5)
    p.add_argument('--recall-only',action='store_true')
    args=p.parse_args()
    units=load(args.units)
    from .increment import unseen
    units=unseen(units)
    report=[]
    if not args.recall_only:Runner(args).fill([task(u,args.anchors) for u in units])
    for u in units:
        record=dict(unit_id=u['unit_id'],anchors=recall(u,args.anchors))
        if not args.recall_only:
            obj,at=second.read(task(u,args.anchors))
            record['invalid']=obj.get('invalid',[])
            record['initial_checks']=[build.checked(u,t,at,i) for i,t in enumerate(obj['targets'])]
        report.append(record)
    suffix='batch'
    path=DEST/(('recall_' if args.recall_only else 'incoming_')+suffix+'.json')
    write_json(path,report)
    print(len(report),path)
if __name__=='__main__':main()
