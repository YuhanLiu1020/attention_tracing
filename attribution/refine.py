"""Combine two passes while requiring exact, verifiable evidence from the author."""
import re,sqlite3
from . import build,second
from .adjudicate import TECH,FIELDS,batches,judgments,SKIP
from .prepare import ROOT,HERE,load

RULES=load(HERE/'rules_v2.json')
TYPES={}
for kind,name,*aliases in RULES['entities']:
    for text in [name,*aliases]:
        key=build.norm(text)
        if TYPES.setdefault(key,(kind,name))!=(kind,name):raise ValueError(text)
GENERIC=set(map(build.norm,RULES['ambiguous']))
STRONG={
    'experiment':r"\b(?:we|i)\s+(?:(?:actually|also|only|just|have|had)\s+)*(?:tested|tried|evaluated|benchmarked|ran experiments|experimented)\b|\b(?:I|we)['’]ve been (?:experimenting|testing|trying)\b|我们?亲自测试",
    'adopt':r"\b(?:we|i)(?:['’](?:m|re)| (?:are|am))?\s+(?:(?:also|now|currently|already|directly)\s+)*(?:use|using|running|deployed|switched to|migrated to)\b|我们?正在使用",
    'build':r"\b(?:we|i)\s+(?:(?:have|also|just|already)\s+)*(?:build|built|designed|developed|trained|implemented|created|train|worked (?:on|hard for))\b|\bwe have worked [^.]{1,50} to build\b|我们?(?:开发|训练|构建)"
}
def strong(action,q,surface):
    for hit in re.finditer(STRONG[action],q,re.I):
        for target in re.finditer(re.escape(surface),q):
            left,right=sorted([hit.start(),target.start()])
            if right-left>135 or re.search(r'[!?。]|\.\s|\b(?:if|would|could|might|wish|unless|never|not|hope|plan to)\b',q[max(left-26,0):right],re.I):continue
            if action=='adopt' and re.search(r'\bto (?:build|test|train)\b',q[left:right],re.I):continue
            return True
    return False

def typed(t):
    k=t['kind']
    pair=TYPES.get(build.norm(t['name']))
    if pair and pair==TYPES.get(build.norm(t['surface'])) :
        return dict(t,kind=pair[0],name=pair[1])
    return t

def evidence(u,t):
    """Permit a unique exact relocation within this author's thread, never fuzzy edits."""
    q=t['evidence_quote']
    matches=[i for i,a in enumerate(u['author']) if q in a['author_text']]
    if t['part'] not in matches and len(matches)==1 and t['ref']==-1:
        t=dict(t,part=matches[0])
    return t

def resolve(u,candidate,result,seq):
    verdict,at=result
    decision=verdict[0]
    raw={k:candidate[k] for k in FIELDS}
    t=evidence(u,typed(raw))
    notes=[]
    when=max(at,candidate['at'],RULES['effective_at'])
    def checked(item):
        row=build.checked(u,item,when,seq)
        if row['reason']=='unverified_entity_alias' and TYPES.get(build.norm(item['surface']))==(item['kind'],item['name']):
            row.update(reason='',verdict='eligible')
        return row
    # A direct first-person trial of named tools can appear as a list.
    explicit_trial=(decision=='context' and t['kind'] not in TECH and t['role']=='focus'
        and t['action']=='experiment' and re.search(r'(?i)\b(?:we|I) (?:only |also |just )?(?:tried|tested) [^.!?;]{0,96}'+re.escape(t['surface']),t['evidence_quote'])
        and strong('experiment',t['evidence_quote'],t['surface'])
        and checked(t)['verdict']=='eligible' and not re.search(r'(?i)\b(?:with|using|on|via|except|without|but|against)\b',t['evidence_quote']))
    if explicit_trial:notes.append('explicit_trial')
    if decision not in SKIP and raw['role']=='focus' and raw['action']!='mention':
        _,part,s,q=verdict
        alt=typed(dict(raw,part=part,surface=s,evidence_quote=q,ref=-1,action='discuss'))
        alt=evidence(u,alt)
        valid=0<len(s)<=160 and 0<len(q)<=600 and checked(alt)['verdict'] in ('eligible','proposed')
        # The verifier cannot repair a technical label by inventing another anchor.
        if valid and (t['kind'] not in TECH or t['surface'] in q or build.norm(s)==build.norm(t['surface'])):
            if checked(dict(t,action='discuss'))['verdict']=='review':
                t=alt
                notes.append('verified_quote')
        desired=raw['action']
        if desired=='discuss' and decision=='discuss' and re.search(
                r"\b(?:we|i) (?:directly |currently )?use "+re.escape(t['surface'])+r"(?=\s|[.,!])",t['evidence_quote'],re.I):
            desired='adopt'
        if desired in STRONG or decision in STRONG:
            options=[desired,decision]
            desired='discuss'
            for act in options:
                if act in STRONG and strong(act,t['evidence_quote'],t['surface']):
                    desired=act
                    break
            if desired=='discuss' and decision!='discuss' and raw['action'] in STRONG and not re.search(
                    r'open.sourc|introducing|our method|our new|our first step',t['evidence_quote'],re.I):
                notes.append('uncertain_action')
        elif decision=='question' and '?' in t['evidence_quote']:
            desired='question'
        t=dict(t,action=desired)
    if raw['action']=='build' and raw['role']=='focus' and decision not in SKIP and t['ref']==-1 and 0<=t['part']<len(u['author']):
        body=u['author'][t['part']]['author_text']
        match=re.search(re.escape(t['surface'])+r"[^.?!\n]{3,160}\. We (?:built|created|developed) it\b[^.?!\n]*[.?!]",body)
        if match and decision=='build':
            t=dict(t,evidence_quote=match.group(),action='build')
            notes.append('explicit_creation')
        if t['kind']=='dataset' and re.search(r'(?i)\bwe (?:already )?generated \d',t['evidence_quote']) and re.search(r'(?i)our [^.!?]{0,32}data:',t['evidence_quote']):
            t=dict(t,action='build')
            notes.append('generated_data')
    if t['action']=='question' and 'verified_quote' in notes and decision=='discuss':
        t=dict(t,action='discuss')
    if 'verified_quote' in notes:
        t=dict(t,relation='unknown',stance='unknown')
    row=checked(t)
    if 'generated_data' in notes and row['reason']=='personal_action_unconfirmed':
        row.update(verdict='eligible',reason='')
    if row['kind'] not in TECH and build.norm(row['surface']) in GENERIC:
        row.update(verdict='review',reason='unnamed_entity')
    if raw['role']=='focus' and raw['action']!='mention':
        if decision in SKIP and not explicit_trial:
            row.update(verdict='review' if decision=='unclear' else 'excluded',reason='judge_'+decision)
        elif 'uncertain_action' in notes:
            row.update(verdict='review',reason='personal_action_unconfirmed')
    if row['verdict'] in ('eligible','proposed'):
        q=row['evidence_quote']
        if 'verified_quote' in notes and any(raw['evidence_quote'] in c['text'] for c in u['context']):
            if row['kind'] not in TECH and decision=='discuss' and row['ref']==-1 and len(q.split())>=6:
                row.update(action='discuss',strength=1,relation='unknown',stance='unknown')
                notes.append('author_only_discussion')
            else:
                row.update(verdict='review',reason='context_quote_conflict')
        elif re.search(r"(?i)\bis (?:just |really )?so (?:smart|good|impressive|great)\b",q) and len(q.split())<12:
            row.update(verdict='review',reason='weak_evidence')
        elif re.match(r'(?i)^(summary of .*call\b|definitely hyped for|super happy to see|I.m very excited by)',q):
            row.update(verdict='review',reason='weak_evidence')
        elif re.match(r'(?i)^(congrats|congratulations)\b',q) and not re.search(r'\d+(?:\.\d+)?%',q):
            row.update(verdict='review',reason='weak_evidence')
    if row['part']!=raw['part']:notes.append('reanchored')
    if row['action']!=raw['action']:notes.append(raw['action']+'→'+row['action'])
    if row['kind']!=raw['kind']:notes.append(raw['kind']+'→'+row['kind'])
    row.update(event_id='v2-'+row['event_id'],original_kind=raw['kind'],alias_version=RULES['version'],
               source_pass=candidate['source'],original_action=raw['action'],judge=decision,changes=','.join(notes),
               raw_candidate=candidate,verification=verdict)
    return row

def process():
    units=[];events=[]
    db=sqlite3.connect((ROOT/'data/attention.sqlite').as_uri()+'?mode=ro',uri=True)
    try:
        for u,rs in batches():
            units.append(u)
            for a in u['author']:
                original=db.execute("SELECT researcher_id,author_text,created_at,url FROM tweets WHERE id=?",(a['tweet_id'],)).fetchone()
                if original!=(u['researcher_id'],a['author_text'],a['created_at'],a['url']):raise ValueError(a['tweet_id'])
            if rs:
                for i,(r,v) in enumerate(zip(rs,judgments(u,rs),strict=True)):
                    events.append(resolve(u,r,v,i))
    finally:db.close()
    return units,events

# Applied after candidate generation so edits to the release gate do not
# invalidate expensive semantic proposals. Never auto-promote a proposal here.
def release_gate(events):
    papers={(x['tweet_id'],build.norm(x['evidence_quote'])) for x in events
            if x['kind']=='paper' and x['verdict']=='eligible'}
    for r in events:
        if r['verdict'] not in ('eligible','proposed'):continue
        q=r['evidence_quote']
        key=(r['tweet_id'],build.norm(q))
        reason=None
        if r['kind'] in ('model','project','product') and key in papers and re.search(r'(?i)paper|arxiv|preprint',q):
            reason='paper_overlap'
        if r['kind'] in TECH:
            if ' + ' in r['canonical']:
                reason='compound_topic'
            elif r['leaf'] in ('model_evaluation','software_evaluation') and not re.search(
                    r'(?i)eval|test|assess|benchmark|metric|rate|score|bug|measure|accuracy|false positive|repo|harness|recall|precision|results|cost|performance|progress|bench|eci|leaderboard|ranking|评测|基准|评估|测试|分数|准确率',q):
                reason='evaluation_unconfirmed'
            elif re.fullmatch(r'(?i)(?:many )?more [\w -]+ results[.!]?',q.strip()):
                reason='weak_evidence'
            elif r['leaf']=='developer_tools' and not re.search(r'(?i)cod(?:e|ing)|dev|program|software|debug|编程|开发|代码',q):
                reason='domain_unconfirmed'
            elif re.fullmatch(r'(?i)the bottleneck (?:now )?is \w+ only[.!]?',q.strip()):
                reason='domain_unconfirmed'
        if reason:
            r.update(verdict='review',reason=reason)
            r['changes']+=',release_review' if r['changes'] else 'release_review'
