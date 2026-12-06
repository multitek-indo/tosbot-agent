import shutil
import sqlite3
import subprocess
from pathlib import Path
import pytest
from test_app import make_client,login
ROOT=Path(__file__).resolve().parents[1]

def test_all_reminders_no_silent_100_limit(tmp_path,monkeypatch):
    c=make_client(tmp_path,monkeypatch);login(c)
    d=tmp_path/'import';d.mkdir()
    with sqlite3.connect(d/'tosbot_snapshot.sqlite3') as con:
        con.execute('CREATE TABLE reminders(id INTEGER,owner INTEGER,title TEXT,due INTEGER,state TEXT,created_at INTEGER)')
        con.executemany('INSERT INTO reminders VALUES(?,?,?,?,?,?)',[(i,2,'Fixture '+str(i),2000000000+i,'pending',1000) for i in range(1,156)])
    r=c.get('/api/reminders');assert r.status_code==200
    assert len(r.json())==155 and r.json()[-1]['id']==1

def test_workspace_logic(tmp_path):
    if not shutil.which('node'):pytest.skip('Node unavailable')
    p=tmp_path/'workspace.cjs'
    p.write_text("""const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx={document:{addEventListener(){}},window:{addEventListener(){}},console};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx);
vm.runInContext(\`
const jobs=[
{id:1,customer:'PT Contoh',machine:'JUKI 1900',technician:'IMAM',status:'proses',scheduled_date:'2026-12-04',estimate:10},
{id:2,customer:'PT Contoh',machine:'Juki',technician:'imam',status:'selesai',scheduled_date:'2026-12-03',estimate:20},
{id:3,customer:'PT Lain',machine:'Jack',technician:'Afif',status:'baru',scheduled_date:'2026-12-06',estimate:30},
{id:4,customer:'PT Lain',machine:'Jack',technician:'',status:'baru',scheduled_date:'',estimate:40}
];
const spec=jobSpec(jobs,'2026-12-06'),s=getListState('testjob',spec);
function ids(r){return JSON.stringify(r.rows.map(x=>x.id))}
if(ids(selectListRows(jobs,{...s,q:'juki contoh',tech:'imam',schedule:'late'},spec))!=='[1]')throw Error('combined case-insensitive filters');
if(ids(selectListRows(jobs,{...s,schedule:'today'},spec))!=='[3]')throw Error('today');
if(ids(selectListRows(jobs,{...s,schedule:'none'},spec))!=='[4]')throw Error('unscheduled');
if(ids(selectListRows(jobs,{...s,sort:'schedule'},spec))!=='[2,1,3,4]')throw Error('date order');
if(ids(selectListRows(jobs,{...s,tech:'__none__'},spec))!=='[4]')throw Error('no technician');
if(ids(selectListRows(jobs,{...s,from:'2026-12-04',to:'2026-12-06',sort:'estimate'},spec))!=='[3,1]')throw Error('date range');
const large=Array.from({length:205},(_,i)=>({...jobs[0],id:i+1}));
const page=selectListRows(large,{...s,size:25,page:8},spec);
if(page.count!==205||page.rows.length!==5||page.rows[4].id!==1||page.pages!==9)throw Error('pagination full dataset');
if(selectListRows(jobs,{...s,page:99,q:'missing'},spec).page!==0)throw Error('empty clamp');
const docs=[{id:1,source:'telegram',kind:'offer',customer:'A',number:'PEN/1',total:2},{id:1,source:'dashboard',kind:'invoice',customer:'B',number:'INV/1',total:1}];
const ds=documentSpec(),d=getListState('testdoc',ds);
const result=selectListRows(docs,{...d,kind:'invoice'},ds);
if(result.count!==1||docKey(result.rows[0])!=='dashboard:1')throw Error('source identity');
const rem=[{id:1,title:'Test',due:2,state:'sent'},{id:2,title:'Test',due:1,state:'pending'}];
const rs=reminderSpec(rem),r=getListState('testr',rs);
if(ids(selectListRows(rem,{...r,state:'pending'},rs))!=='[2]')throw Error('reminder filter');
if(!reminderDate(1796504400).includes('WIB'))throw Error('timezone label');
if(!businessOverview({business:{offer_total:0,offer_count:0,outstanding:0,paid:0,overdue:0,tracked_count:0},snapshot:{available:true,age_seconds:0}}).includes('Piutang terverifikasi'))throw Error('overview regression');
\`,ctx);
""")
    r=subprocess.run(['node',str(p),str(ROOT/'app/static/app.js')],capture_output=True,text=True,timeout=15)
    assert r.returncode==0,r.stdout+r.stderr
