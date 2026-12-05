"""RC2: read-only DAV inventory, transactional per-file incremental FTS5."""
from __future__ import annotations
import fcntl, os, re, shutil, sqlite3, subprocess, tempfile, time, resource
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, unquote, quote
import xml.etree.ElementTree as ET
import httpx
from .intelligence import ROOT, config, db, meta, source_id
from .knowledge_sync import chunks, extract, bounded, DAV, EXT
MIB=1024**2
MAX_FILE=128*MIB; MAX_OTHER=20*MIB; MAX_BATCH=512*MIB
MAX_DOCS=100; MAX_SECONDS=600; MAX_PAGES=3000; MAX_CHUNKS=20000
MAX_DIRS=5000; MAX_INVENTORY=20000; MIN_FREE=3*1024*MIB

class Dav:
    def __init__(self,c):
        u=urlsplit(c['dav_url'].rstrip('/')+'/')
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or '/remote.php/dav/files/' not in u.path: raise ValueError('invalid DAV URL')
        self.root=unquote(u.path); self.origin=f'{u.scheme}://{u.netloc}'
        self.netloc=u.netloc
        pw=Path(c['dav_password_file']).read_text().strip()
        if not pw or not c['dav_user']:raise ValueError('missing credentials')
        self.client=httpx.Client(auth=(c['dav_user'],pw),timeout=30,follow_redirects=False,trust_env=False)
    def close(self):self.client.close()
    def path(self,href):
        u=urlsplit(href); p=unquote(u.path)
        if (u.netloc and (u.scheme,u.netloc)!=('https',self.netloc)) or u.query or u.fragment or not p.startswith(self.root) or any(x in {'.','..'} for x in p.split('/')) or '\\' in p or '\x00' in p:raise ValueError('unsafe href')
        return p
    def inventory(self):
        body=b'<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/><d:getetag/><d:getlastmodified/></d:prop></d:propfind>'
        queue=[self.root];seen=set();items={}
        while queue:
            folder=queue.pop(0)
            if folder in seen:continue
            seen.add(folder)
            if len(seen)>MAX_DIRS:raise ValueError('directory limit')
            if len(seen)%50==0:print('Inventory folders scanned:',len(seen),'documents found:',len(items),flush=True)
            code,raw=bounded(self.client,'PROPFIND',self.origin+quote(folder,safe='/'),8*MIB,headers={'Depth':'1','Content-Type':'application/xml'},content=body)
            if code!=207 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError('bad listing')
            tree=ET.fromstring(raw)
            if tree.tag!=DAV+'multistatus':raise ValueError('invalid DAV response')
            root_seen=False
            for r in tree.findall(DAV+'response'):
                p=self.path(r.findtext(DAV+'href') or '')
                props={}
                for ps in r.findall(DAV+'propstat'):
                    if ' 200 ' in (ps.findtext(DAV+'status') or ''):
                        prop=ps.find(DAV+'prop')
                        if prop is not None:props.update({x.tag:x for x in prop})
                rt=props.get(DAV+'resourcetype')
                if rt is None:raise ValueError('missing resource type')
                if p.rstrip('/')==folder.rstrip('/'):
                    if rt.find(DAV+'collection') is None:raise ValueError('not folder')
                    root_seen=True;continue
                if p.rstrip('/').rsplit('/',1)[0]+'/'!=folder:raise ValueError('unexpected DAV depth')
                if rt.find(DAV+'collection') is not None:queue.append(p.rstrip('/')+'/');continue
                if PurePosixPath(p).suffix.lower() not in EXT:continue
                def val(k):
                    e=props.get(DAV+k);return (e.text or '').strip() if e is not None else ''
                size=int(val('getcontentlength') or '-1');etag=val('getetag');modified=val('getlastmodified')
                name=p[len(self.root):]
                if not name or name in items:raise ValueError('duplicate path')
                items[name]=(size,etag,modified)
                if len(items)>MAX_INVENTORY:raise ValueError('inventory limit')
            if not root_seen:raise ValueError('folder listing incomplete')
        return items
    def fetch(self,name,info,dest):
        size,etag,modified=info
        if not etag:raise ValueError('missing ETag')
        url=self.origin+quote(self.root+name,safe='/')
        with self.client.stream('GET',url,headers={'If-Match':etag,'Accept-Encoding':'identity'}) as r:
            r.raise_for_status()
            if r.status_code!=200:raise ValueError('unexpected GET status')
            if r.headers.get('etag') and r.headers['etag']!=etag:raise ValueError('ETag changed')
            n=0
            with dest.open('wb') as f:
                for b in r.iter_bytes():
                    n+=len(b)
                    if n>size or n>MAX_FILE:raise ValueError('download size limit')
                    f.write(b)
            if n!=size:raise ValueError('size changed')

def child_limits():
    resource.setrlimit(resource.RLIMIT_FSIZE,(8*MIB,8*MIB))

def pdf_parts(p):
    # Each Poppler subprocess has bounded output and execution time.
    info=subprocess.run(['pdfinfo',str(p)],capture_output=True,timeout=30,check=True).stdout
    match=re.search(rb'^Pages:\s+(\d+)',info,re.M)
    if not match:raise ValueError('page count missing')
    n=int(match[1]);
    if not 0<n<=MAX_PAGES:raise ValueError('page count limit')
    for first in range(1,n+1,20):
        last=min(first+19,n);out=p.with_suffix('.txt')
        subprocess.run(['pdftotext','-f',str(first),'-l',str(last),'-layout',str(p),str(out)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60,check=True,preexec_fn=child_limits)
        if out.stat().st_size>8*MIB:raise ValueError('text limit')
        pages=out.read_text(encoding='utf-8',errors='replace').split('\f')
        for i in range(last-first+1):
            yield f'halaman PDF {first+i}',pages[i] if i<len(pages) else ''
        out.unlink()

def rows_for(name,p):
    parts=pdf_parts(p) if Path(name).suffix.lower()=='.pdf' else extract(name,p.read_bytes())
    rows=[];blank=0
    for page,txt in parts:
        cs=chunks(txt)
        if not cs:blank+=1
        rows.extend((name,page,x) for x in cs)
        if len(rows)>MAX_CHUNKS:raise ValueError('document chunk limit')
    return rows,blank

def schema(con):
    con.execute('CREATE TABLE IF NOT EXISTS rc2_docs(path TEXT PRIMARY KEY,size INTEGER,etag TEXT,modified TEXT,status TEXT,attempts INTEGER DEFAULT 0,detail TEXT DEFAULT "",chunks INTEGER DEFAULT 0,blank INTEGER DEFAULT 0)')
    con.execute('CREATE TABLE IF NOT EXISTS rc2_refs(path TEXT,row_id INTEGER PRIMARY KEY)')
    con.execute('CREATE INDEX IF NOT EXISTS rc2_refs_path ON rc2_refs(path)')

def put(con,**values):con.executemany('INSERT OR REPLACE INTO meta VALUES(?,?)',[(k,str(v)) for k,v in values.items()])

def remove(con,path):
    con.execute('DELETE FROM chunks WHERE rowid IN (SELECT row_id FROM rc2_refs WHERE path=?)',(path,))
    con.execute('DELETE FROM rc2_refs WHERE path=?',(path,))

def stats(con):
    counts=dict(con.execute('SELECT status,count(*) FROM rc2_docs GROUP BY status'))
    total=sum(counts.values()); pending=counts.get('pending',0); indexed=counts.get('indexed',0); partial=counts.get('partial',0)
    failed=counts.get('failed',0); oversized=counts.get('oversize',0); empty=counts.get('empty',0)
    put(con,files=total,skipped=failed+oversized+empty,pending=pending,indexed=indexed,partial=partial,failed=failed,oversize=oversized,empty=empty,rc2='1')
    return dict(total=total,indexed=indexed,partial=partial,pending=pending,failed=failed,oversize=oversized,empty=empty)

def reconcile(con,c,inventory):
    schema(con);m=meta(con)
    if m.get('rc2')!='1' or m.get('source_id')!=source_id(c):
        con.execute('DELETE FROM chunks');con.execute('DELETE FROM rc2_docs');con.execute('DELETE FROM rc2_refs')
    old={r['path']:r for r in con.execute('SELECT * FROM rc2_docs')}
    for name in old.keys()-inventory.keys():
        remove(con,name);con.execute('DELETE FROM rc2_docs WHERE path=?',(name,))
    for name,(size,etag,modified) in inventory.items():
        r=old.get(name)
        if r and (r['size'],r['etag'],r['modified'])==(size,etag,modified):continue
        remove(con,name)
        limit=MAX_FILE if Path(name).suffix.lower()=='.pdf' else MAX_OTHER
        status='oversize' if size>limit else 'failed' if size<0 or not etag else 'pending'
        detail='size limit' if status=='oversize' else 'invalid size or missing ETag' if status=='failed' else ''
        con.execute('INSERT OR REPLACE INTO rc2_docs VALUES(?,?,?,?,?,0,?,0,0)',(name,size,etag,modified,status,detail))
    put(con,ready=1,last_sync=int(time.time()),source_id=source_id(c),rc2='1');return stats(con)

def run(c,root=ROOT,adapter=None):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (root/'sync.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with db(root) as con:put(con,ready=0)
        if not c['enabled'] or c['source']!='webdav':raise ValueError('RC2 requires enabled webdav source')
        owned=adapter is None; a=adapter or Dav(c)
        try:
            inv=a.inventory() # No deletion until complete authenticated inventory.
            with db(root) as con: summary=reconcile(con,c,inv)
            print('Inventory:',summary,flush=True)
            with db(root) as con: jobs=list(con.execute("SELECT path,size,etag,modified,attempts FROM rc2_docs WHERE status='pending' ORDER BY attempts,path LIMIT ?",(MAX_DOCS,)))
            start=time.monotonic();total=0
            for i,job in enumerate(jobs,1):
                if time.monotonic()-start>=MAX_SECONDS or total+job['size']>MAX_BATCH:break
                if shutil.disk_usage(root).free<MIN_FREE:raise RuntimeError('disk reserve reached')
                name=job['path'];info=(job['size'],job['etag'],job['modified']);total+=job['size']
                print(f'Batch document {i}/{len(jobs)}; cumulative input {total/MIB:.1f} MiB',flush=True)
                try:
                    with tempfile.TemporaryDirectory(prefix='tosbot-rc2-') as tmp:
                        p=Path(tmp)/('source'+Path(name).suffix.lower());a.fetch(name,info,p);rows,blank=rows_for(name,p)
                except Exception as e:
                    if isinstance(e,httpx.HTTPStatusError) and e.response.status_code in (401,403):raise
                    with db(root) as con:
                        attempt=job['attempts']+1
                        con.execute('UPDATE rc2_docs SET attempts=?,status=?,detail=? WHERE path=?',(attempt,'failed' if attempt>=3 else 'pending',type(e).__name__,name));stats(con)
                    print('Document extraction/download error:',type(e).__name__,flush=True);continue
                with db(root) as con:
                    remove(con,name)
                    for row in rows:
                        cur=con.execute('INSERT INTO chunks VALUES(?,?,?)',row)
                        con.execute('INSERT INTO rc2_refs VALUES(?,?)',(name,cur.lastrowid))
                    status='empty' if not rows else 'partial' if blank else 'indexed'
                    con.execute('UPDATE rc2_docs SET status=?,attempts=0,detail="",chunks=?,blank=? WHERE path=?',(status,len(rows),blank,name));stats(con)
            with db(root) as con:summary=stats(con)
            print('Batch:',summary,flush=True);return summary
        except Exception:
            with db(root) as con:put(con,ready=0)
            raise
        finally:
            if owned:a.close()

if __name__=='__main__':
    try:run(config())
    except Exception as e:
        print('RC2 sync failed:',type(e).__name__,'(details redacted)',flush=True);raise SystemExit(1)
