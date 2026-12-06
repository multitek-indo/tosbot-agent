#!/usr/bin/env bash
# Deploy reversible document archive on R6 dashboard; independent of R7 agent.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
BASE=d459ab77f42fada0d50eecb0c75715c4c3e7b10b
OLD=63b7e44b37bb9df097865924f281282fc0545020
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
STAGE="$(mktemp -d /root/tosbot-doc-archive-stage-XXXXXX)"
export BASE OLD STAGE
echo '=== DOCUMENT ARCHIVE STAGE ==='
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
base=os.environ['BASE'];stage=Path(os.environ['STAGE'])
root=Path('/opt/tosbot-dashboard/app')
old=os.environ['OLD']
expected={str(root/n):hashlib.sha256(subprocess.check_output(['git','show',old+':dashboard/app/'+n])).hexdigest() for n in ('main.py','static/app.js','storage.py','receivables.py')}
expected[str(root/'document_archive.py')]=None
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for dest,digest in expected.items():
    p=Path(dest)
    if p.is_symlink() or (digest is None and p.exists()) or (digest is not None and (not p.is_file() or sha(p)!=digest)):
        raise SystemExit('Source drift; stop: '+dest)
ignore=shutil.ignore_patterns('__pycache__','*.pyc')
shutil.copytree(root,stage/'dashboard'/'app',ignore=ignore)
shutil.copytree(root.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
def get(path):return subprocess.check_output(['git','show',base+':'+path])
m={}
for dest,digest in expected.items():
    rel=Path(dest).relative_to(root)
    p=stage/'dashboard'/'app'/rel
    p.write_bytes(get('dashboard/app/'+str(rel)))
    if p.suffix=='.py':ast.parse(p.read_bytes())
    m[dest]={'staged':str(p),'old_sha256':digest,'new_sha256':sha(p)}
    print('STAGED',dest)
tests=stage/'dashboard'/'tests';tests.mkdir()
for n in ('test_app.py','test_receivables.py','test_finance_reports.py','test_daily_briefing.py','test_document_archive.py'):
    (tests/n).write_bytes(get('dashboard/tests/'+n))
(stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
(stage/'verify_production.py').write_bytes(get('scripts/verify_production.py'))
print('SOURCE HASH AND SYNTAX: PASS')
PY
echo '=== DOCUMENT ARCHIVE REGRESSION ==='
PYTHONPATH="$STAGE/dashboard" "$PY" -m pytest -q "$STAGE/dashboard/tests/test_receivables.py" "$STAGE/dashboard/tests/test_finance_reports.py" "$STAGE/dashboard/tests/test_daily_briefing.py" "$STAGE/dashboard/tests/test_document_archive.py"
if command -v node >/dev/null; then node --check "$STAGE/dashboard/app/static/app.js"; fi
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/document-archive-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
python3 - <<'PY'
import os,json,hashlib,shutil,sqlite3,subprocess
from pathlib import Path
from contextlib import closing
s=Path(os.environ['STAGE']);b=Path(os.environ['BACKUP'])
m=json.loads((s/'manifest.json').read_text())
root=Path('/opt/tosbot-dashboard/app')
assert set(m)=={str(root/n) for n in ('main.py','static/app.js','storage.py','receivables.py','document_archive.py')}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    assert src==s/'dashboard'/'app'/p.relative_to(root) and not src.is_symlink() and sha(src)==v['new_sha256']
    if v['old_sha256'] is None:assert not p.exists() and not p.is_symlink()
    else:
        assert not p.is_symlink() and sha(p)==v['old_sha256']
        out=b/'code'/dest.lstrip('/')
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,out)
shutil.copy2(s/'manifest.json',b/'manifest.json')
def env(service):
    pid=int(subprocess.check_output(['systemctl','show',service,'--property=MainPID','--value']))
    assert pid>0
    return dict(os.fsdecode(x).split('=',1) for x in Path('/proc',str(pid),'environ').read_bytes().split(b'\0') if b'=' in x)
de=env('tosbot-dashboard');ae=env('tosbot-ai')
paths=[(Path(de.get('DASHBOARD_DATA_DIR','/var/lib/tosbot-dashboard'))/'dashboard.sqlite3','dashboard.sqlite3'),(Path(ae.get('TOSBOT_DB_PATH','/var/lib/tosbot-ai/tosbot.sqlite3')),'tosbot.sqlite3')]
for path,name in paths:
    assert path.is_absolute() and path.is_file()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(b/name)) as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
print('SOURCE AND DATABASE BACKUPS: PASS')
PY
rollback() {
    local rc=$?
    trap - ERR
    echo '=== DOCUMENT ARCHIVE startup failed; restoring dashboard source ==='
    systemctl stop tosbot-dashboard || true
    if python3 - <<'PY'
import sqlite3
from pathlib import Path
p=Path('/var/lib/tosbot-dashboard/dashboard.sqlite3')
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as c:
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_archive_events'").fetchone():
        if c.execute('SELECT 1 FROM document_archive_events LIMIT 1').fetchone():raise SystemExit(1)
PY
    then
        cp -a "$BACKUP/code/opt/." /opt/
        rm -f /opt/tosbot-dashboard/app/document_archive.py
        systemctl start tosbot-dashboard || true
    else
        echo "Archive activity exists or could not be checked. Refusing downgrade; fix forward. Backup: $BACKUP"
    fi
    echo "Rollback backup: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-dashboard
python3 - <<'PY'
import os,json,shutil,hashlib
from pathlib import Path
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
for dest,v in m.items():
    p=Path(dest)
    if v['old_sha256'] is None:
        assert not p.exists() and not p.is_symlink()
    else:
        assert hashlib.sha256(p.read_bytes()).hexdigest()==v['old_sha256']
    shutil.copyfile(v['staged'],p)
    if v['old_sha256'] is None:os.chown(p,0,0);p.chmod(0o644)
    assert hashlib.sha256(p.read_bytes()).hexdigest()==v['new_sha256']
    print('INSTALLED',dest)
PY
/opt/tosbot-dashboard/venv/bin/python -m compileall -q /opt/tosbot-dashboard/app
systemctl start tosbot-dashboard
sleep 3
systemctl is-active --quiet tosbot-dashboard
curl -fsS --retry 5 --retry-connrefused http://127.0.0.1:8765/healthz
echo
python3 - <<'PY'
import sqlite3
with sqlite3.connect('file:/var/lib/tosbot-dashboard/dashboard.sqlite3?mode=ro',uri=True) as c:
    names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {'document_archive','document_archive_events'}<=names
print('ARCHIVE SCHEMA: PASS')
PY
trap - ERR
echo "DOCUMENT ARCHIVE DEPLOYED — BACKUP: $BACKUP"
# An acceptance failure is a diagnostic result, not permission to overwrite
# live business data or automatically downgrade after successful startup.
python3 "$STAGE/verify_production.py" --backup "$BACKUP"
