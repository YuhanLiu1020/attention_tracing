"""Canonical surface names, independent of the choice of LLM."""
import re, unicodedata, json
from pathlib import Path
from functools import lru_cache

STYLE=json.loads(Path(__file__).with_name('style.json').read_text())
PROPER={x.casefold():x for x in STYLE['proper']}
DASH=re.compile(r'[\-\u2010-\u2015\u2212\ufe63\uff0d]+')
def canonical_key(name):
    return ''.join(c for c in unicodedata.normalize('NFKC',name).casefold() if c.isalnum())

COMPOUNDS=[]
for text in sorted(STYLE['compounds'],key=len,reverse=True):
    pattern=r'(?<![A-Za-z0-9])'+r'[ -]+'.join(map(re.escape,re.split('[- ]',text)))+r'(?![A-Za-z0-9])'
    COMPOUNDS.append((re.compile(pattern,re.I),text))

@lru_cache(maxsize=4096)
def title(name):
    s=unicodedata.normalize('NFKC',name).replace('\u200b','').strip()
    s=re.sub(r'(?i)\b(?:[a-z]\.){2,}',lambda m:m.group().replace('.',''),s)
    s=re.sub(r'(?i)\bR&D\b','RD',s)
    s=re.sub(r'\s*-\s*','-',DASH.sub('-',s)).replace('_',' ')
    s=re.sub(r"(?<![0-9])\.|\.(?![0-9])", " ", s)
    s=re.sub(r"[^a-zA-Z0-9. -]+"," ",s)
    s=' '.join(s.split()).strip('-')
    def cap(m):
        word=m.group().lower()
        if word in PROPER:return PROPER[word]
        if m.start() and word in ('of','to','in','at','on','for','by','the','via'):return word
        return word.capitalize()
    s=re.sub(r'[a-zA-Z0-9]+',cap,s)
    for pat,text in COMPOUNDS:
        s=pat.sub(text,s)
    if ' ' not in s and '-' in s:
        s=s.replace('-', ' ',1)
    if not 2<=len(s.split())<=4 or not re.fullmatch(r'[A-Za-z0-9]+(?:[. -][A-Za-z0-9]+)*',s):
        raise ValueError('Expected a 2–4 word technical name: '+s)
    return s

# Compare final nouns, never stem unrelated terms or treat acronym endings as plurals.
def singular(name):
    key=canonical_key(name)
    word=re.split(r'[\s-]+',name.strip())[-1].casefold()
    if word in ('analysis','physics','robotics','mathematics','economics','ethics','news','series','data','bias','status','access','process','consciousness','business'):return key
    if word in ('llms','lrms','vlas','vlms','gpus','apis'):return key[:-1]
    if word in PROPER:return key
    if word.endswith('ies') and len(word)>4:return key[:-3]+'y'
    if word.endswith(('ches','shes','xes','sses','zes')):return key[:-2]
    if len(word)>3 and word.endswith('s') and not word.endswith(('ss','us','is','ics','ous')):return key[:-1]
    return key

def same_node(parent,term):
    return canonical_key(parent)==canonical_key(term) or singular(parent)==singular(term)
