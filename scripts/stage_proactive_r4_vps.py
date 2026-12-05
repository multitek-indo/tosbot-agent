#!/usr/bin/env python3
"""Stage R4 from the verified R3 deployment, without modifying production."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE='bb945ca238e2697beab7bfc9b1677e560441c98b'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')
R3=Path('/root/tosbot-backups/business-r3-20261205-233226-BLzfgb/manifest.json')

def get(p):return subprocess.check_output(['git','show',BASE+':'+p])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    previous=json.loads(R3.read_text())
    edits=json.loads(get('scripts/r4_source_edits.json'))
    assert set(edits)=={'ai.py','brain.py','engine.py','business_bridge.py','bot.py'}
    expected={str(AG/n):previous[str(AG/n)]['new_sha256'] for n in edits}
    expected.update({str(DASH/n):previous[str(DASH/n)]['new_sha256'] for n in ('main.py','receivables.py')})
    expected[str(AG/'daily_briefing.py')]=None
    for dest,digest in expected.items():
        p=Path(dest)
        if p.is_symlink() or (digest is None and p.exists()) or (digest is not None and (not p.is_file() or sha(p)!=digest)):
            raise SystemExit('Source drift; stop without modifying production: '+dest)
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r4-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai';dash=stage/'dashboard'/'app'
    ignore=shutil.ignore_patterns('__pycache__','*.pyc')
    shutil.copytree(AG,agent,ignore=ignore)
    shutil.copytree(DASH,dash,ignore=ignore)
    shutil.copytree(DASH.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
    for n,replacements in edits.items():
        s=(agent/n).read_text()
        for old,new in replacements:
            if n=='bot.py' and old=='    try:\n        from .intelligence import route as intelligence_route':
                # Installed RC5D uses a separate earlier intelligence dispatch.
                # New feature must still be limited to the exact private owner.
                if old not in s:
                    old='    try:\n        term_reply = terminal.handle(text) if terminal is not None else None'
                    new=('    try:\n'
                         '        if isinstance(engine,Engine) and is_schedule_control(text) and chat_id==s.owner_id==user_id and not user.get("is_bot") and not msg.get("sender_chat"):\n'
                         '            result=briefing_control(engine.db,chat_id,text)\n'
                         '            if result is not None:\n'
                         '                tg.say(chat_id,result);return\n'
                         '        term_reply = terminal.handle(text) if terminal is not None else None')
            if s.count(old)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+old[:100])
            s=s.replace(old,new,1)
        (agent/n).write_text(s)
    (agent/'daily_briefing.py').write_bytes(get('src/tosbot_ai/daily_briefing.py'))
    for n in ('main.py','receivables.py'):
        (dash/n).write_bytes(get('dashboard/app/'+n))
    for root in (agent,dash):
        for p in root.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    dt=stage/'dashboard'/'tests';dt.mkdir()
    for n in ('test_app.py','test_receivables.py','test_finance_reports.py','test_daily_briefing.py'):
        (dt/n).write_bytes(get('dashboard/tests/'+n))
    at=stage/'agent-tests';at.mkdir()
    for n in ('test_receivables.py','test_finance_reports.py','test_finance_confirmation.py','test_business_bridge.py','test_daily_briefing.py'):
        (at/n).write_bytes(get('tests/'+n))
    # Reuse the actual-engine regression from the successful R3 stage, but
    # do not require that old temporary directory for new installations.
    (at/'test_r4_owner_flow.py').write_text('''from unittest.mock import Mock
from datetime import datetime
from tosbot_ai.config import Settings
from tosbot_ai.storage import Store
from tosbot_ai.engine import Engine
from tosbot_ai.bot import process_update
from tosbot_ai.business_bridge import BusinessBridge

def test_owner_briefing_flow(tmp_path,monkeypatch):
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'db.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'documents'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    b=BusinessBridge(token='x'*48);tg=Mock()
    snap={'available':False,'age_seconds':None}
    b.get=Mock(return_value={'date':datetime.now(s.tz).date().isoformat(),
        'jobs':{'active':0,'today_count':0,'late_count':0,'unscheduled':0,'invalid_dates':0,'today':[],'late':[]},
        'cash':{'today':{'income':0,'expense':0},'month':{'income':100000,'expense':0},'snapshot':snap},
        'receivables':{'outstanding':200000,'due_today':0,'overdue':0,'unknown_matching_query':1,'review_count':0,'missing_tracked_count':0,'snapshot':snap}})
    def send(text,actor=55):
        msg={'chat':{'id':55,'type':'private'},'from':{'id':actor},'message_id':1,'text':text}
        process_update({'message':msg},tg,e,s,business_bridge=b)
    try:
        send('agenda hari ini')
        b.get.assert_called_once_with('briefing')
        assert 'Rp200.000' in tg.say.call_args.args[1]
        send('aktifkan ringkasan harian jam 07:00',actor=99)
        assert db.get_kv('daily_briefing_v1:55',None) is None
        send('aktifkan ringkasan harian jam 07:00')
        assert db.get_kv('daily_briefing_v1:55')['enabled'] is True
        send('nonaktifkan ringkasan harian')
        assert db.get_kv('daily_briefing_v1:55')['enabled'] is False
    finally:db.db.close()
''')
    m={}
    for dest,digest in expected.items():
        p=Path(dest);src=agent/p.relative_to(AG) if p.is_relative_to(AG) else dash/p.relative_to(DASH)
        m[dest]={'staged':str(src),'old_sha256':digest,'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    Path('/root/tosbot-r4-stage-path.txt').write_text(str(stage)+'\n')
    print('R4 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
