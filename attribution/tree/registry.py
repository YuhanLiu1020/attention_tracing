"""Fail closed on legacy/unfiltered vocabularies. Admit only active parent-child paths."""
from .naming import canonical_key as key, same_node, title
from .pipeline import load
from pathlib import Path

def read_active(path):
    path=Path(path)
    if path.name=='anchors.json' and path.parent.name=='v3':
        path=path.parent.parent/'v4'/'active_registry.json'
    if path.name=='anchors.json' and path.with_name('active_registry.json').exists():
        path=path.with_name('active_registry.json')
    entries=load(path)
    out={}
    for k,r in entries.items():
        if not isinstance(r,dict):raise ValueError('Use V4 active_registry.json')
        if r.get('status')!='active':continue
        label,p=title(r['name']),title(r['parent'])
        if k!=key(label) or k!=r['canonical_key']:raise ValueError('Bad canonical key '+k)
        if not r['definition'].strip() or not r['excludes'].strip():raise ValueError('Missing boundary')
        if r['kind']=='parent' and label!=p:raise ValueError('Bad parent')
        if r['kind'] not in ('parent','term'):raise ValueError('Bad node type')
        if r['kind']=='term' and same_node(label,p):continue
        out[k]=dict(r,name=label,parent=p)
    return {k:r for k,r in out.items() if out.get(key(r['parent']),{}).get('kind')=='parent'}

CORRECTION="""
ANCHORS 只用于核对命名，不提供作者证据。先用作者原文判断关注点，再选择对象、任务、机制和范围均等价的锚点。遇到更具体的问题就保留区分词，不能因为同属一个技术方向而替换成母概念。和母概念同义只记录直接关注，不另造子词。注意每个候选的 definition 和 excludes，排除范围优先。术语使用 2–4 个英文单词的 Title Case，保留 LLM、RLHF、VLA、AI 等缩写以及有意义的技术限定。禁止泛化论文、产品或公司名，原文和动作判定仍按原有规则执行。
"""
