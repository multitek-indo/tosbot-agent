#!/usr/bin/env bash
# Deploy one AI file only, using the verified R8 installed manifest.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
BASE=970fc939969ae5dc134c60ab950807a40e37adb4
STAGE="$(mktemp -d /root/tosbot-r9-stage-XXXXXX)"
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
export BASE STAGE
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
base=os.environ['BASE'];stage=Path(os.environ['STAGE'])
root=Path('/opt/tosbot-ai/src/tosbot_ai')
p=root/'ai.py'
m=json.loads(Path('/root/tosbot-backups/telegram-r8-20261206-001959-kRGbtO/manifest.json').read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
expected='722f734f8589f98f0502f685b74bf21a12e1095028ba490ff5b1a3b50e46b66c'
assert not p.is_symlink() and sha(p)==expected==m[str(p)]['new_sha256'],'R8 source mismatch; stop'
def get(path):return subprocess.check_output(['git','show',base+':'+path])
agent=stage/'agent'/'tosbot_ai'
shutil.copytree(root,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
out=agent/'ai.py';s=out.read_text()
for before,after in json.loads(get('scripts/r9_source_edits.json')):
    if s.count(before)!=1:raise RuntimeError('Unexpected source anchor: '+before[:80])
    s=s.replace(before,after,1)
out.write_text(s);ast.parse(out.read_bytes())
(stage/'manifest.json').write_text(json.dumps({str(p):{'staged':str(out),'old_sha256':expected,'new_sha256':sha(out)}},indent=2)+'\n')
tests=stage/'tests';tests.mkdir()
for n in ('test_ai_r9.py','test_invoice_payment.py','test_reminder_manager.py','test_daily_briefing.py','test_finance_confirmation.py','test_finance_reports.py','test_receivables.py','test_business_bridge.py'):
    (tests/n).write_bytes(get('tests/'+n))
print('R9 STAGED:',out)
print('SOURCE HASH AND SYNTAX: PASS')
PY
PYTHONPATH="$STAGE/agent" "$PY" -m pytest -q "$STAGE/tests"
PYTHONPATH="$STAGE/agent" /opt/tosbot-ai/venv/bin/python /root/test_business_hotfix_stage.py
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/provider-r9-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
p=Path('/opt/tosbot-ai/src/tosbot_ai/ai.py')
s=Path(os.environ['STAGE']);b=Path(os.environ['BACKUP'])
m=json.loads((s/'manifest.json').read_text())
v=m[str(p)];src=Path(v['staged'])
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert set(m)=={str(p)} and src==s/'agent'/'tosbot_ai'/'ai.py'
assert not p.is_symlink() and not src.is_symlink()
assert sha(p)==v['old_sha256'] and sha(src)==v['new_sha256']
shutil.copy2(p,b/'ai.py')
shutil.copy2(s/'manifest.json',b/'manifest.json')
print('SOURCE BACKUP: PASS')
PY
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-ai || true
    cp -a "$BACKUP/ai.py" /opt/tosbot-ai/src/tosbot_ai/ai.py
    systemctl start tosbot-ai || true
    echo "R9 source restored: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
p=Path('/opt/tosbot-ai/src/tosbot_ai/ai.py')
v=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())[str(p)]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(p)==v['old_sha256'] and sha(Path(v['staged']))==v['new_sha256']
shutil.copyfile(v['staged'],p)
assert sha(p)==v['new_sha256']
print('INSTALLED',p)
PY
/opt/tosbot-ai/venv/bin/python -m compileall -q /opt/tosbot-ai/src/tosbot_ai/ai.py
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
trap - ERR
echo "R9 PROVIDER HOTFIX DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer tosbot-knowledge-sync.timer tosbot-semantic-index.timer
