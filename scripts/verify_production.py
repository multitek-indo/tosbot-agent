#!/usr/bin/env python3
"""Read-only production acceptance. Never print business records or secrets."""
from __future__ import annotations
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from contextlib import closing

TZ=ZoneInfo('Asia/Jakarta')


def env_for(service):
    pid=int(subprocess.check_output(['systemctl','show',service,'--property=MainPID','--value']))
    if pid<=0:raise RuntimeError('service inactive')
    return dict(os.fsdecode(x).split('=',1) for x in Path('/proc',str(pid),'environ').read_bytes().split(b'\0') if b'=' in x)


def get(token,path,pdf=False):
    with closing(http.client.HTTPConnection('127.0.0.1',8765,timeout=60 if pdf else 15)) as con:
        con.request('GET',path,headers={'X-Tosbot-Bridge-Key':token})
        r=con.getresponse()
        if r.status!=200:raise RuntimeError(f'HTTP {r.status}')
        data=r.read(20*1024*1024+1)
        if len(data)>20*1024*1024:raise RuntimeError('response too large')
        if pdf:
            if r.getheader('Content-Type','').split(';')[0]!='application/pdf' or not data.startswith(b'%PDF-'):
                raise RuntimeError('invalid PDF')
            return len(data)
        return json.loads(data)


def ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=5)


def finance_sum(con,table,lower,upper,local=False):
    where="ts>=? AND ts<? AND kind IN ('income','expense')"
    if local:where+=' AND id NOT IN (SELECT finance_id FROM finance_voids)'
    vals=dict(con.execute(f'SELECT kind,COALESCE(SUM(amount),0) FROM {table} WHERE '+where+' GROUP BY kind',(lower,upper)))
    count=con.execute(f'SELECT COUNT(*) FROM {table} WHERE '+where,(lower,upper)).fetchone()[0]
    return (vals.get('income',0),vals.get('expense',0),count)


def count_documents(con,table,source,archive):
    rows=[r for r in con.execute('SELECT id,number,kind,created_at FROM '+table) if (source,*r) not in archive]
    return len(rows),sum(r[2]=='invoice' for r in rows),sum(r[2]=='offer' for r in rows)


def read_direct(root,day):
    first=day.replace(day=1);after=date(first.year+(first.month==12),first.month%12+1,1)
    epoch=lambda d:int(datetime(d.year,d.month,d.day,tzinfo=TZ).timestamp())
    lo,hi=epoch(first),epoch(after)
    today,tm=epoch(day),epoch(day+timedelta(days=1))
    with closing(ro(root/'dashboard.sqlite3')) as c:
        c.execute('BEGIN')
        own=finance_sum(c,'finances',lo,hi,True)
        daily=finance_sum(c,'finances',today,tm,True)
        archive=set(c.execute('SELECT source,doc_id,number,kind,document_created_at FROM document_archive'))
        docs=count_documents(c,'web_documents','dashboard',archive)
        jobs=c.execute("SELECT COUNT(*),COALESCE(SUM(status NOT IN ('selesai','dibatalkan')),0),COALESCE(SUM(status='selesai'),0) FROM jobs").fetchone()
        customers=c.execute('SELECT COUNT(*) FROM customers WHERE archived=0').fetchone()[0]
    snapshot=root/'import'/'tosbot_snapshot.sqlite3'
    if not snapshot.is_file():raise RuntimeError('snapshot missing')
    with closing(ro(snapshot)) as c:
        c.execute('BEGIN')
        imported=finance_sum(c,'finance',lo,hi)
        imported_daily=finance_sum(c,'finance',today,tm)
        remote_docs=count_documents(c,'documents','telegram',archive)
    combine=lambda a,b:tuple(x+y for x,y in zip(a,b))
    return {'month':combine(own,imported),'today':combine(daily,imported_daily),'docs':combine(docs,remote_docs),'jobs':jobs,'customers':customers}


def check_api(token,day):
    f=get(token,'/api/bridge/finance?scope='+day.strftime('%Y-%m')+'&limit=1')
    a=get(token,'/api/bridge/receivables?limit=1')
    b=get(token,'/api/bridge/briefing')
    d=get(token,'/api/bridge/documents')
    j=get(token,'/api/bridge/summary')
    return f,a,b,d,j


def compare(direct,api,day):
    f,a,b,d,j=api
    assert (f['income'],f['expense'],f['count'])==direct['month'],'monthly finance mismatch'
    assert f['difference']==f['income']-f['expense'],'finance difference mismatch'
    assert (d['count'],d['invoices'],d['offers'])==direct['docs'],'document count mismatch'
    assert (j['jobs'],j['active_jobs'],j['completed_jobs'])==direct['jobs'],'job count mismatch'
    assert j['customers']==direct['customers'],'customer count mismatch'
    assert b['date']==day.isoformat(),'briefing date mismatch'
    assert tuple(b['cash']['today'][k] for k in ('income','expense'))==direct['today'][:2],'daily cash mismatch'
    assert tuple(b['cash']['month'][k] for k in ('income','expense'))==direct['month'][:2],'monthly briefing mismatch'
    assert b['jobs']['active']==j['active_jobs'],'briefing jobs mismatch'
    for k in ('outstanding','overdue','due_today','unknown_matching_query','review_count','missing_tracked_count'):
        assert b['receivables'][k]==a[k],'briefing receivable mismatch'
    assert 0<=a['overdue']<=a['outstanding'] and 0<=a['due_today']<=a['outstanding'],'receivable bounds'
    return a,f


def verify_backup(path):
    # Restore only into an isolated temporary file. Never write production DB.
    with tempfile.TemporaryDirectory(prefix='tosbot-restore-check-') as td:
        with closing(ro(path)) as src,closing(sqlite3.connect(Path(td)/'restored.sqlite3')) as dst:
            src.backup(dst)
            assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok','restored DB integrity'
            a=src.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
            b=dst.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
            assert a==b and a,'restored DB tables mismatch'
            # Count rows in key business tables without printing contents.
            for (table,) in a:
                if table not in {'finance','finances','documents','web_documents','jobs','customers','invoice_accounts','invoice_payments','reminders','document_archive','document_archive_events'}:continue
                assert src.execute('SELECT COUNT(*) FROM '+table).fetchone()==dst.execute('SELECT COUNT(*) FROM '+table).fetchone(),'restored DB row count mismatch'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--backup',type=Path,required=True,help='Existing backup directory containing dashboard.sqlite3 and tosbot.sqlite3')
    args=ap.parse_args()
    if os.geteuid()!=0:raise SystemExit('Run as root.')
    os.umask(0o077)
    for service in ('tosbot-ai','tosbot-dashboard','tosbot-dashboard-sync.timer','tosbot-knowledge-sync.timer','tosbot-semantic-index.timer'):
        if subprocess.run(['systemctl','is-active','--quiet',service]).returncode:raise RuntimeError('inactive service: '+service)
        print('PASS',service)
    e=env_for('tosbot-ai');de=env_for('tosbot-dashboard')
    token=e.get('TOSBOT_DASHBOARD_BRIDGE_TOKEN','')
    if len(token)<32 or token!=de.get('DASHBOARD_BRIDGE_TOKEN'):raise RuntimeError('bridge configuration mismatch')
    root=Path(de.get('DASHBOARD_DATA_DIR','/var/lib/tosbot-dashboard'))
    assert get(token,'/healthz')['status']=='ok','dashboard health'
    print('PASS dashboard health and bridge configuration')
    day=datetime.now(TZ).date()
    # Live snapshots can change mid-test; only compare stable aggregate reads.
    result=None
    for _ in range(3):
        before=read_direct(root,day)
        api=check_api(token,day)
        after=read_direct(root,day)
        if before!=after or datetime.now(TZ).date()!=day:continue
        try:result=compare(after,api,day);break
        except AssertionError:
            # Retry once with a stable new reading; mismatch is never suppressed.
            last=sys.exc_info()[1]
    if result is None:raise RuntimeError('live data changed or aggregate mismatch; rerun during quiet period')
    a,f=result
    print('PASS finance, dashboard/Telegram bridge, documents, jobs and briefing totals')
    n=get(token,'/api/bridge/finance/pdf?scope='+day.strftime('%Y-%m'),pdf=True)
    print('PASS PDF response (bytes:',n,')')
    s=f['snapshot']
    warnings=0
    if not s['available'] or s['age_seconds']>300:
        warnings+=1;print('WARN Telegram snapshot missing or older than 5 minutes')
    if a['unknown_matching_query']:
        warnings+=1;print('WARN invoices not verified:',a['unknown_matching_query'])
    if a['review_count'] or a['missing_tracked_count']:
        warnings+=1;print('WARN invoice sources need review:',a['review_count']+a['missing_tracked_count'])
    for name in ('dashboard.sqlite3','tosbot.sqlite3'):
        verify_backup(args.backup/name);print('PASS isolated restore check:',name)
    print('R5 READ-ONLY ACCEPTANCE COMPLETE; warnings:',warnings)
    print('No production rows changed. Real Telegram UI, LLM and fresh VPS install not tested.')


if __name__=='__main__':
    try:main()
    except Exception as exc:
        # Avoid response bodies, connection strings and business data in output.
        print('R5 ACCEPTANCE FAILED:',type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
