#!/usr/bin/env bash
# R10.1 selective dashboard upgrade for the previously deployed R8 + archive baseline.
# Execute from the existing Git repository after fetching the signed-off release tag.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
BASE="$(git rev-parse 'refs/tags/v1.14.0-rc.2^{commit}')"
[[ "$(git show "$BASE:VERSION")" == '1.14.0-rc.2' ]]
PY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
test -x "$PY"
STAGE="$(mktemp -d /root/tosbot-overview-stage-XXXXXX)"
export BASE STAGE
echo '=== R10.1 STAGE ==='
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
root=Path('/opt/tosbot-dashboard/app');stage=Path(os.environ['STAGE']);base=os.environ['BASE']
refs={'main.py':'880fa6942239a6d00473cb9f080f316eddf3be3b',
      'static/app.js':'47a053ffb1933e2127ab12e9195c99f32d5a3b69'}
def get(ref,path):return subprocess.check_output(['git','show',ref+':'+path])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
expected={str(root/n):hashlib.sha256(get(ref,'dashboard/app/'+n)).hexdigest() for n,ref in refs.items()}
for dest,digest in expected.items():
    p=Path(dest)
    if p.is_symlink() or not p.is_file() or sha(p)!=digest:raise SystemExit('Source drift; stop: '+dest)
ignore=shutil.ignore_patterns('__pycache__','*.pyc')
shutil.copytree(root,stage/'dashboard'/'app',ignore=ignore)
shutil.copytree(root.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
edits=json.loads(get(base,'scripts/overview_r101_edits.json'))
assert set(edits)=={'dashboard/app/'+n for n in refs}
m={}
for n in refs:
    dest=str(root/n);p=stage/'dashboard'/'app'/n;s=p.read_text()
    for before,after in edits['dashboard/app/'+n]:
        if s.count(before)!=1:raise RuntimeError('Unexpected anchor: '+n)
        s=s.replace(before,after,1)
    p.write_text(s)
    if p.suffix=='.py':ast.parse(p.read_bytes())
    m[dest]={'staged':str(p),'old_sha256':expected[dest],'new_sha256':sha(p)}
    print('STAGED',dest)
tests=stage/'dashboard'/'tests';tests.mkdir()
for n in ('test_app.py','test_receivables.py','test_finance_reports.py','test_daily_briefing.py','test_document_archive.py','test_telegram_payment.py','test_business_overview.py','test_overview_frontend.py'):
    (tests/n).write_bytes(get(base,'dashboard/tests/'+n))
(stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
(stage/'verify_production.py').write_bytes(get(base,'scripts/verify_production.py'))
print('SOURCE HASH AND SYNTAX: PASS')
PY
echo '=== R10.1 REGRESSION ==='
PYTHONPATH="$STAGE/dashboard" "$PY" -m pytest -q \
 "$STAGE/dashboard/tests/test_receivables.py" \
 "$STAGE/dashboard/tests/test_finance_reports.py" \
 "$STAGE/dashboard/tests/test_daily_briefing.py" \
 "$STAGE/dashboard/tests/test_document_archive.py" \
 "$STAGE/dashboard/tests/test_telegram_payment.py" \
 "$STAGE/dashboard/tests/test_business_overview.py" \
 "$STAGE/dashboard/tests/test_overview_frontend.py"
if command -v node >/dev/null; then node --check "$STAGE/dashboard/app/static/app.js"; fi
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/overview-r101-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
python3 - <<'PY'
import os,json,hashlib,shutil,sqlite3,subprocess
from pathlib import Path
from contextlib import closing
s=Path(os.environ['STAGE']);b=Path(os.environ['BACKUP'])
root=Path('/opt/tosbot-dashboard/app');m=json.loads((s/'manifest.json').read_text())
assert set(m)=={str(root/n) for n in ('main.py','static/app.js')}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    assert src==s/'dashboard'/'app'/p.relative_to(root)
    assert not p.is_symlink() and not src.is_symlink()
    assert sha(p)==v['old_sha256'] and sha(src)==v['new_sha256']
    out=b/'code'/dest.lstrip('/');out.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(p,out)
shutil.copy2(s/'manifest.json',b/'manifest.json')
def env(service):
    pid=int(subprocess.check_output(['systemctl','show',service,'--property=MainPID','--value']))
    assert pid>0
    return dict(os.fsdecode(x).split('=',1) for x in Path('/proc',str(pid),'environ').read_bytes().split(b'\0') if b'=' in x)
de=env('tosbot-dashboard');ae=env('tosbot-ai')
for path,name in [(Path(de.get('DASHBOARD_DATA_DIR','/var/lib/tosbot-dashboard'))/'dashboard.sqlite3','dashboard.sqlite3'),
                  (Path(ae.get('TOSBOT_DB_PATH','/var/lib/tosbot-ai/tosbot.sqlite3')),'tosbot.sqlite3')]:
    assert path.is_absolute() and path.is_file()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(b/name)) as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
print('SOURCE AND DATABASE BACKUPS: PASS')
PY
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-dashboard || true
    cp -a "$BACKUP/code/opt/tosbot-dashboard/app/main.py" /opt/tosbot-dashboard/app/main.py
    cp -a "$BACKUP/code/opt/tosbot-dashboard/app/static/app.js" /opt/tosbot-dashboard/app/static/app.js
    systemctl start tosbot-dashboard || true
    echo "R10.1 source restored: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-dashboard
python3 - <<'PY'
import os,json,shutil,hashlib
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
/opt/tosbot-dashboard/venv/bin/python -m compileall -q /opt/tosbot-dashboard/app/main.py
systemctl start tosbot-dashboard
curl -fsS --retry 8 --retry-connrefused --retry-delay 1 http://127.0.0.1:8765/healthz
echo
systemctl is-active --quiet tosbot-dashboard
trap - ERR
echo "R10.1 OVERVIEW DEPLOYED — BACKUP: $BACKUP"
python3 "$STAGE/verify_production.py" --backup "$BACKUP"
echo 'Hard refresh dashboard (Ctrl+Shift+R). Selective upgrade does not alter package version labels.'
