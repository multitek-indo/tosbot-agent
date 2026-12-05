from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3

from test_app import make_client,login,good_company


def test_invoice_payment_and_void(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main, storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    inv=c.post('/api/documents',json={'kind':'invoice','customer':'PT Example','due_date':'2020-01-01','items':[{'name':'Repair','qty':2,'price':500000}]},headers=h)
    assert inv.status_code==200,inv.text
    iid=inv.json()['id']
    path=f'/api/receivables/dashboard/{iid}/payments'
    initial=c.get('/api/receivables').json()
    assert initial['outstanding']==1000000 and initial['overdue']==1000000
    payment={'amount':400000,'date':'2020-01-02','request_id':'test-payment-unique-01'}
    r=c.post(path,json=payment,headers=h)
    assert r.status_code==200,r.text
    pid=r.json()['id'];fid=r.json()['finance_id']
    assert c.post(path,json=payment,headers=h).json()['id']==pid
    assert c.get('/api/receivables?status=outstanding').json()['outstanding']==600000
    assert c.get('/api/finance/report').json()['income']==400000
    assert c.post(path,json={**payment,'request_id':'test-payment-unique-02','amount':600001},headers=h).status_code==409
    assert c.post(path,json={**payment,'request_id':'test-payment-unique-03','amount':True},headers=h).status_code==422
    row=c.get('/api/finance/report').json()['rows'][0]
    assert row['invoice_linked'] is True
    change={'kind':'income','amount':1,'category':'test','date':'2020-01-02','reason':'test correction','expected':row}
    assert c.put(f'/api/finance/{fid}',json=change,headers=h).status_code==409
    assert c.post(f'/api/receivables/payments/{pid}/void',json={'reason':'salah catat'},headers=h).status_code==200
    assert c.get('/api/finance/report').json()['income']==0
    assert c.get('/api/finance').json()==[]
    assert c.get('/api/receivables').json()['outstanding']==1000000
    assert c.get(path).json()['payments'][0]['void_reason']=='salah catat'
    assert c.post(path,json=payment,headers=h).status_code==409
    with st.db() as con:
        assert con.execute('SELECT COUNT(*) FROM finances').fetchone()[0]==1


def test_legacy_unknown_and_link_existing_income(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    d=tmp_path/'import';d.mkdir()
    stamp=int(datetime(2020,1,2,12,tzinfo=ZoneInfo('Asia/Jakarta')).timestamp())
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute("INSERT INTO documents VALUES(1,2,'invoice','INV/2020/0001','PT Example',1000000,?)",(stamp,))
        con.execute("INSERT INTO finance VALUES(7,2,'income',200000,'Payment','Example',?,?)",(stamp,stamp))
    before=c.get('/api/receivables').json()
    assert before['outstanding']==0 and before['unknown_matching_query']==1 and before['rows'][0]['remaining'] is None
    path='/api/receivables/telegram/1'
    assert c.post(path+'/track',json={'opening_paid':300000},headers=h).status_code==200
    assert c.get('/api/finance/report').json()['income']==200000
    assert c.get('/api/receivables').json()['outstanding']==700000
    data={'amount':200000,'date':'2020-01-02','existing_source':'telegram','existing_id':7,'request_id':'test-linked-payment-01'}
    r=c.post(path+'/payments',json=data,headers=h)
    assert r.status_code==200,r.text
    assert c.get('/api/finance/report').json()['income']==200000
    assert c.get('/api/receivables').json()['outstanding']==500000
    assert c.post(path+'/payments',json={**data,'request_id':'test-linked-payment-02'},headers=h).status_code==409
    assert c.post('/api/receivables/payments/'+str(r.json()['id'])+'/void',json={'reason':'wrong invoice'},headers=h).status_code==200
    assert c.get('/api/finance/report').json()['income']==200000
    assert c.get('/api/receivables').json()['outstanding']==700000
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    br=c.get('/api/bridge/receivables?status=outstanding',headers={'X-Tosbot-Bridge-Key':'x'*48})
    assert br.status_code==200 and br.json()['outstanding']==700000


def test_offer_conversion_preserves_discount_and_is_idempotent(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    offer={'kind':'offer','customer':'PT Example','discount':100000,'items':[{'name':'Repair','qty':2,'price':500000}]}
    r=c.post('/api/documents',json=offer,headers=h)
    assert r.status_code==200,r.text
    oid=r.json()['id'];path=f'/api/documents/web/{oid}'
    prev=c.get(path+'/conversion-preview').json()
    assert prev['discount']==100000 and prev['total']==900000
    inv=c.post(path+'/convert',json={'po_number':'PO-TEST'},headers=h)
    assert inv.status_code==200,inv.text
    assert inv.json()['total']==900000
    assert c.post(path+'/convert',json={'po_number':'PO-TEST'},headers=h).json()['id']==inv.json()['id']
    assert c.get('/api/receivables').json()['outstanding']==900000
    assert c.get('/api/finance/report').json()['income']==0
    with st.db() as con:
        assert con.execute("SELECT COUNT(*) FROM web_documents WHERE kind='invoice'").fetchone()[0]==1


def test_unknown_invoice_not_counted_as_unpaid(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import storage as st
    with st.db() as con:
        con.execute("INSERT INTO web_documents(kind,number,customer,total,items_json,filename,created_at) VALUES('invoice','OLD','Example',50000,'[]','old.pdf',0)")
    r=c.get('/api/receivables?status=outstanding').json()
    assert r['count']==0 and r['outstanding']==0 and r['unknown_matching_query']==1


def test_changed_linked_receipt_excluded_from_verified_balance(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    d=tmp_path/'import';d.mkdir()
    stamp=int(datetime(2020,1,2,12,tzinfo=ZoneInfo('Asia/Jakarta')).timestamp())
    snapshot=d/'tosbot_snapshot.sqlite3'
    with sqlite3.connect(snapshot) as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute("INSERT INTO documents VALUES(1,2,'invoice','INV/001','PT Example',1000000,?)",(stamp,))
        con.execute("INSERT INTO finance VALUES(7,2,'income',200000,'Payment','Example',?,?)",(stamp,stamp))
    path='/api/receivables/telegram/1'
    assert c.post(path+'/track',json={'opening_paid':0},headers=h).status_code==200
    data={'amount':200000,'date':'2020-01-02','existing_source':'telegram','existing_id':7,'request_id':'changed-link-test-01'}
    r=c.post(path+'/payments',json=data,headers=h)
    assert r.status_code==200,r.text
    pid=r.json()['id']
    assert c.get('/api/receivables').json()['outstanding']==800000
    with sqlite3.connect(snapshot) as con:
        con.execute('UPDATE finance SET amount=300000 WHERE id=7')
    report=c.get('/api/receivables').json()
    assert report['review_count']==1 and report['rows'][0]['status']=='review'
    assert report['rows'][0]['remaining'] is None and report['tracked_count']==0
    assert c.post(path+'/payments',json={'amount':100000,'date':'2020-01-02','request_id':'changed-link-test-02'},headers=h).status_code==409
    assert c.get(path+'/payments').json()['payments'][0]['id']==pid
    assert c.post(f'/api/receivables/payments/{pid}/void',json={'reason':'reconcile source'},headers=h).status_code==200
    assert c.get('/api/receivables').json()['outstanding']==1000000
    assert c.get('/api/finance/report').json()['income']==300000


def test_available_income_search_after_filter_and_pagination(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    inv=c.post('/api/documents',json={'kind':'invoice','customer':'Example','items':[{'name':'Repair','qty':1,'price':1000000}]},headers=h)
    assert inv.status_code==200,inv.text
    path=f"/api/receivables/dashboard/{inv.json()['id']}"
    stamp=int(datetime(2020,1,2,12,tzinfo=ZoneInfo('Asia/Jakarta')).timestamp())
    with st.db() as con:
        target=con.execute("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES('income',250000,'Transfer','historical receipt',?,?)",(stamp,stamp)).lastrowid
        con.executemany("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES('income',1000,'Other','recent receipt',?,?)",[(stamp+86400+i,stamp+86400+i) for i in range(130)])
        con.execute("INSERT INTO finances(kind,amount,category,note,ts,created_at) VALUES('income',2000000,'Transfer','historical oversized',?,?)",(stamp,stamp))
    r=c.get(path+'/available-income?limit=30&offset=120').json()
    assert r['count']==131 and target in [x['id'] for x in r['rows']]
    r=c.get(path+'/available-income?q=historical&start_date=2020-01-02&end_date=2020-01-02&amount=250000').json()
    assert r['count']==1 and r['rows'][0]['id']==target
    assert c.post(path+'/payments',json={'amount':250000,'date':'2020-01-02','existing_source':'dashboard','existing_id':target,'request_id':'historical-search-test'},headers=h).status_code==200
    assert c.get(path+'/available-income?q=historical').json()['count']==0
    assert c.get('/api/finance/report').json()['income']==2380000
