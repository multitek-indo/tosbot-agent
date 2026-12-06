#!/usr/bin/env bash
# Existing R8/R9.2/R10.1 production agent or canonical RC2 installation.
# Run from an existing checkout with the reviewed R11 commit fetched.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 && $# == 1 ]] || { echo 'Usage: sudo bash scripts/deploy_nextcloud_r11_vps.sh <reviewed-commit>'; exit 1; }
BASE="$(git rev-parse "$1^{commit}")"
AG=/opt/tosbot-ai/src/tosbot_ai
PY=/opt/tosbot-ai/venv/bin/python
TESTPY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
[[ -x "$TESTPY" ]] || { echo 'Existing test environment required; do not install into the runtime venv'; exit 1; }
STAGE="$(mktemp -d /root/tosbot-r11-stage-XXXXXX)"
export BASE AG STAGE
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
root=Path(os.environ['AG']);stage=Path(os.environ['STAGE']);base=os.environ['BASE']
p=root/'bot.py';new=root/'nextcloud_search.py'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get(ref,path):return subprocess.check_output(['git','show',ref+':'+path])
canonical=hashlib.sha256(get('6812eb3d51992788724b6eaaa4b72d33e71cbcdc','src/tosbot_ai/bot.py')).hexdigest()
# R9.1/R9.2 only touched AI and Engine, R10.1 only dashboard.
accepted={canonical}
for m in Path('/root/tosbot-backups').glob('telegram-r8-*/manifest.json'):
    try:
        row=json.loads(m.read_text())[str(p)]
        v=row['new_sha256']
        if isinstance(v,str) and len(v)==64:accepted.add(v)
    except (OSError,ValueError,KeyError,TypeError):continue
if p.is_symlink() or not p.is_file() or sha(p) not in accepted or new.exists() or new.is_symlink():
    raise SystemExit('Unrecognized bot.py baseline or R11 already present; stop without production changes.')
agent=stage/'agent'/'tosbot_ai'
shutil.copytree(root,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
before,after=json.loads(get(base,'scripts/r11_nextcloud_bot_edit.json'))
s=(agent/'bot.py').read_text()
if s.count(before)!=1:raise SystemExit('Unexpected bot routing anchor; stop.')
(agent/'bot.py').write_text(s.replace(before,after,1))
(agent/'nextcloud_search.py').write_bytes(get(base,'src/tosbot_ai/nextcloud_search.py'))
m={}
for path in (p,new):
    out=agent/path.name
    ast.parse(out.read_bytes())
    m[str(path)]={'staged':str(out),'old_sha256':sha(path) if path==p else None,'new_sha256':sha(out)}
    print('STAGED',path)
(stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
tests=stage/'tests';tests.mkdir()
for n in ('test_nextcloud_search.py','test_invoice_payment.py','test_reminder_manager.py','test_daily_briefing.py','test_finance_confirmation.py','test_finance_reports.py','test_receivables.py','test_business_bridge.py','test_ai_r9.py','test_action_evidence_r9.py'):
    (tests/n).write_bytes(get(base,'tests/'+n))
print('SOURCE HASH AND SYNTAX: PASS')
PY
PYTHONPATH="$STAGE/agent" "$TESTPY" -m pytest -q "$STAGE/tests"
if [[ -f /root/test_business_hotfix_stage.py ]]; then
    PYTHONPATH="$STAGE/agent" "$PY" /root/test_business_hotfix_stage.py
fi
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/nextcloud-r11-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
cp -a "$AG/bot.py" "$BACKUP/bot.py"
cp -a "$STAGE/manifest.json" "$BACKUP/manifest.json"
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-ai || true
    cp -a "$BACKUP/bot.py" "$AG/bot.py"
    rm -f "$AG/nextcloud_search.py"
    systemctl start tosbot-ai || true
    echo "R11 rollback source: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
root=Path(os.environ['AG']);stage=Path(os.environ['STAGE'])
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
assert set(m)=={str(root/n) for n in ('bot.py','nextcloud_search.py')}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for dest,v in m.items():
    p=Path(dest);src=Path(v['staged'])
    assert src==stage/'agent'/'tosbot_ai'/p.name and not p.is_symlink() and not src.is_symlink()
    assert sha(src)==v['new_sha256']
    if v['old_sha256'] is None:assert not p.exists()
    else:assert sha(p)==v['old_sha256']
    shutil.copyfile(src,p)
    if v['old_sha256'] is None:p.chmod(0o644)
    assert sha(p)==v['new_sha256']
    print('INSTALLED',dest)
PY
"$PY" -m compileall -q "$AG/bot.py" "$AG/nextcloud_search.py"
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
trap - ERR
echo "R11 SOURCE DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer
echo 'Nextcloud account configuration and real SEARCH test are still required.'
