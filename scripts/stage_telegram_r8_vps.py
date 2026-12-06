#!/usr/bin/env python3
"""Stage R8 from R7 and the document-cleanup dashboard, without production writes."""
import ast,hashlib,json,os,shutil,subprocess,tempfile
from pathlib import Path
BASE='55a221916803ac52d58fc8bd4d82ceed16d6de5b'
OLD='47a053ffb1933e2127ab12e9195c99f32d5a3b69'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')

def get(p,ref=BASE):return subprocess.check_output(['git','show',ref+':'+p])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def match(path,digest):
    return not path.is_symlink() and ((not path.exists()) if digest is None else (path.is_file() and sha(path)==digest))
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    edits=json.loads(get('scripts/r8_source_edits.json'))
    assert set(edits)=={'ai.py','brain.py','engine.py','business_bridge.py','bot.py'}
    required={str(AG/n) for n in (*edits,'reminder_manager.py')}
    baseline=None
    for p in sorted(Path('/root/tosbot-backups').glob('reminder-r7-*/manifest.json'),reverse=True):
        m=json.loads(p.read_text())
        if required==set(m) and all(match(Path(n),v['new_sha256']) for n,v in m.items()):
            baseline=m;break
    if baseline is None:raise SystemExit('R7 installed source is not verified. Complete R7 deployment first; no production files changed.')
    expected={str(AG/n):baseline[str(AG/n)]['new_sha256'] for n in edits}
    expected[str(AG/'invoice_payment.py')]=None
    for n in ('main.py','storage.py'):
        expected[str(DASH/n)]=hashlib.sha256(get('dashboard/app/'+n,OLD)).hexdigest()
    expected[str(DASH/'payment_drafts.py')]=None
    for dest,digest in expected.items():
        if not match(Path(dest),digest):raise SystemExit('Source drift; stop: '+dest)
    # Require the actual archive and R6/R5 files as well, though not modified.
    for n in ('receivables.py','document_archive.py','finance_reports.py','static/app.js'):
        if not match(DASH/n,hashlib.sha256(get('dashboard/app/'+n,OLD)).hexdigest()):
            raise SystemExit('Dashboard archive baseline mismatch: '+n)
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r8-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai';dash=stage/'dashboard'/'app'
    ignore=shutil.ignore_patterns('__pycache__','*.pyc')
    shutil.copytree(AG,agent,ignore=ignore);shutil.copytree(DASH,dash,ignore=ignore)
    shutil.copytree(DASH.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
    for n,replacements in edits.items():
        p=agent/n;s=p.read_text()
        for before,after in replacements:
            if s.count(before)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+before[:100])
            s=s.replace(before,after,1)
        p.write_text(s)
    (agent/'invoice_payment.py').write_bytes(get('src/tosbot_ai/invoice_payment.py'))
    for n in ('main.py','storage.py','payment_drafts.py'):(dash/n).write_bytes(get('dashboard/app/'+n))
    for root in (agent,dash):
        for p in root.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    at=stage/'agent-tests';at.mkdir()
    for n in ('test_receivables.py','test_finance_reports.py','test_finance_confirmation.py','test_business_bridge.py','test_daily_briefing.py','test_reminder_manager.py','test_invoice_payment.py'):
        (at/n).write_bytes(get('tests/'+n))
    dt=stage/'dashboard'/'tests';dt.mkdir()
    for n in ('test_app.py','test_receivables.py','test_finance_reports.py','test_daily_briefing.py','test_document_archive.py','test_telegram_payment.py'):
        (dt/n).write_bytes(get('dashboard/tests/'+n))
    (stage/'verify_production.py').write_bytes(get('scripts/verify_production.py'))
    # Test actual local Engine dispatch, not just mocked callback adapters.
    (at/'test_r8_installed_owner.py').write_text('''from unittest.mock import Mock
from tosbot_ai.config import Settings
from tosbot_ai.storage import Store
from tosbot_ai.engine import Engine
from tosbot_ai.bot import process_update
from tosbot_ai.business_bridge import BusinessBridge

def test_actual_engine_invoice_payment(tmp_path,monkeypatch):
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'test.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'documents'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    b=BusinessBridge(token='x'*48);tg=Mock()
    cb='pay:'+'a'*24+':0:invoice0'
    b.post=Mock(return_value={'text':'Pilih invoice','keyboard':[[{'text':'Invoice','callback_data':cb}]]})
    e.ai.understand=Mock(return_value={'action':'invoice_payment_prepare','data':{'q':'Example','amount':200000,'date':'2026-12-01'}})
    draft={'type':'invoice','customer':'Unrelated','items':[]}
    db.save_draft(s.owner_id,draft)
    try:
        text='Catat pembayaran invoice PT Example 200 ribu tanggal 1 Desember 2026'
        update={'message':{'chat':{'id':55,'type':'private'},'from':{'id':55},'message_id':1,'text':text}}
        process_update(update,tg,e,s,business_bridge=b)
        b.post.assert_called_once()
        assert b.post.call_args.args[1]['amount']==200000
        assert tg.say.call_args.kwargs['reply_markup']['inline_keyboard'][0][0]['callback_data']==cb
        assert db.get_draft(s.owner_id)==draft
        assert db.db.execute('SELECT COUNT(*) FROM finance').fetchone()[0]==0
    finally:db.db.close()
''')
    m={}
    for dest,digest in expected.items():
        p=Path(dest);src=agent/p.relative_to(AG) if p.is_relative_to(AG) else dash/p.relative_to(DASH)
        m[dest]={'staged':str(src),'old_sha256':digest,'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    Path('/root/tosbot-r8-stage-path.txt').write_text(str(stage)+'\n')
    print('R8 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
