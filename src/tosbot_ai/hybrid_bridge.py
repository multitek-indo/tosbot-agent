"""RC5b bridge. Only row IDs and digests cross local subprocess boundary."""
import hashlib,json,logging,os,re,sqlite3,subprocess,time
from collections import Counter
from pathlib import Path
from . import retrieval_guard as g
LOG=logging.getLogger(__name__)
PY='/opt/tosbot-semantic/venv/bin/python'
CHILD='/opt/tosbot-semantic/rc5b_query.py'
TIMEOUT=8

def codes(q):return re.findall(r'(?i)\bE-?\d+[A-Z]?\b',q)
def digest(row):return hashlib.sha256(json.dumps(list(row[1:]),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def allowed(row,blocked,brands,models,required):
    _,path,page,body=row
    return (path not in blocked and not g.SECRET.search(path+' '+body) and g.eligible(path,body,brands,models) and g.meaningful(body) and all(g.contains(body,x) for x in required))
def candidates(q):
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','TOKENIZERS_PARALLELISM':'false','PYTHONDONTWRITEBYTECODE':'1'}
    # Do not inherit provider credentials or other service environment values.
    env={k:v for k,v in env.items() if k in {'PATH','LANG','LC_ALL','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','TOKENIZERS_PARALLELISM','PYTHONDONTWRITEBYTECODE'}}
    p=subprocess.run([PY,'-u',CHILD],input=json.dumps({'q':q}),text=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=TIMEOUT,check=True,env=env)
    if len(p.stdout)>8192:raise ValueError('oversized response')
    payload=json.loads(p.stdout)
    if not isinstance(payload,list) or len(payload)>30:raise ValueError('invalid response')
    return payload

def fuse(kw,sem,limit=5):
    scores={}; records={}
    for ranking in (kw,sem):
        seen=set()
        for rank,row in enumerate(ranking,1):
            sig=' '.join(g.norm(row['body']).split())
            if sig in seen:continue
            seen.add(sig);scores[sig]=scores.get(sig,0)+1/(60+rank);records.setdefault(sig,row)
    out=[];pages=set();counts=Counter()
    for sig in sorted(scores,key=lambda x:-scores[x]):
        r=records[sig];p=r['path'];key=(p,r['page'])
        if key in pages or counts[p]>=2:continue
        pages.add(key);counts[p]+=1;out.append(r)
        if len(out)>=limit:break
    return out

def retrieve(con,c,q,enable=True):
    if g.SECRET.search(q):return []
    brands,models=g.scope(q);required=codes(q)
    if required and not (brands and models):return []
    kw=g.retrieve(con,c,q)
    if c.get('source')!='webdav':return [r for r in kw if all(g.contains(r['body'],x) for x in required)]
    blocked={r[0] for r in con.execute('SELECT DISTINCT path FROM chunks WHERE chunks MATCH ?',(g.SECRET_FTS,))}
    kw=[r for r in kw if allowed((None,*tuple(r)),blocked,brands,models,required)]
    sem=[]
    if enable:
        try:
            for item in candidates(q):
                if not isinstance(item,list) or len(item)!=2:continue
                rid,sig=item
                if type(rid) is not int or not isinstance(sig,str):continue
                r=con.execute('SELECT rowid,path,page,body FROM chunks WHERE rowid=?',(rid,)).fetchone()
                if r and digest(r)==sig and allowed(r,blocked,brands,models,required):
                    sem.append({k:r[k] for k in ('path','page','body')})
        except (OSError,subprocess.SubprocessError,ValueError,TypeError,sqlite3.Error):
            LOG.warning('RC5b semantic unavailable; using guarded keyword fallback');sem=[]
    return fuse(kw,sem)
