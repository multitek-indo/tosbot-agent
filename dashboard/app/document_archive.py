"""Recoverable document removal; never deletes PDFs, cash, or source snapshots."""
from __future__ import annotations
import sqlite3,time
from fastapi import HTTPException
from pydantic import BaseModel,Field
from . import storage as st

class ArchiveRequest(BaseModel):
    number:str=Field(min_length=1,max_length=240)
    kind:str
    created_at:int
    customer:str=Field(max_length=500)
    total:int
    reason:str=Field(default='Dokumen percobaan',min_length=3,max_length=400)

class RestoreRequest(BaseModel):
    number:str=Field(min_length=1,max_length=240)
    kind:str
    created_at:int

def key(d):
    return (d['source'],d['id'],d['number'],d['kind'],d['created_at'])

def archive_key(r):
    return (r['source'],r['doc_id'],r['number'],r['kind'],r['document_created_at'])

def records(con):
    return {archive_key(r):dict(r) for r in con.execute('SELECT * FROM document_archive')}

def get_document(con,source,doc_id):
    if source not in ('dashboard','telegram'):raise HTTPException(400,'Sumber dokumen tidak valid.')
    imp=None
    try:
        if source=='dashboard':
            row=con.execute('SELECT id,number,kind,customer,total,created_at FROM web_documents WHERE id=?',(doc_id,)).fetchone()
        else:
            imp=st.imported()
            if imp is None:raise HTTPException(503,'Snapshot Telegram belum tersedia.')
            row=imp.execute('SELECT id,number,kind,customer,total,created_at FROM documents WHERE id=?',(doc_id,)).fetchone()
        if not row:raise HTTPException(404,'Dokumen tidak ditemukan.')
        return {**dict(row),'source':source}
    except sqlite3.Error:
        raise HTTPException(503,'Sumber dokumen tidak dapat dibaca.') from None
    finally:
        if imp is not None:imp.close()

def archived(con,d):
    return con.execute('SELECT 1 FROM document_archive WHERE source=? AND doc_id=? AND number=? AND kind=? AND document_created_at=?',key(d)).fetchone() is not None

def assert_active(con,d):
    if archived(con,d):raise HTTPException(409,'Dokumen berada di tempat sampah. Pulihkan terlebih dahulu.')

def event(con,d,action,reason,actor):
    con.execute('INSERT INTO document_archive_events(source,doc_id,number,action,reason,actor,created_at) VALUES(?,?,?,?,?,?,?)',
        (d['source'],d['id'],d['number'],action,reason,actor,int(time.time())))

def archive(con,source,doc_id,data,actor):
    d=get_document(con,source,doc_id)
    if any(d[k]!=getattr(data,k) for k in ('number','kind','created_at','customer','total')):
        raise HTTPException(409,'Dokumen berubah. Segarkan daftar sebelum menghapus.')
    if archived(con,d):return {'ok':True,'replayed':True}
    if d['kind']=='invoice':
        a=con.execute('SELECT * FROM invoice_accounts WHERE source=? AND (doc_id=? OR number=?)',(source,doc_id,d['number'])).fetchall()
        for row in a:
            if row['doc_id']!=doc_id or row['number']!=d['number']:
                raise HTTPException(409,'Identitas akun invoice tidak konsisten. Periksa dahulu.')
            if row['opening_paid']>0 or con.execute('SELECT 1 FROM invoice_payments WHERE account_id=? AND voided_at IS NULL',(row['id'],)).fetchone():
                raise HTTPException(409,'Invoice memiliki pembayaran. Periksa dan selesaikan koreksi pembayaran dahulu; uang tidak akan dihapus otomatis.')
    reason=data.reason.strip()
    if len(reason)<3:raise HTTPException(400,'Alasan penghapusan wajib diisi.')
    con.execute('INSERT INTO document_archive VALUES(?,?,?,?,?,?,?,?,?,?)',
                (*key(d),d['customer'],d['total'],reason,actor,int(time.time())))
    event(con,d,'archived',reason,actor)
    return {'ok':True}

def restore(con,source,doc_id,data,actor):
    d=get_document(con,source,doc_id)
    if any(d[k]!=getattr(data,k) for k in ('number','kind','created_at')):
        raise HTTPException(409,'Identitas sumber berubah. Dokumen tidak dipulihkan.')
    if not archived(con,d):return {'ok':True,'replayed':True}
    con.execute('DELETE FROM document_archive WHERE source=? AND doc_id=? AND number=? AND kind=? AND document_created_at=?',key(d))
    event(con,d,'restored','Pulihkan dokumen',actor)
    return {'ok':True}
