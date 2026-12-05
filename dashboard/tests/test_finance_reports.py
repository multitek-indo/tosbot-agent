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
