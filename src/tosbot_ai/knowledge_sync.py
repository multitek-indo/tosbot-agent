"""Bounded full snapshot via read-only WebDAV or a dedicated local folder."""
from __future__ import annotations
import argparse, fcntl, io, os, re, subprocess, tempfile, time, zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, unquote, quote
import xml.etree.ElementTree as ET
import httpx
from .intelligence import ROOT,config,db,source_id
MAX_FILE=20*1024*1024; MAX_TOTAL=200*1024*1024; MAX_FILES=300; MAX_CHUNKS=30000
LOCAL=Path('/var/lib/tosbot-ai/intelligence-library')
EXT={'.pdf','.docx','.txt','.md','.csv'}
DAV='{DAV:}'

def chunks(text):
    text=re.sub(r'\s+',' ',text).strip()
    return [text[i:i+1000] for i in range(0,len(text),800) if len(text[i:i+1000].strip())>=15]

def extract(name,data):
    ext=Path(name).suffix.lower()
    if ext=='.pdf':
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.pdf';p.write_bytes(data)
            out=subprocess.run(['pdftotext','-layout',str(p),'-'],capture_output=True,timeout=35,check=True).stdout
            if len(out)>8*1024*1024:raise ValueError('text limit')
            return [(f'halaman PDF {i}',x) for i,x in enumerate(out.decode('utf-8','replace').split('\f'),1) if x.strip()]
    if ext=='.docx':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info=z.getinfo('word/document.xml')
            if info.file_size>8*1024*1024:raise ValueError('xml limit')
            raw=z.read(info)
        if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError('unsafe XML')
        ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        tree=ET.fromstring(raw)
        return [('teks DOCX (tanpa nomor halaman)','\n'.join(''.join(t.text or '' for t in p.iter(ns+'t')) for p in tree.iter(ns+'p')))]
    return [('teks dokumen',data.decode('utf-8-sig'))]

def local_files():
    if not LOCAL.is_dir() or LOCAL.is_symlink():raise ValueError('local folder unavailable')
    for parent,dirs,files in os.walk(LOCAL,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not (Path(parent)/d).is_symlink())
        for name in sorted(files):
            p=Path(parent)/name
            if p.suffix.lower() not in EXT or p.is_symlink() or not p.is_file():continue
            if p.stat().st_size>MAX_FILE:yield str(p.relative_to(LOCAL)),None;continue
            with p.open('rb') as f: data=f.read(MAX_FILE+1)
            yield str(p.relative_to(LOCAL)),data if len(data)<=MAX_FILE else None

def bounded(client,method,url,limit,**kwargs):
    with client.stream(method,url,**kwargs) as r:
        r.raise_for_status(); buf=bytearray()
        for block in r.iter_bytes():
            buf.extend(block)
            if len(buf)>limit:raise ValueError('response too large')
        return r.status_code,bytes(buf)

def dav_files(c):
    base=c['dav_url'].rstrip('/')+'/'; u=urlsplit(base)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or '/remote.php/dav/files/' not in u.path:raise ValueError('invalid DAV URL')
    root=unquote(u.path); origin=f'{u.scheme}://{u.netloc}'
    password=Path(c['dav_password_file']).read_text().strip()
    if not password or not c['dav_user']:raise ValueError('missing DAV credential')
    def path_of(href):
        p=urlsplit(href)
        if p.netloc and (p.scheme,p.netloc)!=(u.scheme,u.netloc):raise ValueError('foreign href')
        path=unquote(p.path)
        if p.query or p.fragment or not path.startswith(root) or any(x in {'.','..'} for x in path.split('/')) or '\\' in path or '\x00' in path:raise ValueError('unsafe href')
        return path
    body=b'<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/></d:prop></d:propfind>'
    with httpx.Client(auth=(c['dav_user'],password),timeout=30,follow_redirects=False,trust_env=False) as client:
        queue=[root]; visited=set()
        while queue:
            folder=queue.pop(0)
            if folder in visited:continue
            visited.add(folder)
            if len(visited)>300:raise ValueError('directory limit')
            status,raw=bounded(client,'PROPFIND',origin+quote(folder,safe='/'),4*1024*1024,headers={'Depth':'1','Content-Type':'application/xml'},content=body)
            if status!=207 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError('invalid DAV listing')
            tree=ET.fromstring(raw)
            if tree.tag!=DAV+'multistatus':raise ValueError('invalid multistatus')
            for r in tree.findall(DAV+'response'):
                path=path_of(r.findtext(DAV+'href') or '')
                if path.rstrip('/')==folder.rstrip('/'):continue
                if not path.rstrip('/').rsplit('/',1)[0]+'/'==folder.rstrip('/')+'/':raise ValueError('unexpected depth')
                prop=next((ps.find(DAV+'prop') for ps in r.findall(DAV+'propstat') if ' 200 ' in (ps.findtext(DAV+'status') or '')),None)
                if prop is None:raise ValueError('DAV property denied')
                rt=prop.find(DAV+'resourcetype')
                if rt is None:raise ValueError('missing resource type')
                if rt.find(DAV+'collection') is not None:queue.append(path.rstrip('/')+'/');continue
                if PurePosixPath(path).suffix.lower() not in EXT:continue
                size=int(prop.findtext(DAV+'getcontentlength') or '-1')
                if size>MAX_FILE or size<0:yield path[len(root):],None;continue
                _,data=bounded(client,'GET',origin+quote(path,safe='/'),MAX_FILE)
                yield path[len(root):],data

def sync(c,root=ROOT,files=None):
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (root/'sync.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with db(root) as con:con.execute("INSERT OR REPLACE INTO meta VALUES('ready','0')")
        if not c['enabled'] or c['source']=='none':return {'files':0,'skipped':0,'chunks':0,'disabled':True}
        rows=[];count=skipped=total=0
        if files is None:files=local_files() if c['source']=='local' else dav_files(c) if c['source']=='webdav' else None
        if files is None:raise ValueError('unknown source')
        for name,data in files:
            count+=1
            if count>MAX_FILES:raise ValueError('file count limit')
            if data is None:skipped+=1;continue
            total+=len(data)
            if total>MAX_TOTAL:raise ValueError('total size limit')
            try:parts=extract(name,data)
            except Exception:skipped+=1;continue
            before=len(rows)
            for page,text in parts:
                rows.extend((name,page,p) for p in chunks(text))
                if len(rows)>MAX_CHUNKS:raise ValueError('chunk limit')
            if len(rows)==before:skipped+=1
        with db(root) as con:
            con.execute('DELETE FROM chunks');con.executemany('INSERT INTO chunks VALUES(?,?,?)',rows)
            con.executemany('INSERT OR REPLACE INTO meta VALUES(?,?)',[(k,str(v)) for k,v in {'ready':1,'last_sync':int(time.time()),'source_id':source_id(c),'files':count,'skipped':skipped}.items()])
        return {'files':count,'skipped':skipped,'chunks':len(rows)}

if __name__=='__main__':
    try:print(sync(config()))
    except Exception as e:
        print('Sync failed:',type(e).__name__,'(detail redacted)');raise SystemExit(1)
