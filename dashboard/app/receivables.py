"""Explicit invoice tracking. Outstanding amounts are not inferred from invoice existence."""
from __future__ import annotations
import json
import re
import sqlite3
import time
from datetime import date, datetime
from collections import Counter
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from pydantic import BaseModel, Field
from . import storage as st
from . import document_archive as da

TZ=ZoneInfo('Asia/Jakarta')


class Enrollment(BaseModel):
    opening_paid: int = Field(ge=0,le=10**18,strict=True)
    due_date: str = Field(default='',max_length=10)


class Payment(BaseModel):
    amount: int = Field(gt=0,le=10**13,strict=True)
    date: str = Field(max_length=10)
    request_id: str = Field(min_length=16,max_length=80)
    note: str = Field(default='',max_length=400)
    existing_source: str = Field(default='',max_length=12)
    existing_id: int | None = Field(default=None,gt=0,strict=True)


class VoidPayment(BaseModel):
    reason: str = Field(min_length=3,max_length=400)


def day(raw, optional=False):
    if optional and raw=='':return ''
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',raw):raise ValueError()
        return date.fromisoformat(raw).isoformat()
    except (ValueError,TypeError):
        raise HTTPException(400,'Tanggal tidak valid. Gunakan YYYY-MM-DD.')


def document(con,source,doc_id):
    if source not in ('dashboard','telegram'):raise HTTPException(400,'Sumber invoice tidak valid.')
    imp=None
    try:
        if source=='dashboard':
            row=con.execute("SELECT id,number,kind,customer,total,created_at FROM web_documents WHERE id=? AND kind='invoice'",(doc_id,)).fetchone()
        else:
            imp=st.imported()
            if imp is None:raise HTTPException(503,'Snapshot invoice Telegram belum tersedia.')
            row=imp.execute("SELECT id,number,kind,customer,total,created_at FROM documents WHERE id=? AND kind='invoice'",(doc_id,)).fetchone()
        if not row:raise HTTPException(404,'Invoice tidak ditemukan.')
        result={**dict(row),'source':source}
        da.assert_active(con,result)
        return result
    except sqlite3.Error:
        raise HTTPException(503,'Data invoice tidak dapat dibaca.')
    finally:
        if imp is not None:imp.close()


def _matching(account,doc):
    return all(account[k]==doc[v] for k,v in [('doc_id','id'),('number','number'),('customer','customer'),('total','total')])


def _account(con,source,doc_id):
    doc=document(con,source,doc_id)
    a=con.execute('SELECT * FROM invoice_accounts WHERE source=? AND number=?',(source,doc['number'])).fetchone()
    if a is None:raise HTTPException(409,'Aktifkan pencatatan pembayaran invoice terlebih dahulu.')
    if not _matching(a,doc):raise HTTPException(409,'Identitas atau nilai invoice berubah; periksa data sumber.')
    return a


def enroll(con,source,doc_id,data,actor):
    doc=document(con,source,doc_id)
    if doc['total']<0 or data.opening_paid>doc['total']:raise HTTPException(400,'Pembayaran awal melebihi nilai invoice.')
    due=day(data.due_date,True)
    old=con.execute('SELECT * FROM invoice_accounts WHERE source=? AND number=?',(source,doc['number'])).fetchone()
    if old:
        if not _matching(old,doc) or old['opening_paid']!=data.opening_paid or old['due_date']!=due:
            raise HTTPException(409,'Invoice sudah dilacak dengan data awal berbeda.')
        return {'id':old['id'],'replayed':True}
    cur=con.execute('INSERT INTO invoice_accounts(source,doc_id,number,customer,total,opening_paid,due_date,created_at) VALUES(?,?,?,?,?,?,?,?)',
        (source,doc_id,doc['number'],doc['customer'],doc['total'],data.opening_paid,due,int(time.time())))
    st.event(con,'invoice_tracking_started',cur.lastrowid,actor)
    return {'id':cur.lastrowid}


def _paid(con,a):
    return a['opening_paid']+con.execute('SELECT COALESCE(SUM(amount),0) n FROM invoice_payments WHERE account_id=? AND voided_at IS NULL',(a['id'],)).fetchone()['n']


def _existing_income(con,source,fid):
    imp=None
    try:
        if source=='dashboard':
            row=con.execute("SELECT id,amount,ts,note FROM finances WHERE id=? AND kind='income' AND id NOT IN (SELECT finance_id FROM finance_voids)",(fid,)).fetchone()
        elif source=='telegram':
            imp=st.imported()
            if imp is None:raise HTTPException(503,'Snapshot transaksi Telegram belum tersedia.')
            row=imp.execute("SELECT id,amount,ts,note FROM finance WHERE id=? AND kind='income'",(fid,)).fetchone()
        else:raise HTTPException(400,'Sumber transaksi tidak valid.')
        if not row:raise HTTPException(404,'Pemasukan yang dipilih tidak ditemukan.')
        return dict(row)
    except sqlite3.Error:
        raise HTTPException(503,'Data pemasukan tidak dapat dibaca.')
    finally:
        if imp is not None:imp.close()


def payment_issues(con,account_id=None):
    """Detect broken active receipt links; never repair cash or infer payment."""
    query="SELECT account_id,finance_source,finance_id,amount,ts FROM invoice_payments WHERE voided_at IS NULL"
    rows=list(con.execute(query+(" AND account_id=?" if account_id is not None else ""), (account_id,) if account_id is not None else ()))
    bad=set()
    local={r['id']:(r['amount'],r['ts']) for r in con.execute(
        "SELECT f.id,f.amount,f.ts FROM finances f JOIN invoice_payments p ON p.finance_source='dashboard' AND p.finance_id=f.id AND p.voided_at IS NULL WHERE f.kind='income' AND f.id NOT IN (SELECT finance_id FROM finance_voids)")}
    remote={}
    ids=sorted({r['finance_id'] for r in rows if r['finance_source']=='telegram'})
    if ids:
        imp=st.imported()
        if imp is not None:
            try:
                for i in range(0,len(ids),500):
                    batch=ids[i:i+500]
                    sql="SELECT id,amount,ts FROM finance WHERE kind='income' AND id IN ("+','.join('?' for _ in batch)+")"
                    for r in imp.execute(sql,batch):remote[r['id']]=(r['amount'],r['ts'])
            except sqlite3.Error:
                # An unavailable/incompatible snapshot cannot verify these links.
                remote.clear()
            finally:imp.close()
    for r in rows:
        actual=(local if r['finance_source']=='dashboard' else remote if r['finance_source']=='telegram' else {}).get(r['finance_id'])
        if actual!=(r['amount'],r['ts']):bad.add(r['account_id'])
    return bad


def pay(con,source,doc_id,data,actor):
    a=_account(con,source,doc_id)
    paydate=day(data.date)
    if paydate>datetime.now(TZ).date().isoformat():raise HTTPException(400,'Tanggal pembayaran tidak boleh di masa depan.')
    if bool(data.existing_source)!=bool(data.existing_id):
        raise HTTPException(400,'Pilih pemasukan yang sudah tercatat atau catat pembayaran baru.')
    fingerprint=json.dumps([a['id'],data.amount,paydate,data.note.strip(),data.existing_source,data.existing_id],ensure_ascii=False)
    old=con.execute('SELECT id,payload,voided_at FROM invoice_payments WHERE request_id=?',(data.request_id,)).fetchone()
    if old:
        if old['payload']!=fingerprint:raise HTTPException(409,'Permintaan pembayaran sudah dipakai.')
        if old['voided_at'] is not None:raise HTTPException(409,'Pembayaran ini sudah dibatalkan. Buat pembayaran baru jika diperlukan.')
        return {'id':old['id'],'replayed':True}
    if payment_issues(con,a['id']):
        raise HTTPException(409,'Pemasukan terkait berubah atau tidak tersedia. Periksa histori pembayaran sebelum mencatat pembayaran baru.')
    if data.amount>a['total']-_paid(con,a):
        raise HTTPException(409,'Pembayaran melebihi sisa tagihan. Segarkan data.')
    ts=int(datetime.fromisoformat(paydate+'T12:00:00').replace(tzinfo=TZ).timestamp())
    now=int(time.time())
    if data.existing_source:
        cash=_existing_income(con,data.existing_source,data.existing_id)
        if cash['amount']!=data.amount or datetime.fromtimestamp(cash['ts'],TZ).date().isoformat()!=paydate:
            raise HTTPException(409,'Nominal atau tanggal pemasukan tidak sama. Periksa transaksi yang dipilih.')
        fs,fid,new=data.existing_source,data.existing_id,0
        ts=cash['ts']
        if con.execute('SELECT 1 FROM invoice_payments WHERE finance_source=? AND finance_id=? AND voided_at IS NULL',(fs,fid)).fetchone():
            raise HTTPException(409,'Pemasukan ini sudah terhubung ke invoice.')
    else:
        fs,new='dashboard',1
        note=f"Pembayaran {a['number']} — {a['customer']}"
        if data.note.strip():note+=' | '+data.note.strip()
        fid=con.execute('INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES(?,?,?,?,?,?)',
            ('income',data.amount,'Pembayaran invoice',note[:500],ts,now)).lastrowid
        st.event(con,'finance_created',fid,actor)
    cur=con.execute('INSERT INTO invoice_payments(account_id,amount,ts,finance_source,finance_id,new_cash,request_id,payload,note,actor,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (a['id'],data.amount,ts,fs,fid,new,data.request_id,fingerprint,data.note.strip(),actor,now))
    st.event(con,'invoice_payment_created',cur.lastrowid,actor)
    return {'id':cur.lastrowid,'finance_source':fs,'finance_id':fid,'remaining':a['total']-_paid(con,a)}


def void(con,pid,reason,actor):
    r=con.execute('SELECT * FROM invoice_payments WHERE id=?',(pid,)).fetchone()
    if not r:raise HTTPException(404,'Pembayaran tidak ditemukan.')
    if r['voided_at'] is not None:return {'ok':True,'replayed':True}
    reason=reason.strip()
    if len(reason)<3:raise HTTPException(400,'Alasan pembatalan wajib diisi.')
    now=int(time.time())
    if r['new_cash']:
        con.execute('INSERT INTO finance_voids(finance_id,actor,reason,created_at) VALUES(?,?,?,?)',(r['finance_id'],actor,reason,now))
    con.execute('UPDATE invoice_payments SET voided_at=?,void_reason=? WHERE id=?',(now,reason,pid))
    st.event(con,'invoice_payment_voided',pid,actor)
    return {'ok':True}


def report(documents,snapshot,q='',status='all',limit=100,offset=0):
    if status not in ('all','untracked','unpaid','partial','paid','overdue','review','outstanding') or not 1<=limit<=500 or offset<0 or len(q)>200:
        raise HTTPException(400,'Filter piutang tidak valid.')
    today=datetime.now(TZ).date().isoformat()
    with st.db() as con:
        accounts={(r['source'],r['number']):dict(r) for r in con.execute('SELECT * FROM invoice_accounts')}
        totals={r['account_id']:r['paid'] for r in con.execute('SELECT account_id,SUM(amount) paid FROM invoice_payments WHERE voided_at IS NULL GROUP BY account_id')}
        bad=payment_issues(con)
        archived_accounts={(r['source'],r['number'],r['doc_id']) for r in con.execute("SELECT source,number,doc_id FROM document_archive WHERE kind='invoice'")}
    duplicates=Counter((d['source'],d['number']) for d in documents if d['kind']=='invoice')
    rows=[];seen=set();unknown=0;review=0
    for doc in documents:
        if doc['kind']!='invoice':continue
        key=(doc['source'],doc['number']);seen.add(key);a=accounts.get(key)
        if q.casefold().strip() not in (doc['number']+' '+doc['customer']).casefold():continue
        row={k:doc[k] for k in ('id','source','number','customer','total','created_at')}
        if duplicates[key]>1:
            row.update(status='review',paid=None,remaining=None,due_date='',overdue=False,review_reason='Nomor invoice ganda dalam satu sumber.')
        elif not a:
            row.update(status='untracked',paid=None,remaining=None,due_date='',overdue=False)
        elif not _matching(a,doc):
            row.update(status='review',paid=None,remaining=None,due_date='',overdue=False,review_reason='Identitas atau nilai invoice berubah.')
        elif a['id'] in bad or not 0<=a['opening_paid']+totals.get(a['id'],0)<=a['total']:
            row.update(status='review',paid=None,remaining=None,due_date=a['due_date'],overdue=False,account_id=a['id'],review_reason='Pemasukan terkait berubah atau saldo tidak konsisten.')
        else:
            paid=a['opening_paid']+totals.get(a['id'],0)
            remaining=a['total']-paid
            row.update(status='paid' if remaining==0 else ('partial' if paid else 'unpaid'),
                paid=paid,remaining=remaining,due_date=a['due_date'],overdue=bool(remaining and a['due_date'] and a['due_date']<today),account_id=a['id'])
        unknown+=row['status']=='untracked'
        review+=row['status']=='review'
        if status=='all' or (status=='overdue' and row['overdue']) or (status=='outstanding' and row['remaining'] is not None and row['remaining']>0) or row['status']==status:rows.append(row)
    tracked=[r for r in rows if r['remaining'] is not None]
    return {'count':len(rows),'tracked_count':len(tracked),'untracked_count':sum(r['status']=='untracked' for r in rows),
            'review_count':review,'unknown_matching_query':unknown,'missing_tracked_count':sum((k[0],k[1],accounts[k]['doc_id']) not in archived_accounts for k in set(accounts)-seen),
            'outstanding':sum(r['remaining'] for r in tracked),'paid':sum(r['paid'] for r in tracked),
            'overdue':sum(r['remaining'] for r in tracked if r['overdue']),
            'due_today':sum(r['remaining'] for r in tracked if r['due_date']==today),
            'snapshot':snapshot,'rows':rows[offset:offset+limit],'limit':limit,'offset':offset}
