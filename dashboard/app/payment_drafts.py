"""Chat-scoped, expiring invoice payment proposals; no cash until confirmation."""
from __future__ import annotations
import json,re,secrets,time
from datetime import datetime
from collections import Counter
from fastapi import HTTPException
from pydantic import BaseModel,Field
from . import storage as st, receivables as ar, finance_reports as fr

TTL=900
ACTIVE=('invoice','cash','confirm')

class Prepare(BaseModel):
    chat_id:int=Field(strict=True)
    q:str=Field(min_length=1,max_length=200)
    amount:int=Field(gt=0,le=10**13,strict=True)
    date:str=Field(min_length=10,max_length=10)
    note:str=Field(default='',max_length=400)

class Action(BaseModel):
    chat_id:int=Field(strict=True)
    actor_id:int=Field(gt=0,strict=True)
    token:str=Field(pattern=r'^[0-9a-f]{24}$')
    revision:int=Field(ge=0,le=100,strict=True)
    action:str=Field(pattern=r'^(?:invoice[0-4]|cash[0-4]|new|save|cancel)$')

def money(n):return 'Rp'+f'{n:,}'.replace(',','.')

def message(text,buttons=None):return {'text':text,'keyboard':buttons or []}

def button(label,token,rev,action):
    return {'text':label[:60],'callback_data':f'pay:{token}:{rev}:{action}'}

def fresh(snapshot):
    return snapshot.get('available') is True and isinstance(snapshot.get('age_seconds'),int) and snapshot['age_seconds']<=300

def fingerprint(d):
    return {k:d[k] for k in ('id','source','number','customer','total','created_at')}

def find_invoice(con,d,snapshot):
    if d['source']=='telegram' and not fresh(snapshot):raise HTTPException(409,'Snapshot Telegram belum terbaru. Coba lagi setelah sinkronisasi.')
    actual=ar.document(con,d['source'],d['id'])
    if fingerprint(actual)!=fingerprint(d):raise HTTPException(409,'Identitas invoice berubah. Buat rancangan baru.')
    a=ar._account(con,d['source'],d['id'])
    if ar.payment_issues(con,a['id']):raise HTTPException(409,'Pembayaran invoice perlu diperiksa di dashboard.')
    remaining=a['total']-ar._paid(con,a)
    if not 0<=remaining<=a['total']:raise HTTPException(409,'Saldo invoice tidak konsisten.')
    return a,remaining

def candidates(con,docs,snapshot,data):
    # Only active, tracked, unambiguous invoices with enough outstanding amount.
    q=data.q.strip().casefold()
    if not q:raise HTTPException(400,'Sebutkan nomor invoice atau nama pelanggan.')
    docs=[d for d in docs if d['kind']=='invoice']
    nums=Counter((d['source'],d['number']) for d in docs)
    exact=[d for d in docs if d['number'].casefold()==q]
    matched=exact or [d for d in docs if q in (d['number']+' '+d['customer']).casefold()]
    rows=[]
    for d in matched:
        if nums[(d['source'],d['number'])]>1:continue
        try:a,remaining=find_invoice(con,d,snapshot)
        except HTTPException:continue
        if remaining>=data.amount:rows.append({**fingerprint(d),'remaining':remaining,'account_id':a['id']})
    return rows

def cash_candidates(con,p,snapshot):
    # Read both stores; require a current, readable snapshot before creating
    # new income or linking any receipt, to reduce unseen duplicate risk.
    if not fresh(snapshot):raise HTTPException(409,'Snapshot keuangan Telegram belum terbaru. Coba lagi setelah sinkronisasi.')
    report=fr.read_report(fr.filters(start_date=p['date'],end_date=p['date'],kind='income'))
    if not fresh(report['snapshot']):raise HTTPException(409,'Data pemasukan Telegram belum terbaru.')
    linked={(r['finance_source'],r['finance_id']) for r in con.execute(
        'SELECT finance_source,finance_id FROM invoice_payments WHERE voided_at IS NULL')}
    return [{k:r[k] for k in ('source','id','amount','ts','note')} for r in report['rows']
            if r['amount']==p['amount'] and (r['source'],r['id']) not in linked]

def render(token,rev,state,p):
    if state=='saved':return message(p['result'])
    if state=='cancelled':return message('Rancangan pembayaran dibatalkan. Tidak ada perubahan kas atau piutang.')
    cancel=[button('Batal',token,rev,'cancel')]
    if state=='invoice':
        lines=['Pilih invoice untuk pembayaran '+money(p['amount'])+' · '+p['date']]
        rows=[]
        for i,d in enumerate(p['invoices']):
            lines.append(f"{i+1}. {d['number']} — {d['customer']} ({d['source']})\nSisa: {money(d['remaining'])}")
            rows.append([button(f"{i+1}. {d['number']} ({d['source']})",token,rev,'invoice'+str(i))])
        return message('\n\n'.join(lines),rows+[cancel])
    d=p['invoice']
    head=f"{d['number']} — {d['customer']} ({d['source']})\nPembayaran: {money(p['amount'])}\nTanggal: {p['date']}\nSisa sebelum: {money(d['remaining'])}\nSisa setelah: {money(d['remaining']-p['amount'])}"
    if state=='cash':
        rows=[];lines=[head,'Apakah uang ini sudah dicatat sebagai pemasukan?']
        for i,r in enumerate(p['receipts']):
            lines.append(f"{i+1}. {r['source']} — {str(r['note'])[:100] or 'tanpa keterangan'} ({money(r['amount'])})")
            rows.append([button(f'Hubungkan pemasukan {i+1}',token,rev,'cash'+str(i))])
        if not p['receipts']:lines.append('Tidak ada pemasukan belum terhubung dengan nominal dan tanggal persis. Periksa histori jika sebelumnya sudah dicatat pada tanggal berbeda.')
        if p.get('too_many_receipts'):
            lines.append('Terlalu banyak pemasukan yang cocok. Pilih dengan filter lengkap di Dashboard.')
            return message('\n\n'.join(lines),[cancel])
        lines.append('Jangan pilih pemasukan yang sudah termasuk saldo awal invoice. Pilih pemasukan baru hanya jika benar-benar belum dicatat.')
        rows.append([button('Belum tercatat — pemasukan baru',token,rev,'new')])
        return message('\n\n'.join(lines),rows+[cancel])
    if state=='confirm':
        r=p.get('receipt')
        mode=('Hubungkan pemasukan '+r['source']+' — '+str(r['note'])[:120]+' (tidak menambah kas)') if r else 'Catat pemasukan baru (menambah kas)'
        return message('Rancangan pembayaran — BELUM disimpan\n\n'+head+'\n'+mode+'\nCatatan: '+(p['note'] or '—'),
                       [[button('✅ Simpan pembayaran',token,rev,'save'),button('❌ Batal',token,rev,'cancel')]])
    raise HTTPException(409,'Tahap pembayaran tidak valid.')

def prepare(con,docs,snapshot,data):
    today=datetime.now(ar.TZ).date().isoformat()
    if ar.day(data.date)>today:raise HTTPException(400,'Tanggal pembayaran tidak boleh di masa depan.')
    now=int(time.time())
    old=con.execute("SELECT * FROM telegram_payment_drafts WHERE chat_id=? AND expires>? AND state IN ('invoice','cash','confirm') ORDER BY created_at DESC LIMIT 1",(data.chat_id,now)).fetchone()
    if old:
        result=render(old['token'],old['revision'],old['state'],json.loads(old['payload']))
        result['text']='Masih ada rancangan pembayaran aktif. Selesaikan atau batalkan dahulu.\n\n'+result['text']
        return result
    if not fresh(snapshot):raise HTTPException(409,'Snapshot Telegram belum terbaru. Coba lagi setelah sinkronisasi.')
    rows=candidates(con,docs,snapshot,data)
    if not rows:raise HTTPException(409,'Tidak ada invoice aktif terverifikasi dengan sisa yang mencukupi. Periksa nomor, saldo, atau status di Dashboard.')
    if len(rows)>5:raise HTTPException(409,'Ada lebih dari lima invoice cocok. Sebutkan nomor invoice yang lebih spesifik.')
    p={'amount':data.amount,'date':data.date,'note':data.note.strip(),'invoices':rows}
    token=secrets.token_hex(12)
    con.execute('INSERT INTO telegram_payment_drafts(token,chat_id,revision,state,payload,created_at,expires) VALUES(?,?,0,?,?,?,?)',
                (token,data.chat_id,'invoice',json.dumps(p,ensure_ascii=False),now,now+TTL))
    return render(token,0,'invoice',p)

def act(con,docs,snapshot,data):
    row=con.execute('SELECT * FROM telegram_payment_drafts WHERE token=? AND chat_id=?',(data.token,data.chat_id)).fetchone()
    if not row:raise HTTPException(404,'Rancangan pembayaran tidak ditemukan di chat ini.')
    state=row['state'];rev=row['revision'];p=json.loads(row['payload'])
    if state=='saved':return render(data.token,rev,state,p)
    if state=='cancelled':return render(data.token,rev,state,p)
    if row['expires']<=int(time.time()):raise HTTPException(409,'Rancangan kedaluwarsa. Minta pembayaran baru.')
    if rev!=data.revision:
        # A replay may redisplay the current preview, but never perform another action.
        return render(data.token,rev,state,p)
    action=data.action
    if action=='cancel':state='cancelled'
    elif state=='invoice' and action.startswith('invoice'):
        idx=int(action[-1])
        if idx>=len(p['invoices']):raise HTTPException(400,'Pilihan invoice tidak valid.')
        d=p['invoices'][idx];a,remaining=find_invoice(con,d,snapshot)
        if remaining<p['amount'] or remaining!=d['remaining'] or a['id']!=d['account_id']:
            raise HTTPException(409,'Saldo invoice berubah. Batalkan rancangan dan buat ulang.')
        p['invoice']=d
        receipts=cash_candidates(con,p,snapshot)
        p['too_many_receipts']=len(receipts)>5;p['receipts']=receipts[:5]
        state='cash'
    elif state=='cash' and (action=='new' or action.startswith('cash')):
        if p.get('too_many_receipts'):raise HTTPException(409,'Gunakan pencarian pemasukan di Dashboard.')
        if action=='new':p['receipt']=None
        else:
            idx=int(action[-1])
            if idx>=len(p['receipts']):raise HTTPException(400,'Pilihan pemasukan tidak valid.')
            p['receipt']=p['receipts'][idx]
        state='confirm'
    elif state=='confirm' and action=='save':
        d=p['invoice'];a,remaining=find_invoice(con,d,snapshot)
        # Also reject duplicate invoice numbers introduced since selection.
        if sum(x['source']==d['source'] and x['number']==d['number'] and x['kind']=='invoice' for x in docs)!=1:
            raise HTTPException(409,'Nomor invoice tidak unik. Batalkan dan periksa sumber.')
        if remaining!=d['remaining'] or a['id']!=d['account_id']:
            raise HTTPException(409,'Saldo invoice berubah. Batalkan rancangan dan buat ulang.')
        available=cash_candidates(con,p,snapshot)
        r=p['receipt']
        if r and r not in available:raise HTTPException(409,'Pemasukan terkait berubah atau sudah dipakai. Batalkan rancangan dan buat ulang.')
        if not r and available!=p['receipts']:
            raise HTTPException(409,'Daftar pemasukan cocok berubah. Batalkan rancangan dan periksa ulang untuk menghindari duplikasi.')
        payment=ar.Payment(amount=p['amount'],date=p['date'],note=p['note'],request_id='telegram-'+data.token,
                           existing_source=r['source'] if r else '',existing_id=r['id'] if r else None)
        result=ar.pay(con,d['source'],d['id'],payment,f'telegram:{data.chat_id}:{data.actor_id}')
        p['result']=f"✅ Pembayaran tersimpan #{result['id']}\n{d['number']} — {d['customer']}\n{money(p['amount'])} · {p['date']}\nSisa: {money(d['remaining']-p['amount'])}\n"+('Pemasukan lama dihubungkan; kas tidak bertambah.' if r else 'Pemasukan baru tercatat di Dashboard.')
        state='saved'
    else:raise HTTPException(409,'Tombol tidak sesuai tahap pembayaran.')
    rev+=1
    con.execute('UPDATE telegram_payment_drafts SET revision=?,state=?,payload=? WHERE token=?',(rev,state,json.dumps(p,ensure_ascii=False),data.token))
    return render(data.token,rev,state,p)
