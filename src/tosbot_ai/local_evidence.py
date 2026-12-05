"""Conservative extractive answer mode. No LLM, network, or generated repair advice."""
import re
from . import retrieval_guard as g

# Explicit, narrow bilingual symptom matching. Never equate cutting with breakage.
TOPICS = (
    (r'\b(?:benang\s+(?:sering\s+)?putus|putus\s+benang|thread\s+break(?:age|s|ing)?|broken\s+thread)\b',
     r'\b(?:benang\s+(?:sering\s+)?putus|putus\s+benang|thread\s+break(?:age|s|ing)?|broken\s+thread|thread\s+is\s+broken)\b'),
    (r'\b(?:jahitan\s+(?:sering\s+)?loncat|jahitan\s+lompat|skipped\s+stitch(?:es)?|stitch\s+skipping)\b',
     r'\b(?:jahitan\s+(?:sering\s+)?loncat|jahitan\s+lompat|skipped\s+stitch(?:es)?|stitch\s+skipping|skip\s+stitch(?:es)?)\b'),
    (r'\b(?:thread\s+tension|tegangan\s+benang|ketegangan\s+benang)\b',
     r'\b(?:thread\s+tension|tegangan\s+benang|ketegangan\s+benang)\b'),
    (r'\b(?:minyak\s+pelumas|pelumasan|lubrication)\b',
     r'\b(?:minyak\s+pelumas|pelumasan|lubrication|lubricating\s+oil)\b'),
)

# Fixed FTS expressions, never interpolated from a user query.
ALIASES=(('benang putus','benang sering putus','putus benang','thread breakage','thread breaks','thread breaking','broken thread','thread is broken'),
         ('jahitan loncat','jahitan sering loncat','jahitan lompat','skipped stitches','skipped stitch','stitch skipping','skip stitches','skip stitch'),
         ('thread tension','tegangan benang','ketegangan benang'),
         ('minyak pelumas','pelumasan','lubrication','lubricating oil'))

def targeted(con,question):
    """Additional exact-phrase FTS search within caller's already validated snapshot."""
    if g.SECRET.search(question) or re.search(r'(?i)\bE-?\d+[A-Z]?\b',question):return []
    q=' '.join(g.norm(question).split());indices=[i for i,(p,_) in enumerate(TOPICS) if re.search(p,q,re.I)]
    if len(indices)!=1:return []
    brands,models=g.scope(question)
    blocked={r[0] for r in con.execute('SELECT DISTINCT path FROM chunks WHERE chunks MATCH ?',(g.SECRET_FTS,))}
    expr='body : ('+' OR '.join('"'+a+'"' for a in ALIASES[indices[0]])+')'
    rows=con.execute('SELECT path,page,body FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks,0,0,1) LIMIT 300',(expr,))
    out=[];seen=set()
    for path,page,body in rows:
        if path in blocked or g.SECRET.search(path+' '+body) or not g.eligible(path,body,brands,models) or not g.meaningful(body):continue
        sig=' '.join(g.norm(body).split())
        if sig in seen:continue
        seen.add(sig);out.append(dict(path=path,page=page,body=body))
        if len(out)>=20:break
    return out

def excerpt(text, match):
    # Quote a bounded original span, not a fabricated sentence or a translated claim.
    start=max(0, match.start()-55); end=min(len(text),match.end()+120)
    return ('…' if start else '')+text[start:end]+('…' if end<len(text) else '')

def non_evidence(text):
    # Conservative rejection of dotted-leader contents and typical parts-list headings.
    if re.search(r'\.{4,}\s*\d+', text) and (len(re.findall(r'\.{4,}\s*\d+', text))>=2 or re.search(r'(?i)\b(?:contents|daftar isi|error code table)\b',text)):
        return True
    if re.search(r'(?i)\b(?:parts?\s*(?:no\.?|number)|part\s+name|parts\s+name)\b',text) and re.search(r'(?i)\b(?:qty|quantity|remarks|cons)\b',text):
        return True
    return False

def select(question, docs):
    """Return (status, evidence). Match literal symptom or explicit code heading only."""
    if g.SECRET.search(question):return 'blocked', []
    q=' '.join(g.norm(question).split()); brands,models=g.scope(question)
    codes=list(dict.fromkeys(re.findall(r'\bE-?\d+[A-Z]?\b',question.upper())))
    if codes and (len(codes)!=1 or not brands or not models):return 'scope', []
    patterns=[p for query,p in TOPICS if re.search(query,q,re.I)]
    # Unknown or multiple symptom intents: don't infer meaning from loosely related chunks.
    if not codes and len(patterns)!=1:return 'unsupported', []
    out=[];seen=set()
    for d in docs:
        path,page,body=d['path'],d['page'],d['body']
        if g.SECRET.search(path+' '+body) or not g.eligible(path,body,brands,models):continue
        text=' '.join(body.split())
        if non_evidence(text):continue
        if codes:
            code=re.escape(codes[0].replace('-',''))
            # Parenthesized title with explicit troubleshooting label; don't parse flattened tables.
            codepat=code[0]+'-?'+code[1:]
            match=re.search(r'(?<![A-Z0-9])'+codepat+r'\s*\(([^()]{3,100})\)\s*(?:troubleshooting|fault\s+analysis|analisis\s+kerusakan)\b',text,re.I)
            if not match:continue
            quote=match.group(0)
        else:
            match=re.search(patterns[0],text,re.I)
            if not match:continue
            quote=excerpt(text,match)
        sig=g.norm(quote)
        if sig in seen:continue
        seen.add(sig);out.append((path,page,quote))
        if len(out)>=3:break
    return ('matched' if out else 'insufficient'),out

def render(question,docs,memory,note=''):
    status,rows=select(question,docs)
    if status=='blocked':return 'Pertanyaan terkait kredensial ditolak.'
    if status=='scope':return 'Sebutkan satu kode error, merek dan model mesin agar referensi tidak tertukar.'+note
    parts=[]
    if memory:
        safe=[r for r in memory if not g.SECRET.search(r['key']+' '+r['value'])]
        if safe:parts.append('Memori pengguna (bukan bukti manual):\n'+'\n'.join(f"[M{i+1}] {r['key']}: {r['value'][:700]}" for i,r in enumerate(safe[:4])))
    if rows:
        parts.append('Bukti lokal yang cocok secara literal (bukan diagnosis):\n'+'\n\n'.join(f'[{i+1}] {p} — {page}\n«{quote}»' for i,(p,page,quote) in enumerate(rows)))
        parts.append('Cuplikan belum membuktikan penyebab aktual. Cocokkan tipe mesin dan baca halaman asli sebelum tindakan teknis.')
    else:
        parts.append('Bukti manual belum cukup untuk menjawab pertanyaan secara aman. Gunakan /kb untuk melihat kandidat, bukan sebagai kesimpulan.')
        if status=='unsupported':parts.append('Mode jawaban lokal mendukung pencocokan literal beberapa gejala dan judul kode error; topik lain belum dapat disimpulkan.')
    b,m=g.scope(question)
    if not (b and m):parts.append('Sebutkan merek, model mesin, dan gejala atau kode error yang terlihat.')
    return '\n\n'.join(parts)+note
