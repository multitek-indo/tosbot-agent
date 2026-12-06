#!/usr/bin/env python3
"""CI smoke test for a blank, core-only systemd VM; not for production."""
import hashlib,http.client,json,os,sqlite3,subprocess,time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')
DATA=Path('/var/lib/tosbot-dashboard')

def check_source(source,dest):
    for p in source.rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:
            q=dest/p.relative_to(source)
            assert q.is_file() and hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256(q.read_bytes()).digest(),str(p.relative_to(source))

def request(path,token=None,status=200):
    con=http.client.HTTPConnection('127.0.0.1',8765,timeout=30)
    try:
        con.request('GET',path,headers={'X-Tosbot-Bridge-Key':token} if token else {})
        r=con.getresponse()
        body=r.read()
        assert r.status==status,(path,r.status)
        return body
    finally:con.close()

def main():
    assert os.geteuid()==0
    assert os.getenv('GITHUB_ACTIONS')=='true','CI VM only'
    check_source(ROOT/'src/tosbot_ai',AG)
    check_source(ROOT/'dashboard/app',DASH)
    for unit in ('tosbot-dashboard','tosbot-dashboard-sync.timer'):
        subprocess.run(['systemctl','is-active','--quiet',unit],check=True)
    assert subprocess.run(['systemctl','is-active','--quiet','tosbot-ai']).returncode!=0
    assert not Path('/opt/tosbot-semantic').exists()
    assert Path('/home/tosbot').is_dir()
    for unit in ('tosbot-ai.service','tosbot-dashboard.service','tosbot-dashboard-sync.service','tosbot-dashboard-sync.timer'):
        subprocess.run(['systemd-analyze','verify','/etc/systemd/system/'+unit],check=True)
    # Empty DB creation as the runtime user, no Telegram credentials or network.
    # Keep the SQLite connection open while syncing, as the running Agent
    # does. Closing the final WAL connection removes its WAL/SHM sidecars;
    # the read-only snapshot service cannot recreate them in its sandbox.
    # This fixture never contacts Telegram or providers.
    proc=subprocess.Popen(['runuser','-u','tosbot-ai','--','env','PYTHONPATH=/opt/tosbot-ai/src','/opt/tosbot-ai/venv/bin/python','-c',
        'from pathlib import Path; from tosbot_ai.storage import Store; from tosbot_ai import __version__; from tosbot_ai import bot,brain,reminder_manager,invoice_payment,ai,nextcloud_search; assert __version__=="1.14.0-rc.3"; s=Store(Path("/var/lib/tosbot-ai/tosbot.sqlite3")); print("READY",flush=True); import sys; sys.stdin.read(); s.db.close()'],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    try:
        assert proc.stdout.readline().strip()=='READY','Agent DB fixture startup failed'
        assert Path('/var/lib/tosbot-ai/tosbot.sqlite3-wal').is_file()
        assert Path('/var/lib/tosbot-ai/tosbot.sqlite3-shm').is_file()
        subprocess.run(['systemctl','start','tosbot-dashboard-sync.service'],check=True)
    finally:
        proc.stdin.close()
        try:proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill();proc.wait()
        proc.stdout.close()
    cfg=dict(x.split('=',1) for x in Path('/etc/tosbot-dashboard/dashboard.env').read_text().splitlines() if '=' in x and not x.startswith('#'))
    token=cfg['DASHBOARD_BRIDGE_TOKEN']
    assert len(token)>=32
    for i in range(30):
        try:
            health=json.loads(request('/healthz'));break
        except (OSError,AssertionError,http.client.HTTPException):
            if i==29:raise
            time.sleep(1)
    assert health['version']=='0.4.0-rc.3'
    request('/api/bridge/documents',status=401)
    assert json.loads(request('/api/bridge/documents',token))['count']==0
    assert json.loads(request('/api/bridge/receivables',token))['outstanding']==0
    assert json.loads(request('/api/bridge/briefing',token))['cash']['today']['income']==0
    period=datetime.now(ZoneInfo('Asia/Jakarta')).strftime('%Y-%m')
    assert request('/api/bridge/finance/pdf?scope='+period,token).startswith(b'%PDF-')
    with sqlite3.connect((DATA/'dashboard.sqlite3').as_uri()+'?mode=ro',uri=True) as c:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {'invoice_accounts','invoice_payments','finance_voids','document_archive','document_archive_events','telegram_payment_drafts'}<=tables
    print('FRESH CORE PASS: installed source, systemd units, imports, empty DB, sync, authenticated bridge, PDF, new schema.')
    print('NOT TESTED: Telegram polling, live providers, browser interaction, private WebDAV, ONNX full mode.')
if __name__=='__main__':main()
