import sqlite3
from test_app import make_client,login,good_company

def payload(d):
    return {k:d[k] for k in ('number','kind','created_at','customer','total')}

def test_archiving_both_sources_and_restore(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    bh={'X-Tosbot-Bridge-Key':'x'*48}
    inv=c.post('/api/documents',json={'kind':'invoice','customer':'Example','items':[{'name':'Repair','qty':1,'price':100000}]},headers=h).json()
    d=tmp_path/'import';d.mkdir();snap=d/'tosbot_snapshot.sqlite3'
    with sqlite3.connect(snap) as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute("INSERT INTO documents VALUES(1,2,'invoice','OLD','Example',50000,1000)")
    docs=c.get('/api/documents').json()
    assert len(docs)==2
    for doc in docs:
        path=f"/api/documents/{doc['source']}/{doc['id']}/archive"
        assert c.post(path,json={**payload(doc),'total':99},headers=h).status_code==409
        assert c.post(path,json=payload(doc),headers=h).status_code==200
        assert c.post(path,json=payload(doc),headers=h).json()['replayed']
    assert c.get('/api/documents').json()==[]
    assert c.get('/api/overview').json()['invoice_total']==0
    assert c.get('/api/bridge/documents',headers=bh).json()['count']==0
    ar=c.get('/api/receivables').json()
    assert ar['count']==ar['outstanding']==ar['missing_tracked_count']==0
    assert c.get(inv['download']).status_code==200
    assert c.post('/api/receivables/telegram/1/track',json={'opening_paid':0},headers=h).status_code==409
    assert len(c.get('/api/documents/trash').json())==2
    # Snapshot is replaced by a new sync, but unchanged identity remains excluded.
    with sqlite3.connect(snap) as con:
        assert con.execute('SELECT COUNT(*) FROM documents').fetchone()[0]==1
    assert c.get('/api/documents').json()==[]
    for doc in docs:
        path=f"/api/documents/{doc['source']}/{doc['id']}/restore"
        assert c.post(path,json=payload(doc),headers=h).status_code==200
    assert c.get('/api/documents/trash').json()==[]
    assert c.get('/api/overview').json()['invoice_total']==150000
    assert c.get('/api/receivables').json()['outstanding']==100000
    with st.db() as con:
        assert con.execute('SELECT COUNT(*) FROM document_archive_events').fetchone()[0]==4

def test_payment_guard_and_conversion_guard(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    invoice={'kind':'invoice','customer':'Example','items':[{'name':'Repair','qty':1,'price':100000}]}
    inv=c.post('/api/documents',json=invoice,headers=h).json()
    doc=c.get('/api/documents').json()[0];iid=inv['id']
    r=c.post(f'/api/receivables/dashboard/{iid}/payments',json={'amount':20000,'date':'2020-01-02','request_id':'archive-test-payment'},headers=h)
    assert r.status_code==200,r.text
    assert c.post(f'/api/documents/dashboard/{iid}/archive',json=payload(doc),headers=h).status_code==409
    assert c.get('/api/finance/report').json()['income']==20000
    offer=c.post('/api/documents',json={**invoice,'kind':'offer'},headers=h).json()
    doc=next(d for d in c.get('/api/documents').json() if d['kind']=='offer')
    path=f"/api/documents/dashboard/{offer['id']}"
    assert c.post(path+'/archive',json=payload(doc),headers=h).status_code==200
    assert c.get(f"/api/documents/web/{offer['id']}/conversion-preview").status_code==409
    assert c.post(f"/api/documents/web/{offer['id']}/convert",json={},headers=h).status_code==409
