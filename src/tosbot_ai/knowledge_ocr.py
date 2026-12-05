"""RC3 selective OCR, serialized after RC2. No external AI, no source writes."""
import fcntl, hashlib, json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path
from .intelligence import ROOT, config, db, meta, source_id
from .knowledge_incremental import Dav, MAX_FILE, MAX_PAGES, MIN_FREE, run as incremental
from .knowledge_sync import chunks

PAGE_BUDGET=12
LANG='eng+ind+chi_sim+jpn+chi_tra'
LABEL='halaman PDF {} (OCR)'

def schema(con):
    con.execute('CREATE TABLE IF NOT EXISTS rc3_docs(path TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status TEXT NOT NULL DEFAULT "pending", attempts INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT "")')
    con.execute('CREATE TABLE IF NOT EXISTS rc3_pages(path TEXT, page INTEGER, status TEXT, attempts INTEGER, chunks INTEGER, PRIMARY KEY(path,page))')

def fingerprint(c,r):
    return hashlib.sha256(json.dumps([source_id(c),r['path'],r['size'],r['etag'],r['modified']]).encode()).hexdigest()

def remove_ocr(con,path):
    ids=[r[0] for r in con.execute("SELECT c.rowid FROM rc2_refs r JOIN chunks c ON c.rowid=r.row_id WHERE r.path=? AND c.page LIKE 'halaman PDF % (OCR)'",(path,))]
    con.executemany('DELETE FROM rc2_refs WHERE row_id=?',[(i,) for i in ids])
    con.executemany('DELETE FROM chunks WHERE rowid=?',[(i,) for i in ids])
    con.execute('UPDATE rc2_docs SET chunks=(SELECT count(*) FROM rc2_refs WHERE path=?) WHERE path=?',(path,path))
    con.execute('DELETE FROM rc3_pages WHERE path=?',(path,))
    con.execute('DELETE FROM rc3_docs WHERE path=?',(path,))

def refresh(con,c):
    schema(con)
    docs={r['path']:r for r in con.execute("SELECT * FROM rc2_docs WHERE status IN ('empty','partial') AND lower(path) LIKE '%.pdf' AND size BETWEEN 1 AND ? AND etag<>''",(MAX_FILE,))}
    for state in list(con.execute('SELECT * FROM rc3_docs')):
        path=state['path']; r=docs.get(path)
        # If RC2 removed or replaced this version, discard OCR state. Native rows remain untouched.
        expected=con.execute('SELECT coalesce(sum(chunks),0) FROM rc3_pages WHERE path=?',(path,)).fetchone()[0]
        actual=con.execute("SELECT count(*) FROM rc2_refs r JOIN chunks c ON c.rowid=r.row_id WHERE r.path=? AND c.page LIKE 'halaman PDF % (OCR)'",(path,)).fetchone()[0] if expected else 0
        if r is None or state['fingerprint']!=fingerprint(c,r) or expected!=actual:
            remove_ocr(con,path)
    for path,r in docs.items():
        con.execute('INSERT OR IGNORE INTO rc3_docs(path,fingerprint) VALUES(?,?)',(path,fingerprint(c,r)))

def candidate_pages(con,path,n):
    native=set()
    for (label,) in con.execute('SELECT DISTINCT c.page FROM chunks c JOIN rc2_refs r ON c.rowid=r.row_id WHERE r.path=?',(path,)):
        m=re.fullmatch(r'halaman PDF (\d+)',label)
        if m:native.add(int(m[1]))
    settled={r[0] for r in con.execute("SELECT page FROM rc3_pages WHERE path=? AND (status!='error' OR attempts>=3)",(path,))}
    return [i for i in range(1,n+1) if i not in native and i not in settled]

def save_page(con,path,page,text,error=False):
    old=con.execute('SELECT attempts FROM rc3_pages WHERE path=? AND page=?',(path,page)).fetchone()
    attempt=(old[0] if old else 0)+1
    cs=[] if error else chunks(text)
    if len(cs)>200:raise ValueError('OCR output chunk limit')
    # Retry only pages with no previously committed chunks; page+refs+checkpoint in one transaction.
    if con.execute('SELECT 1 FROM rc3_pages WHERE path=? AND page=? AND chunks>0',(path,page)).fetchone():return
    for body in cs:
        cur=con.execute('INSERT INTO chunks VALUES(?,?,?)',(path,LABEL.format(page),body))
        con.execute('INSERT INTO rc2_refs VALUES(?,?)',(path,cur.lastrowid))
    status='error' if error else 'text' if cs else 'no_text'
    con.execute('INSERT OR REPLACE INTO rc3_pages VALUES(?,?,?,?,?)',(path,page,status,attempt,len(cs)))
    con.execute('UPDATE rc2_docs SET chunks=(SELECT count(*) FROM rc2_refs WHERE path=?) WHERE path=?',(path,path))
    return status

def page_count(pdf):
    out=subprocess.run(['pdfinfo',str(pdf)],capture_output=True,timeout=30,check=True).stdout
    m=re.search(rb'^Pages:\s+(\d+)',out,re.M)
    if not m or not 0<int(m[1])<=MAX_PAGES:raise ValueError('invalid page count')
    return int(m[1])

def recognize(pdf,page,folder):
    image=folder/'page.png'; prefix=image.with_suffix('')
    env=dict(os.environ,OMP_THREAD_LIMIT='1')
    try:
        subprocess.run(['pdftoppm','-f',str(page),'-l',str(page),'-scale-to','2200','-singlefile','-png',str(pdf),str(prefix)],capture_output=True,check=True,timeout=30,env=env)
        result=subprocess.run(['tesseract',str(image),'stdout','-l',LANG,'--psm','3'],capture_output=True,check=True,timeout=45,env=env)
        if len(result.stdout)>160000:raise ValueError('OCR output limit')
        return result.stdout.decode('utf-8','replace')
    finally:image.unlink(missing_ok=True)

def summary(con):
    return {'documents':dict(con.execute('SELECT status,count(*) FROM rc3_docs GROUP BY status')),'pages':dict(con.execute('SELECT status,count(*) FROM rc3_pages GROUP BY status')),'ocr_chunks':con.execute('SELECT coalesce(sum(chunks),0) FROM rc3_pages').fetchone()[0]}

def run_ocr(c,root=ROOT,adapter=None,recognizer=recognize,count_pages=page_count):
    if not c['enabled'] or c['source']!='webdav' or c['ai_enabled']:return 'disabled or external AI enabled'
    with (root/'sync.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with db(root) as con:
            m=meta(con)
            if m.get('ready')!='1' or m.get('source_id')!=source_id(c) or m.get('rc2')!='1' or time.time()-float(m.get('last_sync','0'))>3600:return 'RC2 not ready'
            if con.execute("SELECT 1 FROM rc2_docs WHERE status='pending' LIMIT 1").fetchone():return 'RC2 pending; OCR deferred'
            refresh(con,c)
            job=con.execute("SELECT d.*,o.attempts AS ocr_attempts FROM rc2_docs d JOIN rc3_docs o USING(path) WHERE o.status='pending' ORDER BY o.attempts,d.size,d.path LIMIT 1").fetchone()
            if not job:return summary(con)
        if shutil.disk_usage(root).free<MIN_FREE:raise RuntimeError('disk reserve')
        owned=adapter is None; dav=adapter or Dav(c); path=job['path']; started=time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix='tosbot-rc3-') as tmp:
                folder=Path(tmp); pdf=folder/'source.pdf'
                try:
                    dav.fetch(path,(job['size'],job['etag'],job['modified']),pdf)
                    n=count_pages(pdf)
                except Exception as e:
                    import httpx
                    if isinstance(e,httpx.HTTPStatusError) and e.response.status_code in (401,403):
                        with db(root) as con:con.execute("INSERT OR REPLACE INTO meta VALUES('ready','0')")
                        raise
                    with db(root) as con:
                        attempt=job['ocr_attempts']+1
                        con.execute('UPDATE rc3_docs SET attempts=?,status=?,detail=? WHERE path=?',(attempt,'blocked' if attempt>=3 else 'pending',type(e).__name__,path))
                    return 'OCR download/parser error: '+type(e).__name__
                with db(root) as con:todo=candidate_pages(con,path,n)
                for page in todo[:PAGE_BUDGET]:
                    if time.monotonic()-started>150:break
                    try:text=recognizer(pdf,page,folder);error=False
                    except Exception:text='';error=True
                    with db(root) as con:status=save_page(con,path,page,text,error)
                    print('RC3 OCR page:',page,'result:',status,flush=True)
                with db(root) as con:
                    remaining=candidate_pages(con,path,n)
                    unresolved=con.execute("SELECT count(*) FROM rc3_pages WHERE path=? AND status!='text'",(path,)).fetchone()[0]
                    con.execute('UPDATE rc3_docs SET status=?,attempts=0,detail="" WHERE path=?',('pending' if remaining else 'review' if unresolved else 'done',path))
                    return summary(con)
        finally:
            if owned:dav.close()

def main():
    c=config(); result=incremental(c)
    if result['pending']:
        print('RC3 deferred: RC2 pending',result['pending'],flush=True);return
    try:print('RC3:',run_ocr(c),flush=True)
    except Exception as e:print('RC3 failure:',type(e).__name__,flush=True);raise SystemExit(1)

if __name__=='__main__':main()
