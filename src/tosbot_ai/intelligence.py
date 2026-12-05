"""Owner-only memory and knowledge retrieval; never invoke the privileged engine."""
from __future__ import annotations
import os, re, sqlite3, json, time, hashlib, logging
from contextlib import contextmanager
from pathlib import Path

ROOT=Path('/var/lib/tosbot-ai/intelligence')
CONFIG=Path('/etc/tosbot-ai/intelligence.json')
LOG=logging.getLogger(__name__)
DEFAULT={'enabled':False,'ai_enabled':False,'source':'none','dav_url':'','dav_user':'','dav_password_file':'/etc/tosbot-ai/knowledge-password','max_age_hours':26}

def config():
    if not CONFIG.exists(): return DEFAULT.copy()
    c=json.loads(CONFIG.read_text()); return DEFAULT | c

@contextmanager
def db(root=ROOT):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    con=sqlite3.connect(root/'intelligence.sqlite3',timeout=5)
    con.row_factory=sqlite3.Row
    try:
        con.execute('PRAGMA journal_mode=WAL'); con.execute('PRAGMA secure_delete=ON')
        con.executescript('''CREATE TABLE IF NOT EXISTS memory(owner INTEGER, key TEXT, value TEXT, updated INTEGER, PRIMARY KEY(owner,key));
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path, page UNINDEXED, body, tokenize='unicode61 remove_diacritics 2');
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        ''')
        with con: yield con
    finally: con.close()

def terms(q):
    stop={'apa','yang','dan','di','dari','untuk','ini','itu','cara','bagaimana','saya','tolong','tentang','adalah','pada','dengan','ke','cari','jelaskan','the','a','of','how','is','to'}
    return list(dict.fromkeys(t for t in re.findall(r'[^\W_]+',q.lower()) if t not in stop and len(t)<=64))[:16]

def search_memory(con,owner,q=''):
    rows=con.execute('SELECT key,value,updated FROM memory WHERE owner=? ORDER BY updated DESC,key LIMIT 1000',(owner,)).fetchall()
    ts=terms(q)
    if q and not ts:return []
    if ts:
        rows=sorted(rows,key=lambda r:sum(t in (r['key']+' '+r['value']).lower() for t in ts),reverse=True)
        rows=[r for r in rows if any(t in (r['key']+' '+r['value']).lower() for t in ts)]
    return rows[:8]

def source_id(c):
    return hashlib.sha256(json.dumps([c['source'],c['dav_url'],c['dav_user'],c['dav_password_file']],ensure_ascii=False).encode()).hexdigest()

def meta(con):return dict(con.execute('SELECT key,value FROM meta').fetchall())

def readiness(c,m):
    if c['source']=='none':return 'disabled'
    if m.get('source_id')!=source_id(c):return 'source'
    try:
        if time.time()-float(m.get('last_sync','0'))>min(26,max(1,float(c['max_age_hours'])))*3600:return 'stale'
    except (ValueError,TypeError):return 'stale'
    if m.get('ready')!='1':return 'unready'
    return 'ready'

def unavailable_note(c,m):
    reason=readiness(c,m)
    return '\n'+{
        'unready':'Indeks belum siap: inventarisasi sumber mungkin sedang berjalan atau sinkronisasi gagal. Coba lagi setelah batch berikutnya; periksa /kbstatus jika berulang.',
        'stale':'Indeks belum siap/kedaluwarsa; periksa sinkronisasi.',
        'source':'Indeks belum siap: identitas sumber belum cocok. Periksa sinkronisasi.',
        'disabled':'Indeks belum siap: sumber belum dikonfigurasi.',
    }.get(reason,'Indeks belum siap pada saat pencarian; coba lagi.')

def progress_extra(con,c,root):
    lines=[]
    names={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if {'rc3_docs','rc3_pages'} <= names:
        docs=dict(con.execute('SELECT status,count(*) FROM rc3_docs GROUP BY status'))
        pages=dict(con.execute('SELECT status,count(*) FROM rc3_pages GROUP BY status'))
        lines.append('RC3 OCR dokumen: '+ ' | '.join(f'{k} {docs.get(k,0)}' for k in ('done','pending','review','blocked')))
        lines.append('OCR halaman: '+ ' | '.join(f'{k} {pages.get(k,0)}' for k in ('text','no_text','error')))
    else:lines.append('RC3 OCR: antrean belum tersedia')
    if root==ROOT:
        from contextlib import closing
        p=root.parent/'semantic'/'semantic.sqlite3'
        try:
            with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=.3)) as vec:
                vec.execute('PRAGMA query_only=ON');vec.execute('BEGIN')
                state=dict(vec.execute('SELECT key,value FROM state'))
                model=hashlib.sha256(b'rc4-mean-pool-v1\n'+Path('/opt/tosbot-semantic/models/multilingual-e5-small/SHA256SUMS').read_bytes()).hexdigest()
                if state.get('source')!=source_id(c) or state.get('model')!=model:
                    lines.append('RC4: identitas sumber/model belum cocok')
                else:
                    n=vec.execute('SELECT count(*) FROM vectors').fetchone()[0]
                    lines.append(f"RC4: {n} vector tersimpan / {state.get('total','?')} chunks snapshot (bukan cakupan valid terkini)")
        except (sqlite3.Error,OSError):lines.append('RC4: status sementara tidak tersedia')
    return '\n'+'\n'.join(lines)

def search_kb(con,c,q,hybrid=False):
    if not con.in_transaction: con.execute('BEGIN')
    m=meta(con)
    if readiness(c,m)!='ready':
        return None
    from .hybrid_bridge import retrieve
    return retrieve(con,c,q,enable=hybrid)

def classify(text):
    t=text.strip(); low=t.lower()
    commands={'/manual':'kb','/sparepart':'sparepart','/errorcode':'errorcode','/memoryhelp':'help','/ingat':'save','/memori':'recall','/lupa':'forget','/kb':'kb','/kbstatus':'status','/tanya':'ask'}
    first,_,arg=t.partition(' '); cmd=first.lower().split('@')[0]
    if cmd in commands:return commands[cmd],arg.strip()
    for prefix,op in [('ingat bahwa ','fact'),('apa yang kamu ingat tentang ','recall'),('cari di manual ','kb'),('cari di knowledge base ','kb'),('tanya dokumen ','ask')]:
        if low.startswith(prefix):return op,t[len(prefix):].strip()
    return None

HELP='''TOSBOT Intelligence RC5c-local-r1 (private owner)
/ingat kunci | nilai — simpan/perbarui fakta
Ingat bahwa ... — simpan fakta dengan ID otomatis
/memori [kata kunci] — cari fakta
/lupa kunci — hapus satu fakta secara langsung
/kb pertanyaan — cari cuplikan lokal (keyword + semantic jika tersedia)
/tanya pertanyaan — bukti lokal terpilih; tanpa AI eksternal
/manual, /sparepart, /errorcode — cari cuplikan dengan merek/model\n/kbstatus — status indeks
Jangan simpan password, token, OTP atau rahasia. Tidak ada perekaman chat otomatis.'''

def synthesize(s,question,evidence):
    # Local release: fail closed; no HTTP client or external model.
    return None

def handle(op,arg,owner,s,c,root=ROOT):
    # RC5c-local stays local even if a setting is changed accidentally.
    c = c | {'ai_enabled': False}
    if len(arg)>2000:return 'Input maksimal 2000 karakter.'
    if op=='help':return HELP
    if op in {'sparepart','errorcode'} or (op=='ask' and re.search(r'(?i)\b(?:error[ -]?code|kode[ -]?error|kode[ -]?kerusakan)\b',arg)):
        from .retrieval_guard import scope
        brands,models=scope(arg)
        if not brands or not models:return 'Sebutkan merek dan model mesin agar referensi tidak tertukar. Contoh: JACK C6 E01.'
        if op in {'sparepart','errorcode'}:op='kb'
    with db(root) as con:
        if op in {'save','fact'}:
            if op=='fact':key='fakta-'+hashlib.sha256(arg.encode()).hexdigest()[:12]; value=arg
            else:key,sep,value=arg.partition('|'); key=key.strip().lower();value=value.strip()
            if not key or not value or len(key)>100:return 'Format: /ingat kunci | nilai'
            if re.search(r'(?i)\b(password|passwd|token|api.?key|otp|secret|kata sandi)\b',key+' '+value):return 'Informasi yang terlihat seperti kredensial ditolak.'
            n=con.execute('SELECT count(*) FROM memory WHERE owner=?',(owner,)).fetchone()[0]
            if n>=1000 and not con.execute('SELECT 1 FROM memory WHERE owner=? AND key=?',(owner,key)).fetchone():return 'Batas 1000 fakta tercapai.'
            con.execute('INSERT INTO memory VALUES(?,?,?,?) ON CONFLICT(owner,key) DO UPDATE SET value=excluded.value,updated=excluded.updated',(owner,key,value,int(time.time())))
            return 'Memori tersimpan: '+key+'\nGunakan /lupa '+key+' untuk menghapus.'
        if op=='forget':
            if not arg:return 'Format: /lupa kunci'
            n=con.execute('DELETE FROM memory WHERE owner=? AND key=?',(owner,arg.lower())).rowcount
            return 'Memori dihapus dari database aktif.' if n else 'Kunci tidak ditemukan.'
        if op=='status':
            if not con.in_transaction: con.execute('BEGIN')
            m=meta(con); n=con.execute('SELECT count(*) FROM chunks').fetchone()[0]
            extra = ('\nRC2: terindeks '+m.get('indexed','0')+' | parsial '+m.get('partial','0')+' | antre '+m.get('pending','0')+' | gagal '+m.get('failed','0')+' | terlalu besar '+m.get('oversize','0')+' | tanpa teks '+m.get('empty','0')) if m.get('rc2')=='1' else ''
            return f"Sumber: {c['source']}\nIndeks: {m.get('ready','0')} (1=sync sukses; cek umur)\nTerakhir: {time.strftime('%Y-%m-%d %H:%M UTC',time.gmtime(float(m['last_sync'])) ) if m.get('last_sync') else '-'}\nCuplikan: {n}\nDokumen: {m.get('files','0')} | dilewati: {m.get('skipped','0')}\nAI eksternal: {'aktif' if c['ai_enabled'] else 'nonaktif'}"+extra+progress_extra(con,c,root)
        if op=='recall':
            rows=search_memory(con,owner,arg)
            return '\n\n'.join(f"{r['key']}: {r['value']}" for r in rows) or 'Tidak ada memori yang cocok.'
        if not arg:return 'Masukkan pertanyaan setelah perintah.'
        mem=search_memory(con,owner,arg)[:4] if op=='ask' else []
        docs=search_kb(con,c,arg,hybrid=(root==ROOT))
        unavailable=docs is None; docs=docs or []
        if op=='ask' and not unavailable:
            from .local_evidence import targeted
            try: docs=targeted(con,arg)+list(docs)
            except sqlite3.Error: LOG.warning('Local phrase search unavailable (redacted)')
        m=meta(con)
        incomplete=m.get('rc2')=='1' and any(int(m.get(k,'0'))>0 for k in ('pending','failed','oversize','empty','partial'))
        ev=[{'id':f'M{i+1}','source':r['key'],'text':r['value'][:700]} for i,r in enumerate(mem)]
        ev += [{'id':f'D{i+1}','source':f"{r['path']} — {r['page']}",'text':r['body'][:1000]} for i,r in enumerate(docs)]
    note=unavailable_note(c,m) if unavailable else ''
    if incomplete:note+='\nCakupan indeks belum lengkap; lihat /kbstatus.'
    if op=='ask':
        from .local_evidence import render
        return render(arg,docs,mem,note)
    if not ev:return 'Tidak ditemukan bukti yang cocok atau diizinkan. Periksa merek/model, cakupan indeks, dan kebijakan dokumen.'+note
    excerpts='\n\n'.join(f"[{e['id']}] {e['source']}\n{e['text']}" for e in ev)
    return 'Kandidat cuplikan lokal (keyword/semantic; bukan kesimpulan terverifikasi):\n'+excerpts+note

def route(update,tg,s):
    msg=update.get('message') or {}; chat=msg.get('chat') or {}; user=msg.get('from') or {}
    parsed=classify(str(msg.get('text') or ''))
    if parsed is None:return False
    try:
        c=config()
    except Exception:
        LOG.error('intelligence config invalid (redacted)');return False
    if not c['enabled']:return False
    if chat.get('type')!='private' or user.get('id')!=s.owner_id or chat.get('id')!=s.owner_id or user.get('is_bot') or msg.get('sender_chat'):return True
    try:
        answer=handle(*parsed,s.owner_id,s,c)
    except Exception:
        LOG.error('intelligence handler failed (redacted)');answer='Modul Intelligence mengalami kendala. Periksa journal service.'
    tg.say(chat['id'],answer);return True
