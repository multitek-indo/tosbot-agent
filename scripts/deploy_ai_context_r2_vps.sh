#!/usr/bin/env bash
# Deploy only after stage tests have passed. Preserve unrelated RC5D and trusted group configuration.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
STAGE="$(cat /root/tosbot-r2-stage-path.txt)"
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
echo '=== R2 STAGED REGRESSION ==='
PYTHONPATH="$STAGE/agent" "$PY" -m pytest -q "$STAGE/test_finance_confirmation.py"
PYTHONPATH="$STAGE/agent" /opt/tosbot-ai/venv/bin/python /root/test_business_hotfix_stage.py
echo '=== R2 SOURCE BACKUP ==='
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/ai-r2-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export STAGE BACKUP
python3 - <<'PY'
import os,json,hashlib,shutil,subprocess
from pathlib import Path
stage=Path(os.environ['STAGE']);backup=Path(os.environ['BACKUP'])
m=json.loads((stage/'manifest.json').read_text())
names={'engine.py','brain.py','ai.py','business_bridge.py','finance_reports.py','finance_confirmation.py','bot.py'}
root=Path('/opt/tosbot-ai/src/tosbot_ai')
assert set(m)=={str(root/n) for n in names}
for dest,v in m.items():
    p=Path(dest); src=Path(v['staged'])
    assert src==stage/'agent'/'tosbot_ai'/p.name and not src.is_symlink()
    assert hashlib.sha256(src.read_bytes()).hexdigest()==v['new_sha256']
    if v['old_sha256'] is None:
        assert not p.exists() and not p.is_symlink()
    else:
        assert not p.is_symlink() and hashlib.sha256(p.read_bytes()).hexdigest()==v['old_sha256']
        shutil.copy2(p,backup/p.name)
shutil.copy2(stage/'manifest.json',backup/'manifest.json')
pid=int(subprocess.check_output(['systemctl','show','tosbot-ai','--property=MainPID','--value']))
assert pid>0
env=dict(x.split(b'=',1) for x in Path('/proc',str(pid),'environ').read_bytes().split(b'\0') if b'=' in x)
db=Path(os.fsdecode(env.get(b'TOSBOT_DB_PATH',b'/var/lib/tosbot-ai/tosbot.sqlite3')))
assert db.is_absolute() and db.is_file()
(backup/'db-path.txt').write_text(str(db)+'\n')
print('SOURCE BACKUP: PASS')
PY
rollback() {
    local rc=$?
    trap - ERR
    echo '=== R2 FAILED — RESTORING SOURCE ==='
    systemctl stop tosbot-ai || true
    python3 - <<'PY'
import os,json,shutil
from pathlib import Path
b=Path(os.environ['BACKUP'])
for dest,v in json.loads((b/'manifest.json').read_text()).items():
    p=Path(dest)
    if v['old_sha256'] is None:p.unlink(missing_ok=True)
    else:shutil.copy2(b/p.name,p)
PY
    systemctl start tosbot-ai || true
    echo "Rollback backup: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai
echo '=== R2 DATABASE BACKUP ==='
python3 - <<'PY'
import sqlite3,os
from pathlib import Path
b=Path(os.environ['BACKUP']);db=Path((b/'db-path.txt').read_text().strip())
with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as src:
    with sqlite3.connect(b/'tosbot.sqlite3') as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
print('DATABASE BACKUP: PASS')
PY
python3 - <<'PY'
import json,os,shutil,hashlib
from pathlib import Path
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
for dest,v in m.items():
    p=Path(dest)
    if v['old_sha256'] is None:
        shutil.copyfile(v['staged'],p);os.chown(p,0,0);p.chmod(0o644)
    else:
        shutil.copyfile(v['staged'],p)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==v['new_sha256']
    print('INSTALLED',p.name)
PY
/opt/tosbot-ai/venv/bin/python -m compileall -q /opt/tosbot-ai/src
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
curl -fsS http://127.0.0.1:8765/healthz
echo
trap - ERR
echo "R2 DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer tosbot-knowledge-sync.timer tosbot-semantic-index.timer
