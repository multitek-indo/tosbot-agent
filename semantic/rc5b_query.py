#!/usr/bin/env python3
"""Local inference helper. JSON input on stdin; only candidate IDs/digests on stdout."""
import json,sys,heapq,time,re
sys.path.insert(0,'/opt/tosbot-ai/src')
sys.path.insert(0,'/opt/tosbot-semantic/rc4')
from tosbot_ai import retrieval_guard as g
import semantic as s
import numpy as np

def search(q):
    if not isinstance(q,str) or not q.strip() or len(q)>2000 or g.SECRET.search(q):return []
    brands,models=g.scope(q);codes=re.findall(r'(?i)\bE-?\d+[A-Z]?\b',q)
    if codes and not (brands and models):return []
    cfg=json.loads(s.CONFIG.read_text())
    if cfg.get('ai_enabled'):return []
    with s.source() as src:
        key=s.validate(src,cfg)
        blocked={r[0] for r in src.execute('SELECT DISTINCT path FROM chunks WHERE chunks MATCH ?',(g.SECRET_FTS,))}
        with s.store(s.ROOT/'semantic.sqlite3',True) as dst:
            st=s.state(dst)
            if st.get('source')!=key or st.get('model')!=s.model_key():return []
            query=s.Engine().embed(['query: '+q])[0];heap=[]
            cur=dst.execute('SELECT id,digest,vector FROM vectors')
            while True:
                batch=cur.fetchmany(512)
                if not batch:break
                batch=[r for r in batch if len(r[2])==s.DIM*4]
                if not batch:continue
                scores=np.frombuffer(b''.join(r[2] for r in batch),dtype='<f4').reshape(-1,s.DIM)@query
                for (rid,sig,_),score in zip(batch,scores):
                    if not np.isfinite(score) or score<0.80:continue
                    if len(heap)>=30 and float(score)<heap[0][0]:continue
                    row=src.execute('SELECT rowid,path,page,body FROM chunks WHERE rowid=?',(rid,)).fetchone()
                    if not row or s.digest(row)!=sig:continue
                    _,path,page,body=row
                    if path in blocked or g.SECRET.search(path+' '+body) or not g.eligible(path,body,brands,models) or not g.meaningful(body) or not all(g.contains(body,x) for x in codes):continue
                    item=(float(score),rid,sig)
                    if len(heap)<30:heapq.heappush(heap,item)
                    elif item>heap[0]:heapq.heapreplace(heap,item)
            return [[rid,sig] for _,rid,sig in sorted(heap,reverse=True)]
if __name__=='__main__':
    try:print(json.dumps(search(json.loads(sys.stdin.read(16384))['q'])))
    except Exception as exc:
        print('RC5b query failed: '+type(exc).__name__,file=sys.stderr);sys.exit(1)
