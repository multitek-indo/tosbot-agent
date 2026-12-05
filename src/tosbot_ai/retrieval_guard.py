"""RC5a conservative, local-only retrieval guard. No production database writes."""
import re, unicodedata
from collections import Counter

BRANDS=('JACK','JUKI','BROTHER','HIKARI','DOUGLAS','HO HSING','PEGASUS','YAMATO','SIRUBA','KANSAI','TYPICAL','ZOJE','SUNSTAR','MITSUBISHI','PFAFF','DURKOPP','KMF','SINGER','TAJIMA','TOYOTA')
SECRET=re.compile(r'(?i)\b(?:passwords?|passwd|passcodes?|credentials?|secrets?|tokens?|otp|api[\s_-]*keys?|private[\s_-]*keys?|kata[\s_-]*sandi|pin[\s_-]*(?:code|login)|kode[\s_-]*(?:akses|pin))\b|密码|密碼|パスワード')
SECRET_FTS=' OR '.join('"'+x+'"' for x in ('password','passwords','passwd','passcode','passcodes','credential','credentials','secret','secrets','token','tokens','otp','api key','api keys','private key','private keys','kata sandi','pin code','pin login','kode akses','kode pin','密码','密碼','パスワード'))
MODEL=re.compile(r'(?<![\w])(?:[A-Z]{1,8}-?\d{1,8}[A-Z0-9]*(?:[-][A-Z0-9]+)*)(?![\w])',re.I)
STOP=set('apa yang dan di dari untuk ini itu cara bagaimana saya tolong tentang adalah pada dengan ke cari jelaskan the a of how is to sering kenapa mengapa mesin tidak manual sparepart errorcode'.split())

def norm(s): return unicodedata.normalize('NFKC',s).casefold()
def contains(text,term):
    parts=re.findall(r'[^\W_]+',norm(term))
    if not parts:return False
    # ASCII boundaries also allow model names adjoining CJK filenames.
    return bool(re.search(r'(?<![a-z0-9])'+r'[\s_.-]*'.join(map(re.escape,parts))+r'(?![a-z0-9])',norm(text)))

def scope(q):
    brands=[b for b in BRANDS if contains(q,b)]
    models=[]
    for m in MODEL.finditer(q):
        t=m.group().upper()
        if re.fullmatch(r'E[- ]?\d+[A-Z]?',t):continue
        if t not in models:models.append(t)
    return brands,models

def eligible(path,body,brands,models,local=False):
    # Require identity in source path for WebDAV, not merely a mention in text.
    target=path+' '+body if local and '/' not in path else path
    if brands and '/' in path:
        folder=path.split('/',1)[0]
        known=[b for b in BRANDS if contains(folder,b)]
        if known and not all(b in known for b in brands):return False
    if brands and not all(contains(target,b) for b in brands):return False
    if models and not all(contains(target,m) for m in models):return False
    return True

def meaningful(body):
    s=re.sub(r'(?i)\b(?:confidential|project name|date)\b|项目名称|日期|期|\d+',' ',body)
    return len(re.sub(r'[\W_]','',s))>=12

def retrieve(con,c,q):
    if SECRET.search(q):return []
    brands,models=scope(q)
    terms=list(dict.fromkeys(t for t in re.findall(r'[^\W_]+',norm(q)) if t not in STOP and len(t)<=64))[:16]
    if not terms:return []
    # Conservative quarantine of entire documents with recognized credential markers.
    blocked={r[0] for r in con.execute('SELECT DISTINCT path FROM chunks WHERE chunks MATCH ?',(SECRET_FTS,))}
    expr=' OR '.join('"'+t+'"' for t in terms)
    rows=con.execute('SELECT path,page,body FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks,4,0,1) LIMIT 1500',(expr,))
    seen=set(); pages=set(); counts=Counter(); out=[]
    for row in rows:
        path,page,body=row
        if path in blocked or SECRET.search(path) or SECRET.search(body):continue
        if not eligible(path,body,brands,models,c.get('source')=='local'):continue
        if not meaningful(body):continue
        sig=' '.join(norm(body).split())
        if sig in seen or (path,page) in pages or counts[path]>=2:continue
        seen.add(sig);pages.add((path,page));counts[path]+=1;out.append(row)
        if len(out)>=5:break
    return out
