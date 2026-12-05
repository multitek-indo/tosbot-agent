#!/usr/bin/env python3
"""Stage R3 against actual R2/R1 production source. Never modify live files."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE='bbdf52550769b5e76f9d21f423fd2fc7025c56c4'
OLD='20df0094f9e90f45ecbd8ef77a5ad2c85890a160'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')
R1=Path('/root/tosbot-backups/business-r1-20261205-181514-PWPZ57/manifest.json')
R2=Path('/root/tosbot-backups/ai-r2-20261205-182909-OiaP44/manifest.json')
def get(commit,p):return subprocess.check_output(['git','show',commit+':'+p])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    r1=json.loads(R1.read_text());r2=json.loads(R2.read_text())
    edits=json.loads(get(BASE,'scripts/r3_source_edits.json'))
    assert set(edits)=={'ai.py','brain.py','engine.py','business_bridge.py'}
    expected={str(AG/n):r2[str(AG/n)]['new_sha256'] for n in (*edits,'bot.py')}
    for n in ('main.py','storage.py','static/app.js'):
        expected[str(DASH/n)]=r1[str(DASH/n)]['new_sha256']
    expected[str(DASH/'finance_reports.py')]=hashlib.sha256(get(OLD,'dashboard/app/finance_reports.py')).hexdigest()
    expected[str(DASH/'receivables.py')]=None
    for dest,digest in expected.items():
        p=Path(dest)
        if p.is_symlink() or (digest is None and p.exists()) or (digest is not None and (not p.is_file() or sha(p)!=digest)):
            raise SystemExit('Source drift; stop without changing production: '+dest)
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r3-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai'
    dash=stage/'dashboard'/'app'
    ignore=shutil.ignore_patterns('__pycache__','*.pyc')
    shutil.copytree(AG,agent,ignore=ignore)
    shutil.copytree(DASH,dash,ignore=ignore)
    shutil.copytree(DASH.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
    for n,replacements in edits.items():
        s=(agent/n).read_text()
        for old,new in replacements:
            if s.count(old)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+old[:90])
            s=s.replace(old,new,1)
        (agent/n).write_text(s)
    # The original installed RC5D bot dispatches even non-Engine adapters
    # through Brain, which requires engine.s. Align with canonical bot.py
    # without replacing local intelligence routing or owner/group policies.
    bot=agent/'bot.py'
    s=bot.read_text()
    old='        if isinstance(engine,Engine):\n            engine.business_bridge=business_bridge\n        reply,doc=brain_dispatch(update,engine,text,s)'
    new='        if isinstance(engine,Engine):\n            engine.business_bridge=business_bridge\n            reply,doc=brain_dispatch(update,engine,text,s)\n        else:\n            reply,doc=engine.handle(text)'
    if s.count(old)!=1:raise RuntimeError('Unexpected installed bot dispatch anchor; stop.')
    bot.write_text(s.replace(old,new,1))
    for n in ('main.py','storage.py','static/app.js','finance_reports.py','receivables.py'):
        (dash/n).write_bytes(get(BASE,'dashboard/app/'+n))
    for root in (agent,dash):
        for p in root.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    tests=stage/'dashboard'/'tests';tests.mkdir()
    for n in ('test_app.py','test_receivables.py','test_finance_reports.py'):
        (tests/n).write_bytes(get(BASE,'dashboard/tests/'+n))
    at=stage/'agent-tests';at.mkdir()
    for n in ('test_receivables.py','test_finance_reports.py','test_finance_confirmation.py','test_business_bridge.py'):
        (at/n).write_bytes(get(BASE,'tests/'+n))
    (at/'test_installed_owner_dispatch.py').write_text('''from unittest.mock import Mock
from tosbot_ai.config import Settings
from tosbot_ai.storage import Store
from tosbot_ai.engine import Engine
from tosbot_ai.bot import process_update
from tosbot_ai.business_bridge import BusinessBridge

def test_real_engine_private_finance_and_receivables(tmp_path,monkeypatch):
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'db.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'documents'))
    s=Settings.load()
    db=Store(s.db_path)
    e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    b=BusinessBridge(token='x'*48)
    tg=Mock()
    def send(text,actor=55):
        msg={'chat':{'id':55,'type':'private'},'from':{'id':actor},'message_id':1,'text':text}
        process_update({'message':msg},tg,e,s,business_bridge=b)
    try:
        e.ai.understand=Mock(return_value={'action':'finance_report','data':{'period':'2026-11','kind':'expense','format':'pdf'}})
        b.finance_pdf=Mock(return_value=b'%PDF-1.4 synthetic')
        send('berikan PDF pengeluaran November 2026')
        e.ai.understand.assert_called_once()
        assert b.finance_pdf.call_args.args[0]['scope']=='2026-11'
        assert b.finance_pdf.call_args.args[0]['kind']=='expense'
        tg.file.assert_called_once()
        assert not tg.file.call_args.args[1].exists()
        e.ai.understand.reset_mock()
        e.ai.understand.return_value={'action':'receivables_report','data':{'q':'PT Example','status':'outstanding'}}
        b.get=Mock(return_value={'outstanding':600000,'paid':400000,'overdue':0,'count':1,'tracked_count':1,'untracked_count':0,'unknown_matching_query':0,'rows':[],'snapshot':{'available':True,'age_seconds':30}})
        send('Berapa piutang PT Example?')
        e.ai.understand.assert_called_once()
        b.get.assert_called_once_with('receivables',{'q':'PT Example','status':'outstanding','limit':15})
        assert 'Rp600.000' in tg.say.call_args.args[1]
        send('Berapa piutang PT Example?',actor=99)
        assert e.ai.understand.call_count==1
    finally:db.db.close()
''')
    m={}
    for dest,digest in expected.items():
        p=Path(dest)
        src=agent/p.relative_to(AG) if p.is_relative_to(AG) else dash/p.relative_to(DASH)
        m[dest]={'staged':str(src),'old_sha256':digest,'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    Path('/root/tosbot-r3-stage-path.txt').write_text(str(stage)+'\n')
    print('R3 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
