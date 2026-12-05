import io
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from test_app import make_client, login


def test_filters_exports_and_bridge(tmp_path, monkeypatch):
    c=make_client(tmp_path,monkeypatch)
    assert c.get('/api/finance/report').status_code==401
    assert c.get('/api/finance/export/pdf').status_code==401
    login(c)
    from app import storage as st
    tz=ZoneInfo('Asia/Jakarta')
    def epoch(y,m,d,h=0):
        return int(datetime(y,m,d,h,tzinfo=tz).timestamp())
    with st.db() as con:
        con.execute("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES(?,?,?,?,?,?)",
                    ('income',2800000,'penjualan','=1+1',epoch(2026,12,1),0))
        con.executemany("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES(?,?,?,?,?,?)",
                        [('expense',1,'lainnya','future',epoch(2027,1,1),0)]*501)
        con.execute("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES(?,?,?,?,?,?)",
                    ('expense',200000,'lainnya','November',epoch(2026,11,30,23),0))
    d=tmp_path/'import';d.mkdir()
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute('INSERT INTO finance VALUES(?,?,?,?,?,?,?,?)',(1,99,'expense',2300000,'mesin','Jack A4S',epoch(2026,12,31,23),0))
    query='scope=2026-12'
    r=c.get('/api/finance/report?'+query+'&limit=1')
    assert r.status_code==200,r.text
    data=r.json()
    assert (data['income'],data['expense'],data['difference'],data['count'])==(2800000,2300000,500000,2)
    assert len(data['rows'])==1
    assert c.get('/api/finance/report?'+query+'&offset=1&limit=1').json()['rows'][0]['source']=='dashboard'
    assert c.get('/api/finance/report?'+query+'&source=telegram&q=jack').json()['count']==1
    assert c.get('/api/finance/report?start_date=2026-12-01&end_date=2026-12-31').json()['count']==2
    assert c.get('/api/finance/report?scope=2026-13').status_code==400
    assert c.get('/api/finance/report?start_date=2026-12-02&end_date=2026-12-01').status_code==400
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    assert c.get('/api/bridge/finance?'+query).status_code==401
    secret={'X-Tosbot-Bridge-Key':'x'*48}
    br=c.get('/api/bridge/finance?'+query,headers=secret).json()
    assert br['difference']==data['difference'] and br['count']==data['count']
    pdf=c.get('/api/finance/export/pdf?'+query)
    assert pdf.status_code==200 and pdf.content.startswith(b'%PDF')
    assert c.get('/api/bridge/finance/pdf?'+query).status_code==401
    assert c.get('/api/bridge/finance/pdf?'+query,headers=secret).content.startswith(b'%PDF')
    xlsx=c.get('/api/finance/export/xlsx?'+query)
    assert xlsx.status_code==200
    wb=load_workbook(io.BytesIO(xlsx.content))
    assert wb['Ringkasan']['B8'].value==500000
    rows=list(wb['Transaksi'].iter_rows(min_row=2))
    assert len(rows)==2 and sum(r[4].value for r in rows)==5100000
    cell=next(r[3] for r in rows if r[3].value=='=1+1')
    assert cell.data_type=='s'


def test_missing_snapshot_is_explicit(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);login(c)
    r=c.get('/api/finance/report?scope=2026-12').json()
    assert r['count']==0 and r['snapshot']['available'] is False

def test_historical_entry_retry_and_correction(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import storage as st
    data={'kind':'expense','amount':25000,'category':'Transport','note':'Bensin','date':'2026-11-30','request_id':'retry-same'}
    one=c.post('/api/finance',json=data,headers=h)
    assert one.status_code==200,one.text
    fid=one.json()['id']
    assert c.post('/api/finance',json=data,headers=h).json()['id']==fid
    assert c.post('/api/finance',json={**data,'amount':50000},headers=h).status_code==409
    assert c.post('/api/finance',json={**data,'date':'2026-02-30'},headers=h).status_code==400
    r=c.get('/api/finance/report?scope=2026-11').json()
    assert r['count']==1 and r['expense']==25000
    expected={k:r['rows'][0][k] for k in ('kind','amount','category','note','ts')}
    fix={**data,'date':'2026-12-01','amount':30000,'reason':'Koreksi bukti pembayaran','expected':expected}
    assert c.put(f'/api/finance/{fid}',json=fix,headers=h).status_code==200
    assert c.put(f'/api/finance/{fid}',json=fix,headers=h).status_code==409
    assert c.get('/api/finance/report?scope=2026-11').json()['count']==0
    assert c.get('/api/finance/report?scope=2026-12').json()['expense']==30000
    with st.db() as con:
        a=con.execute('SELECT * FROM finance_corrections').fetchone()
        assert a['actor']=='admin' and a['reason']=='Koreksi bukti pembayaran'
        assert con.execute('SELECT COUNT(*) FROM finance_corrections').fetchone()[0]==1


def test_complete_business_search_and_document_counts(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import storage as st
    with st.db() as con:
        con.executemany('INSERT INTO customers(name,created_at,updated_at) VALUES(?,?,?)',[(f'A Customer {i:04d}',0,0) for i in range(1501)])
        cid=con.execute("INSERT INTO customers(name,created_at,updated_at) VALUES('Z Target',0,0)").lastrowid
        jid=con.execute("INSERT INTO jobs(customer_id,machine,status,scheduled_date,created_at,updated_at) VALUES(?,'Old machine','baru','2026-12-05',0,0)",(cid,)).lastrowid
        con.executemany("INSERT INTO jobs(customer_id,machine,status,created_at,updated_at) VALUES(?,'Other machine','selesai',0,0)",[(cid,)]*1501)
        con.executemany("INSERT INTO web_documents(kind,number,customer,total,items_json,filename,created_at) VALUES('invoice',?,'X',1,'[]',?,0)",[(f'INV{i}',f'{i}.pdf') for i in range(401)])
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    key={'X-Tosbot-Bridge-Key':'x'*48}
    assert c.get('/api/bridge/customers?q=Z%20Target',headers=key).json()['count']==1
    assert c.get('/api/bridge/jobs?q=Old%20machine',headers=key).json()['count']==1
    assert c.get('/api/bridge/jobs?status=active',headers=key).json()['count']==1
    assert c.get(f'/api/bridge/jobs/{jid}',headers=key).json()['scheduled_date']=='2026-12-05'
    assert c.get('/api/bridge/documents',headers=key).json()['invoices']==401
    assert c.put(f'/api/jobs/{jid}',json={'customer_id':cid,'machine':'Corrected','scheduled_date':'2026-12-06'},headers=h).status_code==200
    assert c.get(f'/api/bridge/jobs/{jid}',headers=key).json()['machine']=='Corrected'
