#!/usr/bin/env bash
# R9.2: stage against the verified R9.1 AI and R8 engine, never reinstall production.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
BASE=15f69df27355f9cd946999a8e61db71646457350
STAGE="$(mktemp -d /root/tosbot-r92-stage-XXXXXX)"
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
export BASE STAGE
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
base=os.environ['BASE'];stage=Path(os.environ['STAGE'])
root=Path('/opt/tosbot-ai/src/tosbot_ai')
r91=json.loads(Path('/root/tosbot-backups/provider-r9-20261206-003256-qU1aNj/manifest.json').read_text())
r8=json.loads(Path('/root/tosbot-backups/telegram-r8-20261206-001959-kRGbtO/manifest.json').read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
expected={str(root/'ai.py'):r91[str(root/'ai.py')]['new_sha256'],
          str(root/'engine.py'):r8[str(root/'engine.py')]['new_sha256']}
assert expected[str(root/'ai.py')]=='28dc11ddcfbf96c7ea516c83e280ad4557bcd4ae09ea7386cb00d6f47866c246','R9.1 manifest does not match measured AI'
for dest,digest in expected.items():
    p=Path(dest)
    if p.is_symlink() or not p.is_file() or sha(p)!=digest:raise SystemExit('Source drift; stop: '+dest)
def get(path):return subprocess.check_output(['git','show',base+':'+path])
agent=stage/'agent'/'tosbot_ai'
shutil.copytree(root,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
edits=json.loads(get('scripts/r92_source_edits.json'))
assert set(edits)=={'ai.py','engine.py'}
m={}
for n,replacements in edits.items():
    out=agent/n;s=out.read_text()
    for before,after in replacements:
        if s.count(before)!=1:raise RuntimeError('Unexpected source anchor in '+n+': '+before[:80])
        s=s.replace(before,after,1)
    out.write_text(s);ast.parse(out.read_bytes())
    dest=str(root/n)
    m[dest]={'staged':str(out),'old_sha256':expected[dest],'new_sha256':sha(out)}
    print('STAGED',dest)
(stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
tests=stage/'tests';tests.mkdir()
for n in ('test_action_evidence_r9.py','test_ai_r9.py','test_invoice_payment.py','test_reminder_manager.py','test_daily_briefing.py','test_finance_confirmation.py','test_finance_reports.py','test_receivables.py','test_business_bridge.py'):
    (tests/n).write_bytes(get('tests/'+n))
print('SOURCE HASH AND SYNTAX: PASS')
PY
echo '=== R9.2 STAGED REGRESSION ==='
PYTHONPATH="$STAGE/agent" "$PY" -m pytest -q "$STAGE/tests"
PYTHONPATH="$STAGE/agent" /opt/tosbot-ai/venv/bin/python /root/test_business_hotfix_stage.py
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/action-evidence-r92-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
root=Path('/opt/tosbot-ai/src/tosbot_ai')
s=Path(os.environ['STAGE']);b=Path(os.environ['BACKUP'])
m=json.loads((s/'manifest.json').read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert set(m)=={str(root/'ai.py'),str(root/'engine.py')}
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    assert src==s/'agent'/'tosbot_ai'/p.name
    assert not p.is_symlink() and not src.is_symlink()
    assert sha(p)==v['old_sha256'] and sha(src)==v['new_sha256']
    shutil.copy2(p,b/p.name)
shutil.copy2(s/'manifest.json',b/'manifest.json')
print('SOURCE BACKUP: PASS')
PY
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-ai || true
    cp -a "$BACKUP/ai.py" "$BACKUP/engine.py" /opt/tosbot-ai/src/tosbot_ai/
    systemctl start tosbot-ai || true
    echo "R9.2 source restored: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    assert not p.is_symlink() and not src.is_symlink()
    assert sha(p)==v['old_sha256'] and sha(src)==v['new_sha256']
    shutil.copyfile(src,p)
    assert sha(p)==v['new_sha256']
    print('INSTALLED',dest)
PY
/opt/tosbot-ai/venv/bin/python -m compileall -q /opt/tosbot-ai/src/tosbot_ai/ai.py /opt/tosbot-ai/src/tosbot_ai/engine.py
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
trap - ERR
echo "R9.2 ACTION EVIDENCE DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer tosbot-knowledge-sync.timer tosbot-semantic-index.timer
