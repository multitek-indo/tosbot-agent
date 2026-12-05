#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
STAGE="$(cat /root/tosbot-r3-stage-path.txt)"
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
echo '=== R3 STAGED REGRESSION ==='
PYTHONPATH="$STAGE/agent" "$PY" -m pytest -q "$STAGE/agent-tests"
# test_app uses a disposable database and test PDF assets; its sync test
# depends on scripts not copied to stage. Run only the focused R3/R1 suite.
PYTHONPATH="$STAGE/dashboard" "$PY" -m pytest -q "$STAGE/dashboard/tests/test_receivables.py" "$STAGE/dashboard/tests/test_finance_reports.py"
if command -v node >/dev/null; then node --check "$STAGE/dashboard/app/static/app.js"; fi
PYTHONPATH="$STAGE/agent" /opt/tosbot-ai/venv/bin/python /root/test_business_hotfix_stage.py
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/business-r3-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export STAGE BACKUP
python3 - <<'PY'
import os,json,hashlib,shutil
from pathlib import Path
s=Path(os.environ['STAGE']);b=Path(os.environ['BACKUP'])
m=json.loads((s/'manifest.json').read_text())
ag=Path('/opt/tosbot-ai/src/tosbot_ai');dash=Path('/opt/tosbot-dashboard/app')
expected={str(ag/n) for n in ('ai.py','brain.py','engine.py','business_bridge.py','bot.py')}|{str(dash/n) for n in ('main.py','storage.py','static/app.js','finance_reports.py','receivables.py')}
assert set(m)==expected
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    target=s/'agent'/'tosbot_ai'/p.relative_to(ag) if p.is_relative_to(ag) else s/'dashboard'/'app'/p.relative_to(dash)
    assert src==target and not src.is_symlink()
    assert hashlib.sha256(src.read_bytes()).hexdigest()==v['new_sha256']
    if v['old_sha256'] is None:
        assert not p.exists() and not p.is_symlink()
    else:
        assert not p.is_symlink() and hashlib.sha256(p.read_bytes()).hexdigest()==v['old_sha256']
        out=b/'code'/dest.lstrip('/')
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,out)
shutil.copy2(s/'manifest.json',b/'manifest.json')
print('SOURCE BACKUP: PASS')
PY
rollback() {
    local rc=$?
    trap - ERR
    echo '=== R3 startup failure: checking rollback compatibility ==='
    systemctl stop tosbot-ai tosbot-dashboard || true
    if python3 - <<'PY'
import sqlite3
from pathlib import Path
p=Path('/var/lib/tosbot-dashboard/dashboard.sqlite3')
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as c:
    for t in ('invoice_accounts','invoice_payments','finance_voids','offer_conversions'):
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone():
            if c.execute('SELECT 1 FROM '+t+' LIMIT 1').fetchone():raise SystemExit(1)
PY
    then
        python3 - <<'PY'
import os,json,shutil
from pathlib import Path
b=Path(os.environ['BACKUP'])
for dest,v in json.loads((b/'manifest.json').read_text()).items():
    p=Path(dest)
    if v['old_sha256'] is None:p.unlink(missing_ok=True)
    else:shutil.copy2(b/'code'/dest.lstrip('/'),p)
PY
        systemctl start tosbot-dashboard tosbot-ai || true
        echo "Source rollback complete: $BACKUP"
    else
        echo "R3 data exists or cannot be checked. Refusing downgrade; services stopped. Backup: $BACKUP"
        echo 'Recover by fixing forward; do not overwrite the live DB.'
    fi
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai tosbot-dashboard
python3 - <<'PY'
import os,sqlite3
from pathlib import Path
b=Path(os.environ['BACKUP']);p=Path('/var/lib/tosbot-dashboard/dashboard.sqlite3')
assert p.is_file()
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as src:
    with sqlite3.connect(b/'dashboard.sqlite3') as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
print('DATABASE BACKUP: PASS')
PY
python3 - <<'PY'
import os,json,shutil,hashlib
from pathlib import Path
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
for dest,v in m.items():
    p=Path(dest)
    shutil.copyfile(v['staged'],p)
    if v['old_sha256'] is None:os.chown(p,0,0);p.chmod(0o644)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==v['new_sha256']
    print('INSTALLED',dest)
PY
/opt/tosbot-ai/venv/bin/python -m compileall -q /opt/tosbot-ai/src
/opt/tosbot-dashboard/venv/bin/python -m compileall -q /opt/tosbot-dashboard/app
systemctl start tosbot-dashboard
sleep 3
systemctl is-active --quiet tosbot-dashboard
curl -fsS --retry 5 --retry-connrefused http://127.0.0.1:8765/healthz
echo
python3 - <<'PY'
import sqlite3
with sqlite3.connect('file:/var/lib/tosbot-dashboard/dashboard.sqlite3?mode=ro',uri=True) as c:
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'invoice_accounts','invoice_payments','finance_voids','offer_conversions'}<=tables
print('R3 ADDITIVE SCHEMA: PASS')
PY
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
trap - ERR
echo "R3 DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer tosbot-knowledge-sync.timer tosbot-semantic-index.timer
