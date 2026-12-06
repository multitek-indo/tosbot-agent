import sqlite3
from test_app import make_client,login,good_company

def test_business_overview_archive_payments_and_unknown(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    d=tmp_path/'import';d.mkdir()
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute("INSERT INTO documents VALUES(1,2,'invoice','OLD','Example',50000,1000)")
        con.execute("INSERT INTO documents VALUES(2,2,'offer','OFFER','Example',100000,1000)")
    def create(kind,amount,due=''):
        r=c.post('/api/documents',json={'kind':kind,'customer':'Example','due_date':due,'items':[{'name':'Repair','qty':1,'price':amount}]},headers=h)
        assert r.status_code==200,r.text
        return r.json()
    i=create('invoice',1000000,'2020-01-01')
    j=create('invoice',200000)
    o=create('offer',2000000)
    def overview():
        r=c.get('/api/overview');assert r.status_code==200,r.text
        a=c.get('/api/receivables?limit=1').json()
        b=r.json()['business']
        for k in ('outstanding','paid','overdue','tracked_count','untracked_count','review_count','missing_tracked_count'):
            assert b[k]==a[k],k
        return r.json()
    r=overview();b=r['business']
    assert (r['invoice_total'],b['offer_total'],b['invoice_count'],b['offer_count'])==(1250000,2100000,3,2)
    assert (b['outstanding'],b['paid'],b['overdue'],b['untracked_count'])==(1200000,0,1000000,1)
    r=c.post(f"/api/receivables/dashboard/{i['id']}/payments",json={'amount':400000,'date':'2020-01-02','request_id':'overview-payment-01'},headers=h)
    assert r.status_code==200,r.text
    pid=r.json()['id']
    b=overview()['business']
    assert (b['outstanding'],b['paid'],b['overdue'])==(800000,400000,600000)
    docs=c.get('/api/documents').json()
    def archive(source,id):
        doc=next(x for x in docs if x['source']==source and x['id']==id)
        payload={k:doc[k] for k in ('number','kind','created_at','customer','total')}
        path=f'/api/documents/{source}/{id}'
        res=c.post(path+'/archive',json=payload,headers=h);assert res.status_code==200,res.text
        return path,payload
    path,payload=archive('dashboard',o['id'])
    r=overview();assert r['invoice_total']==1250000 and r['business']['offer_total']==100000
    old,pay=archive('telegram',1)
    r=overview();assert r['invoice_total']==1200000 and r['business']['untracked_count']==0
    assert c.post(old+'/restore',json=pay,headers=h).status_code==200
    assert c.post(path+'/restore',json=payload,headers=h).status_code==200
    r=overview();assert r['invoice_total']==1250000 and r['business']['offer_total']==2100000
    assert c.post(f'/api/receivables/payments/{pid}/void',json={'reason':'test correction'},headers=h).status_code==200
    b=overview()['business'];assert b['paid']==0 and b['outstanding']==1200000
    archive('dashboard',i['id'])
    r=overview();assert r['invoice_total']==250000 and r['business']['outstanding']==200000
    assert c.get('/api/finance/report').json()['income']==0

def test_missing_snapshot_and_empty_overview(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);login(c)
    r=c.get('/api/overview').json()
    assert not r['snapshot']['available']
    assert r['invoice_total']==0 and all(v==0 for v in r['business'].values())
