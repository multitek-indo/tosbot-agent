"""Human-confirmed finance proposals. AI can prepare, never commit a proposal."""
from __future__ import annotations

import json
import re
import secrets
import time
from datetime import date, datetime

TTL=900
CONTROL=re.compile(r'(?i)^(?:(/konfirmasiuang|konfirmasi transaksi)|(/bataluang|batalkan transaksi)|(/transaksitertunda|transaksi tertunda))(?:\s+(.*))?$')
CODE=re.compile(r'[0-9a-f]{8}')


def is_finance_control(text):
    return CONTROL.fullmatch(text.strip()) is not None


def _connection(engine):
    con=engine.db.db
    # Additive, also compatible with the older installed Store schema.
    with con:
        con.execute('''CREATE TABLE IF NOT EXISTS finance_proposals (
            owner INTEGER NOT NULL, code TEXT NOT NULL, payload TEXT NOT NULL,
            created INTEGER NOT NULL, state TEXT NOT NULL,
            transaction_id INTEGER, PRIMARY KEY(owner,code)
        )''')
    return con


def _payload(engine,d):
    kind=d.get('kind')
    amount=d.get('amount')
    if kind not in ('income','expense'):
        raise ValueError('Ini pemasukan atau pengeluaran?')
    if type(amount) is not int and not (isinstance(amount,str) and re.fullmatch(r'[0-9]{1,13}',amount)):
        raise ValueError('Nominal harus rupiah bulat, misalnya 50000.')
    amount=int(amount)
    if not 0<amount<=10**12:
        raise ValueError('Nominal harus lebih besar dari nol dan masuk akal.')
    category=d.get('category') or 'lainnya'
    note=d.get('note') or category
    if not isinstance(category,str) or not isinstance(note,str):
        raise ValueError('Kategori dan keterangan harus berupa teks.')
    category=category.strip()[:70] or 'lainnya'
    note=note.strip()[:400] or category
    now=datetime.now(engine.s.tz)
    raw=d.get('date')
    if raw is not None and raw!='':
        if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):
            raise ValueError('Tanggal tidak valid. Gunakan YYYY-MM-DD.')
        try:
            day=date.fromisoformat(raw)
            now=datetime(day.year,day.month,day.day,12,tzinfo=engine.s.tz)
        except ValueError:
            raise ValueError('Tanggal tidak valid. Gunakan YYYY-MM-DD.') from None
    return dict(kind=kind,amount=amount,category=category,note=note,ts=int(now.timestamp()),date=now.date().isoformat())


class FinancePreview(str):
    """Display text with internal proposal identity, never expose code to user."""
    def __new__(cls,text,code):
        obj=super().__new__(cls,text)
        obj.code=code
        return obj


def _preview(code,p,prefix=''):
    rupiah='Rp'+f"{p['amount']:,}".replace(',','.')
    return FinancePreview(prefix+f"📝 Rancangan transaksi (BELUM dicatat)\n"
            f"Jenis: {'Pemasukan' if p['kind']=='income' else 'Pengeluaran'}\n"
            f"Nominal: {rupiah}\nTanggal: {p['date']}\nKategori: {p['category']}\nCatatan: {p['note']}\n\n"
            "Periksa rincian, lalu tekan Simpan atau Batal. Berlaku 15 menit.",code)


def _pending(con,owner,now):
    con.execute("UPDATE finance_proposals SET state='expired' WHERE owner=? AND state='pending' AND created<=?",(owner,now-TTL))
    return con.execute("SELECT code,payload FROM finance_proposals WHERE owner=? AND state='pending' ORDER BY created DESC",(owner,)).fetchone()


def prepare_finance(engine,d):
    try:
        p=_payload(engine,d)
    except ValueError as exc:
        return str(exc)
    con=_connection(engine); owner=engine.s.owner_id; now=int(time.time())
    with con:
        con.execute('BEGIN IMMEDIATE')
        pending=_pending(con,owner,now)
        if pending:
            old=json.loads(pending['payload'])
            keys=('kind','amount','category','note','date')
            if all(old[k]==p[k] for k in keys):
                return _preview(pending['code'],old)
            return _preview(pending['code'],old,"Masih ada rancangan transaksi. Simpan atau batalkan terlebih dahulu:\n\n")
        code=secrets.token_hex(4)
        while con.execute('SELECT 1 FROM finance_proposals WHERE owner=? AND code=?',(owner,code)).fetchone():
            code=secrets.token_hex(4)
        con.execute('INSERT INTO finance_proposals(owner,code,payload,created,state) VALUES(?,?,?,?,?)',
                    (owner,code,json.dumps(p,ensure_ascii=False),now,'pending'))
        return _preview(code,p)


def handle_finance_control(engine,text):
    m=CONTROL.fullmatch(text.strip())
    if not m:return None
    confirm,cancel,status,arg=m.groups()
    code=(arg or '').strip().lower()
    if not status and not CODE.fullmatch(code):
        return 'Ketik transaksi tertunda untuk menampilkan kembali tombol Simpan dan Batal.'
    if status and code:
        return 'Gunakan /transaksitertunda tanpa parameter.'
    con=_connection(engine);owner=engine.s.owner_id;now=int(time.time())
    with con:
        con.execute('BEGIN IMMEDIATE')
        pending=_pending(con,owner,now)
        if status:
            return _preview(pending['code'],json.loads(pending['payload'])) if pending else 'Tidak ada rancangan transaksi aktif.'
        row=con.execute('SELECT payload,state,transaction_id FROM finance_proposals WHERE owner=? AND code=?',(owner,code)).fetchone()
        if not row:return 'Kode transaksi tidak ditemukan dalam chat ini.'
        if row['state']=='confirmed':
            return f"Transaksi #{row['transaction_id']} sudah tercatat. Tidak dibuat transaksi tambahan."
        if row['state']!='pending':
            return 'Rancangan sudah dibatalkan atau kedaluwarsa. Kirim rincian baru jika diperlukan.'
        if cancel:
            con.execute("UPDATE finance_proposals SET state='cancelled' WHERE owner=? AND code=?",(owner,code))
            return 'Rancangan transaksi dibatalkan. Tidak ada uang yang dicatat.'
        p=json.loads(row['payload'])
        cur=con.execute('INSERT INTO finance(owner,kind,amount,category,note,ts,created_at) VALUES(?,?,?,?,?,?,?)',
                        (owner,p['kind'],p['amount'],p['category'],p['note'],p['ts'],now))
        fid=cur.lastrowid
        con.execute("UPDATE finance_proposals SET state='confirmed',transaction_id=? WHERE owner=? AND code=?",(fid,owner,code))
        con.execute('INSERT INTO audit(actor,action,detail,ts) VALUES(?,?,?,?)',(owner,'finance_add',f"id={fid} {p['kind']} {p['amount']}",now))
        return f"✅ Tercatat #{fid}: {'pemasukan' if p['kind']=='income' else 'pengeluaran'} Rp{p['amount']:,}".replace(',','.')+f"\nTanggal: {p['date']}\nKategori: {p['category']}\nCatatan: {p['note']}"
