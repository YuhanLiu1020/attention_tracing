"""Weighted local word embeddings + sparse technical token and taxonomy features."""
from collections import Counter
from pathlib import Path
import gzip, json, math, re, subprocess, tempfile

HERE=Path(__file__).resolve().parent
STOP=set('it this we are so were was for being do if been doing will about on to in here who is of it a by as from these can each only into their over also through most after at and the our out all me with but which them i have what that be has you your any or they even more some not how up than when much well very there one many an new without really means would its than other now no get using see use'.split())
EXPAND={'llm':'language model','llms':'language models','rsi':'recursive self improvement','vlm':'vision language model','lrms':'large reasoning models','lrm':'large reasoning model','rlvr':'reinforcement learning verifiable reward','rl':'reinforcement learning','vla':'vision language action','gpu':'hardware computing','kv':'key value cache','3d':'spatial geometry','ai':'artificial intelligence'}
def tokens(s):
    parts=re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]',re.sub(r'https?://\S+|@\w+',' ',s.lower()))
    return [w for p in parts if p not in STOP for w in [p]+EXPAND.get(p,'').split()]

def unit(x):
    n=math.sqrt(sum(v*v for v in x.values()))
    return {k:v/n for k,v in x.items() if v} if n else {}

def dot(a,b):
    if len(a)>len(b):a,b=b,a
    return sum(v*b.get(k,0) for k,v in a.items())

def combine(parts):
    out=Counter()
    for data,weight in parts:
        for k,v in data.items():out[k]+=weight*v
    return unit(out)

def vocabulary(path,words,refresh):
    data=json.loads(gzip.decompress(path.read_bytes())) if path.exists() else {}
    missing=sorted(w for w in words if w not in data and w.isascii() and w.isalpha())
    if missing and refresh:
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/'encoder'
            subprocess.run(['swiftc','-module-cache-path',tmp+'/cache',str(HERE/'words.swift'),'-o',str(binary)],check=True)
            lines=subprocess.run([str(binary)],input=''.join(json.dumps(w)+'\n' for w in missing),
                capture_output=True,text=True,check=True).stdout.splitlines()
            for w,line in zip(missing,lines,strict=True):
                data[w]=[round(v,6) for v in json.loads(line)]
        if not any(data.values()):raise ValueError('No local English word embeddings')
        pending=path.with_suffix('.part')
        pending.write_bytes(gzip.compress(json.dumps(data,separators=(',',':')).encode(),mtime=0))
        pending.replace(path)
    if not data:raise ValueError('Missing vector cache. Run with --vectors on macOS.')
    return data

class Encoder:
    def __init__(self,docs,path,refresh=False):
        freq=Counter(w for d in docs for w in sorted(set(tokens(d))))
        self.vec=vocabulary(path,freq,refresh)
        self.idf={w:min(4,1+math.log((1+len(docs))/(1+n))) for w,n in freq.items()}
        self.cache={}
    def text(self,s):
        if s in self.cache:return self.cache[s]
        words={w:(1+math.log(n))*self.idf.get(w,3) for w,n in Counter(tokens(s)).items()}
        dense=Counter()
        for w,k in words.items():
            for i,v in enumerate(self.vec.get(w,[])):dense[i]+=k*v
        result=combine([(unit(dense),.78),(unit(words),.63)])
        self.cache[s]=result
        return result
    def encode(self,name,quote,leaves):
        return combine([(self.text(name),.65),(self.text(quote),.35),
                        (unit({'leaf:'+l:1 for l in leaves if l!='new'}),.42)])

def clusters(vectors,max_size=10):
    """Deterministic average-linkage cosine clustering with a prompt-size cap."""
    ids=sorted(vectors)
    sim={(a,b):dot(vectors[a],vectors[b]) for i,a in enumerate(ids) for b in ids[i+1:]}
    parts={i:[i] for i in ids}
    while sim:
        score,(a,b)=max((v,k) for k,v in sim.items())
        if score<.12: break
        merged=parts[a]+parts[b]
        for c in list(parts):
            if c in (a,b):continue
            ka,kb=tuple(sorted((a,c))),tuple(sorted((b,c)))
            sa,sb=sim.pop(ka,None),sim.pop(kb,None)
            if len(merged)+len(parts[c])<=max_size:
                sim[ka]=(sa*len(parts[a])+sb*len(parts[b]))/len(merged)
        del sim[(a,b)],parts[b]
        parts[a]=merged
    return [sorted(v) for v in parts.values()]
