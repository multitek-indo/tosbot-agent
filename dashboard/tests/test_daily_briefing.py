from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from test_app import make_client,login,good_company

def test_briefing_uses_full_jobs_and_verified_receivables(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);h=login(c)
    from app import main,storage as st
    monkeypatch.setattr(main,'company_config',lambda:good_company(tmp_path))
    monkeypatch.setenv('DASHBOARD_BRIDGE_TOKEN','x'*48)
    today=datetime.now(ZoneInfo('Asia/Jakarta')).date()
    yesterday=today-timedelta(days=1)
    with st.db() as con:
        cid=con.execute("INSERT INTO customers(name,created_at,updated_at) VALUES('PT Example',0,0)").lastrowid
        for status,day in [('baru',str(today)),('proses',str(yesterday)),('selesai',str(yesterday)),('baru',''),('baru','bad-date')]:
            con.execute("INSERT INTO jobs(customer_id,machine,status,scheduled_date,created_at,updated_at) VALUES(?,'Machine',?,?,0,0)",(cid,status,day))
        con.execute("INSERT INTO web_documents(kind,number,customer,total,items_json,filename,created_at) VALUES('invoice','OLD','Example',50000,'[]','old.pdf',0)")
    r=c.post('/api/documents',json={'kind':'invoice','customer':'PT Example','due_date':str(today),'items':[{'name':'Repair','qty':1,'price':300000}]},headers=h)
    assert r.status_code==200,r.text
    assert c.post('/api/finance',json={'kind':'income','amount':100000,'category':'Test','date':str(today)},headers=h).status_code==200
    r=c.get('/api/bridge/briefing',headers={'X-Tosbot-Bridge-Key':'x'*48})
    assert r.status_code==200,r.text
    d=r.json()
    assert d['jobs']['active']==4 and d['jobs']['today_count']==1 and d['jobs']['late_count']==1
    assert d['jobs']['unscheduled']==1 and d['jobs']['invalid_dates']==1
    assert d['cash']['today']['income']==100000
    assert d['receivables']['outstanding']==300000 and d['receivables']['due_today']==300000
    assert d['receivables']['unknown_matching_query']==1
