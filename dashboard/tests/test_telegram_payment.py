import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from test_app import make_client,login,good_company

def test_payment_workflow(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    bh={'X-Tosbot-Bridge-Key':'x'*48}
    d=tmp_path/'import';d.mkdir()
    day=datetime.now(ZoneInfo('Asia/Jakarta')).date().isoformat()
    ts=int(datetime.fromisoformat(day+'T12:00:00').replace(tzinfo=ZoneInfo('Asia/Jakarta')).timestamp())
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
        con.execute("INSERT INTO finance VALUES(1,55,'income',200000,'Transfer','receipt',?,?)",(ts,ts))
    inv=c.post('/api/documents',json={'kind':'invoice','customer':'Example','items':[{'name':'Repair','qty':1,'price':1000000}]},headers=h).json()
    base='/api/bridge/payment-drafts'
    body={'chat_id':55,'q':inv['number'],'amount':200000,'date':day}
    assert c.post(base,json=body).status_code==401
    def post(b):
        r=c.post(base,json=b,headers=bh);assert r.status_code==200,r.text;return r.json()
    def act(cb,chat=55,headers=bh):
        _,token,rev,action=cb.split(':')
        return c.post(base+'/action',json={'chat_id':chat,'actor_id':55,'token':token,'revision':int(rev),'action':action},headers=headers)
    def step(m,prefix):
        cb=next(b['callback_data'] for row in m['keyboard'] for b in row if b['callback_data'].split(':')[-1].startswith(prefix))
        r=act(cb);assert r.status_code==200,r.text
        return r.json(),cb
    start=post(body)
    recovered=post(body)
    assert recovered['keyboard']==start['keyboard'] and 'rancangan pembayaran aktif' in recovered['text']
    assert c.get('/api/finance/report').json()['income']==200000
    cash,_=step(start,'invoice')
    confirm,_=step(cash,'cash')
    assert c.get('/api/receivables').json()['outstanding']==1000000
    saved,cb=step(confirm,'save')
    assert act(cb,chat=99).status_code==404
    assert act(cb).json()==saved
    assert c.get('/api/receivables').json()['outstanding']==800000
    assert c.get('/api/finance/report').json()['income']==200000
    start=post({**body,'amount':300000});cash,_=step(start,'invoice');confirm,_=step(cash,'new')
    saved,cb=step(confirm,'save')
    assert act(cb).json()==saved
    assert c.get('/api/receivables').json()['outstanding']==500000
    assert c.get('/api/finance/report').json()['income']==500000
    start=post({**body,'amount':100000});cash,_=step(start,'invoice');confirm,_=step(cash,'new')
    _,cb=step(confirm,'cancel')
    assert c.get('/api/finance/report').json()['income']==500000
    assert c.get('/api/receivables').json()['outstanding']==500000
    start=post({**body,'amount':100000});cash,_=step(start,'invoice');confirm,_=step(cash,'new')
    with st.db() as con:
        con.execute('UPDATE telegram_payment_drafts SET expires=0 WHERE state=?',('confirm',))
    cb=confirm['keyboard'][0][0]['callback_data']
    assert act(cb).status_code==409
    assert c.get('/api/finance/report').json()['income']==500000


def test_cancel_before_selection_and_changed_balance(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    bh={'X-Tosbot-Bridge-Key':'x'*48}
    d=tmp_path/'import';d.mkdir()
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE documents(id INTEGER,owner INTEGER,kind TEXT,number TEXT,customer TEXT,total INTEGER,created_at INTEGER)')
        con.execute('CREATE TABLE finance(id INTEGER,owner INTEGER,kind TEXT,amount INTEGER,category TEXT,note TEXT,ts INTEGER,created_at INTEGER)')
    day=datetime.now(ZoneInfo('Asia/Jakarta')).date().isoformat()
    inv=c.post('/api/documents',json={'kind':'invoice','customer':'Example','items':[{'name':'Repair','qty':1,'price':1000000}]},headers=h).json()
    base='/api/bridge/payment-drafts'
    body={'chat_id':55,'q':inv['number'],'amount':200000,'date':day}
    def start():
        r=c.post(base,json=body,headers=bh);assert r.status_code==200,r.text;return r.json()
    def step(m,action,expected=200):
        cb=next(b['callback_data'] for row in m['keyboard'] for b in row if b['callback_data'].split(':')[-1]==action)
        _,token,rev,action=cb.split(':')
        r=c.post(base+'/action',json={'chat_id':55,'actor_id':55,'token':token,'revision':int(rev),'action':action},headers=bh)
        assert r.status_code==expected,r.text
        return r.json()
    assert 'dibatalkan' in step(start(),'cancel')['text']
    confirm=step(step(start(),'invoice0'),'new')
    # A separate Dashboard payment changes the balance before Save.
    p=c.post(f"/api/receivables/dashboard/{inv['id']}/payments",json={'amount':100000,'date':day,'request_id':'other-dashboard-payment'},headers=h)
    assert p.status_code==200,p.text
    assert 'Saldo invoice berubah' in step(confirm,'save',409)['detail']
    assert c.get('/api/finance/report').json()['income']==100000
    assert 'dibatalkan' in step(confirm,'cancel')['text']
    import os,time
    old=time.time()-600
    os.utime(d/'tosbot_snapshot.sqlite3',(old,old))
    assert c.post(base,json=body,headers=bh).status_code==409
