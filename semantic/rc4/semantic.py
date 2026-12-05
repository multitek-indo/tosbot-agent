#!/usr/bin/env python3
"""RC4 local semantic sidecar. Production SQLite is opened in mode=ro only."""
import argparse, hashlib, heapq, json, os, re, shutil, sqlite3, time
from pathlib import Path
from contextlib import contextmanager

ROOT=Path('/var/lib/tosbot-ai/semantic')
PROD=Path('/var/lib/tosbot-ai/intelligence/intelligence.sqlite3')
CONFIG=Path('/etc/tosbot-ai/intelligence.json')
MODEL=Path('/opt/tosbot-semantic/models/multilingual-e5-small')
DIM=384
BATCH=512

def digest(row):
    return hashlib.sha256(json.dumps(list(row[1:]),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def source_key(c):
    return hashlib.sha256(json.dumps([c['source'],c['dav_url'],c['dav_user'],c['dav_password_file']],ensure_ascii=False).encode()).hexdigest()

def validate(con,c):
    m=dict(con.execute('SELECT key,value FROM meta'))
    if not c.get('enabled') or c.get('source')!='webdav' or m.get('ready')!='1' or m.get('source_id')!=source_key(c):
        raise RuntimeError('Knowledge source not ready or changed')
    if time.time()-float(m.get('last_sync','0'))>min(26,max(1,float(c.get('max_age_hours',26))))*3600:
        raise RuntimeError('Knowledge source stale')
    return m['source_id']

@contextmanager
def source(path=PROD):
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=10)
    try:
        c.execute('PRAGMA query_only=ON'); c.execute('BEGIN'); yield c
    finally: c.close()

@contextmanager
def store(path,readonly=False):
    c=sqlite3.connect(path.as_uri()+'?mode=ro' if readonly else path,uri=readonly,timeout=10)
    try:
        if not readonly:
            c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA secure_delete=ON')
            c.executescript('CREATE TABLE IF NOT EXISTS vectors(id INTEGER PRIMARY KEY, digest TEXT NOT NULL, vector BLOB NOT NULL); CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value TEXT NOT NULL);')
        else: c.execute('PRAGMA query_only=ON'); c.execute('BEGIN')
        with c: yield c
    finally: c.close()

def state(c): return dict(c.execute('SELECT key,value FROM state'))
def put(c,**kw): c.executemany('INSERT OR REPLACE INTO state VALUES(?,?)',[(k,str(v)) for k,v in kw.items()])

def reconcile(src, dst, key, model, limit=BATCH):
    """Called with a consistent read transaction; no deletion until scan succeeds."""
    old=state(dst)
    reset=(old.get('source')!=key or old.get('model')!=model)
    known={} if reset else dict(dst.execute('SELECT id,digest FROM vectors'))
    stale=set(known); pending=[]; total=matched=0; changed=[]
    for row in src.execute('SELECT rowid,path,page,body FROM chunks ORDER BY rowid'):
        total+=1; rid=row[0]; sig=digest(row)
        stale.discard(rid)
        if known.get(rid)==sig: matched+=1; continue
        if rid in known: changed.append(rid)
        if len(pending)<limit: pending.append((rid,sig,row[1]+'\n'+row[3]))
    with dst:
        if reset: dst.execute('DELETE FROM vectors')
        else: dst.executemany('DELETE FROM vectors WHERE id=?',((i,) for i in stale.union(changed)))
        put(dst,source=key,model=model,total=total,matched=matched,updated=int(time.time()))
    return total,pending

def model_key():
    return hashlib.sha256(b'rc4-mean-pool-v1\n'+(MODEL/'SHA256SUMS').read_bytes()).hexdigest()

class Engine:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np=np
        self.tok=Tokenizer.from_file(str(MODEL/'onnx/tokenizer.json'))
        self.tok.enable_truncation(max_length=512)
        pad=self.tok.token_to_id('<pad>')
        if pad is None: raise RuntimeError('Missing padding token')
        self.tok.enable_padding(pad_id=pad,pad_token='<pad>')
        options=ort.SessionOptions(); options.intra_op_num_threads=1; options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(MODEL/'onnx/model.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    def embed(self,texts):
        np=self.np
        enc=self.tok.encode_batch(texts)
        ids=np.asarray([x.ids for x in enc],dtype=np.int64); masks=np.asarray([x.attention_mask for x in enc],dtype=np.int64)
        fields={'input_ids':ids,'attention_mask':masks,'token_type_ids':np.zeros_like(ids)}
        outputs=self.session.run(None,{x.name:fields[x.name] for x in self.session.get_inputs()})
        hidden=next(x for x in outputs if x.ndim==3 and x.shape[-1]==DIM)
        mask=masks[...,None]; pooled=(hidden*mask).sum(axis=1)/np.maximum(mask.sum(axis=1),1)
        v=pooled/np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)
        if v.shape!=(len(texts),DIM) or not np.isfinite(v).all(): raise RuntimeError('Invalid embeddings')
        return v.astype('<f4')

def run():
    started=time.monotonic(); cfg=json.loads(CONFIG.read_text()); model=model_key()
    if shutil.disk_usage(ROOT).free<10*1024**3: raise RuntimeError('Disk reserve reached')
    with store(ROOT/'semantic.sqlite3') as dst:
        with source() as src:
            try: key=validate(src,cfg)
            except RuntimeError:
                print('RC4 deferred: source not ready/stale',flush=True); return
            total,jobs=reconcile(src,dst,key,model)
        print(f'RC4 snapshot total={total} queued_this_batch={len(jobs)}',flush=True)
        if jobs:
            engine=Engine()
            for i in range(0,len(jobs),2):
                if time.monotonic()-started>480: break
                batch=jobs[i:i+2]; vs=engine.embed(['passage: '+r[2] for r in batch])
                # Validate row identity again before publishing; changed chunks are deferred.
                with source() as src:
                    try: current=validate(src,json.loads(CONFIG.read_text()))
                    except RuntimeError: break
                    if current!=key: break
                    valid=[]
                    for (rid,sig,_),v in zip(batch,vs):
                        r=src.execute('SELECT rowid,path,page,body FROM chunks WHERE rowid=?',(rid,)).fetchone()
                        if r and digest(r)==sig: valid.append((rid,sig,v.tobytes()))
                with dst:
                    dst.executemany('INSERT OR REPLACE INTO vectors VALUES(?,?,?)',valid)
                    put(dst,updated=int(time.time()))
                if (i+2)%32==0: print(f'RC4 batch progress {min(i+2,len(jobs))}/{len(jobs)}',flush=True)
        n=dst.execute('SELECT count(*) FROM vectors').fetchone()[0]
        print(f'RC4 vectors={n} snapshot_chunks={total} (next scan reconciles changes)',flush=True)

def keyword(src,q):
    stop=set('apa yang dan di dari untuk cara bagaimana kenapa mengapa sering mesin ini itu tidak'.split())
    terms=list(dict.fromkeys(t for t in re.findall(r'[^\W_]+',q.lower()) if t not in stop and len(t)<=64))[:16]
    if not terms: return []
    return [r[0] for r in src.execute('SELECT rowid FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks,2,0,1) LIMIT 30',(' OR '.join('"'+t+'"' for t in terms),))]

def rrf(*rankings):
    scores={}
    for ranking in rankings:
        for rank,rid in enumerate(ranking,1): scores[rid]=scores.get(rid,0)+1/(60+rank)
    return sorted(scores,key=lambda rid:(-scores[rid],rid))

def search(q):
    import numpy as np
    if not q.strip() or len(q)>2000: raise ValueError('Query length')
    cfg=json.loads(CONFIG.read_text()); path=ROOT/'semantic.sqlite3'; semantic=[]
    with source() as src:
        key=validate(src,cfg); kw=keyword(src,q)
        if path.exists():
            with store(path,True) as dst:
                st=state(dst)
                if st.get('source')==key and st.get('model')==model_key():
                    try:
                        query=Engine().embed(['query: '+q])[0]; heap=[]
                        cur=dst.execute('SELECT id,digest,vector FROM vectors')
                        while True:
                            batch=cur.fetchmany(1024)
                            if not batch: break
                            batch=[r for r in batch if len(r[2])==DIM*4]
                            if not batch: continue
                            matrix=np.frombuffer(b''.join(r[2] for r in batch),dtype='<f4').reshape(-1,DIM)
                            scores=matrix@query
                            for i,score in enumerate(scores):
                                if not np.isfinite(score): continue
                                rid,sig,_=batch[i]; item=(float(score),rid,sig)
                                if len(heap)<100: heapq.heappush(heap,item)
                                elif item>heap[0]: heapq.heapreplace(heap,item)
                        for score,rid,sig in sorted(heap,reverse=True):
                            row=src.execute('SELECT rowid,path,page,body FROM chunks WHERE rowid=?',(rid,)).fetchone()
                            if row and digest(row)==sig: semantic.append(rid)
                            if len(semantic)>=30: break
                    except Exception as e: print('Semantic fallback:',type(e).__name__)
        print('Keyword candidates:',len(kw),'Semantic candidates:',len(semantic))
        seen=set(); n=0
        for rid in rrf(kw,semantic):
            row=src.execute('SELECT rowid,path,page,body FROM chunks WHERE rowid=?',(rid,)).fetchone()
            if not row or (row[1],row[2]) in seen: continue
            seen.add((row[1],row[2])); n+=1; print(f'{n}. {row[1]} | {row[2]}')
            if n>=5: break
        print('Candidate references only; verify content and model before use.')

def audit():
    cfg=json.loads(CONFIG.read_text()); path=ROOT/'semantic.sqlite3'
    with source() as src:
        print('Live chunks:',src.execute('SELECT count(*) FROM chunks').fetchone()[0])
        try: key=validate(src,cfg)
        except RuntimeError: key=None
        print('Source ready:',bool(key))
    if not path.exists(): print('Vector store not initialized'); return
    with store(path,True) as dst:
        st=state(dst); n=dst.execute('SELECT count(*) FROM vectors').fetchone()[0]
        print('Stored vectors:',n,'Last snapshot chunks:',st.get('total','?'))
        print('Source/model match:',bool(key and st.get('source')==key and st.get('model')==model_key()))
        print('Last update epoch:',st.get('updated','?')); print('Vector DB MiB:',round(path.stat().st_size/1048576,2))
        print('Counts are snapshot-based; live coverage may differ.')

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['run','audit','search']); p.add_argument('query',nargs='?',default=''); a=p.parse_args()
    try:
        if a.action=='search': search(a.query)
        elif a.action=='run': run()
        else: audit()
    except Exception as e:
        print('RC4 failed:',type(e).__name__,flush=True); raise SystemExit(1)
