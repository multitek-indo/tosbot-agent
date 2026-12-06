"""Real Chromium UI smoke test with intercepted synthetic API; never contacts production."""
import json
import shutil
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect

STATIC=Path(__file__).resolve().parents[1]/'dashboard/app/static'
BASE='http://127.0.0.1:8765'
jobs=[dict(id=i,customer_id=1,customer='PT Contoh',machine='Jack' if i!=29 else 'JUKI 1900',problem='Keluhan mesin',
           technician='imam' if i%2 else 'IMAM',status='baru',scheduled_date='2020-01-01',estimate=1000*i,photo_count=0,created_at=i)
      for i in range(1,31)]
customers=[dict(id=1,name='PT Contoh',pic='Bu Uji',phone='0800',email='demo@example.invalid')]
docs=[dict(id=1,source='telegram',kind='offer',number='PEN/1',customer='PT Contoh',total=2000,created_at=1700000000,download='/api/demo.pdf'),
      dict(id=1,source='dashboard',kind='invoice',number='INV/1',customer='PT Lain',total=1000,created_at=1700000001,download='/api/demo.pdf')]
trash=[dict(id=4,source='telegram',kind='offer',number='PEN/4',customer='PT Archive',total=500,created_at=1700000000,archived_at=1700000003,reason='Test',available=True,download='/api/demo.pdf')]
snap=dict(available=True,age_seconds=20)
overview=dict(customers=1,active_jobs=30,completed_jobs=0,invoice_total=1000,
              business=dict(offer_total=2000,offer_count=1,invoice_count=1,outstanding=1000,paid=0,overdue=0,tracked_count=1,untracked_count=0,review_count=0,missing_tracked_count=0),
              trend=[],recent_jobs=[],recent_documents=[],snapshot=snap)
server=dict(cpu_percent=1,ram_percent=2,disk_percent=3,ram_used=1,ram_total=2,disk_used=1,disk_total=2,service='active',hostname='fixture',uptime_seconds=100,snapshot=snap)
payments=dict(rows=[],count=0,offset=0,limit=50,outstanding=0,overdue=0,paid=0,unknown_matching_query=0,missing_tracked_count=0,review_count=0,snapshot=snap)
writes=[];requests=[];errors=[]

def route(r):
    u=urlsplit(r.request.url);p=u.path
    if p=='/':return r.fulfill(status=200,content_type='text/html',body=(STATIC/'index.html').read_text())
    if p.startswith('/static/'):
        name=p.rsplit('/',1)[-1]
        if name in ('app.js','settings.js','style.css'):
            return r.fulfill(status=200,content_type='text/css' if name.endswith('.css') else 'application/javascript',body=(STATIC/name).read_text())
    if p.startswith('/api/'):
        requests.append((p,parse_qs(u.query)))
        if r.request.method!='GET':
            writes.append((p,r.request.method,r.request.post_data_json))
            if p=='/api/jobs/29/status' and r.request.method=='PATCH':
                jobs[28]['status']=r.request.post_data_json['status']
                return r.fulfill(json={'ok':True})
            return r.fulfill(status=400,json={'detail':'Unexpected test write'})
        data={'/api/me':dict(csrf='fixture',username='admin'),'/api/branding':dict(company_name='PT UJI',has_logo=False),
              '/api/overview':overview,'/api/server':server,'/api/jobs':jobs,'/api/customers':customers,
              '/api/documents':docs,'/api/document-settings':dict(missing=[]),'/api/receivables':payments,
              '/api/documents/trash':trash,'/api/reminders':[dict(id=1,title='Rapat',due=2000000000,state='pending'),dict(id=2,title='Servis',due=2000000001,state='sent')],
              '/api/finance/report':dict(rows=[],income=0,expense=0,difference=0,count=0,offset=0,limit=25,snapshot=snap)}
        if p in data:return r.fulfill(json=data[p])
    r.fulfill(status=404,body='Not found')

with sync_playwright() as pw:
    chrome=shutil.which('google-chrome') or shutil.which('chromium')
    browser=pw.chromium.launch(headless=True,**({'executable_path':chrome} if chrome else {}))
    page=browser.new_page(viewport={'width':1440,'height':900})
    page.set_default_timeout(12000)
    page.on('pageerror',lambda exc:errors.append(str(exc)))
    page.route(BASE+'/**',route)
    page.goto(BASE)
    expect(page.get_by_role('heading',name='Ringkasan operasional')).to_be_visible()
    page.locator('[data-focus=late]').click()
    expect(page.locator('#list-jobs [data-list-field=schedule]')).to_have_value('late')
    expect(page.locator('#list-jobs tbody tr')).to_have_count(25)
    page.locator('#list-jobs [data-list-next]').click()
    expect(page.locator('#list-jobs tbody tr')).to_have_count(5)
    page.locator('#list-jobs [data-list-reset]').click()
    page.locator('#list-jobs [data-list-field=q]').fill('juki')
    expect(page.locator('#list-jobs tbody tr')).to_have_count(1)
    expect(page.locator('#list-jobs [data-edit-job]')).to_have_attribute('data-edit-job','29')
    page.locator('#list-jobs [data-edit-job]').click()
    expect(page.locator('#field-machine')).to_have_value('JUKI 1900')
    page.locator('#cancel-dialog').click()
    page.locator('#list-jobs [data-status="29"]').select_option('selesai')
    expect(page.locator('#list-jobs [data-status="29"]')).to_have_value('selesai')
    assert writes==[('/api/jobs/29/status','PATCH',{'status':'selesai'})],writes
    page.locator('#list-jobs [data-list-reset]').click()
    page.locator('#list-jobs [data-list-field=size]').select_option('10')
    expect(page.locator('#list-jobs tbody tr')).to_have_count(10)
    page.locator('#list-jobs [data-list-field=q]').fill('missing')
    expect(page.get_by_text('Tidak ada data yang cocok. Ubah atau reset filter.')).to_be_visible()
    page.locator('#list-jobs [data-list-reset]').click()
    expect(page.locator('#list-jobs tbody tr')).to_have_count(25)
    page.locator('.nav-link[data-view=customers]').click()
    page.locator('#list-customers [data-list-field=q]').fill('bu uji')
    expect(page.locator('#list-customers tbody tr')).to_have_count(1)
    page.locator('.nav-link[data-view=documents]').click()
    page.locator('[data-doc-tab=active]').click()
    expect(page.locator('[data-doc-panel=receivables]')).to_be_hidden()
    page.locator('#list-documents [data-list-field=kind]').select_option('invoice')
    expect(page.locator('#list-documents tbody tr')).to_have_count(1)
    page.locator('#list-documents [data-archive]').click()
    expect(page.locator('#modal-content')).to_contain_text('INV/1')
    page.locator('#cancel-dialog').click()
    page.locator('[data-doc-tab=trash]').click()
    page.locator('#list-trash [data-list-field=q]').fill('archive')
    page.locator('#list-trash [data-restore]').click()
    expect(page.locator('#modal-content')).to_contain_text('PEN/4')
    page.locator('#cancel-dialog').click()
    page.locator('.nav-link[data-view=finance]').click()
    page.locator('[data-fin-quick=month]').click()
    expect(page.locator('#finance-filter [name=scope]')).to_have_value('month')
    page.locator('#finance-size').select_option('10')
    expect(page.locator('#finance-size')).to_have_value('10')
    page.wait_for_function("document.querySelector('#finance-size')?.value==='10'")
    assert any(p=='/api/finance/report' and q.get('scope')==['month'] and q.get('limit')==['10'] for p,q in requests),requests
    page.locator('.nav-link[data-view=reminders]').click()
    page.locator('#list-reminders [data-list-field=state]').select_option('pending')
    expect(page.locator('#list-reminders tbody tr')).to_have_count(1)
    expect(page.locator('#list-reminders tbody')).to_contain_text('WIB')
    expect(page.locator('#list-reminders tbody')).to_contain_text('Menunggu jadwal')
    # Mobile sidebar and filter controls remain reachable.
    page.set_viewport_size({'width':390,'height':844})
    page.locator('#menu-toggle').click()
    page.locator('.nav-link[data-view=jobs]').click()
    expect(page.locator('#list-jobs [data-list-field=q]')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2'),'mobile horizontal overflow'
    assert len(writes)==1,writes
    assert not errors,errors
    browser.close()
print('R12 CHROMIUM INTERACTION: PASS')
