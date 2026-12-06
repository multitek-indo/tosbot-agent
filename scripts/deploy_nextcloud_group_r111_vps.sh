#!/usr/bin/env bash
# Existing R11 installation only.
# Run from an existing checkout with the reviewed R11 commit fetched.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 && $# == 1 ]] || { echo 'Usage: sudo bash scripts/deploy_nextcloud_group_r111_vps.sh <reviewed-commit>'; exit 1; }
BASE="$(git rev-parse "$1^{commit}")"
AG=/opt/tosbot-ai/src/tosbot_ai
PY=/opt/tosbot-ai/venv/bin/python
TESTPY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
[[ -x "$TESTPY" ]] || { echo 'Existing test environment required; do not install into the runtime venv'; exit 1; }
STAGE="$(mktemp -d /root/tosbot-r111-stage-XXXXXX)"
export BASE AG STAGE
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
root=Path(os.environ['AG']);stage=Path(os.environ['STAGE']);base=os.environ['BASE']
paths=[root/'bot.py',root/'nextcloud_search.py']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get(ref,path):return subprocess.check_output(['git','show',ref+':'+path])
old='249e4880a70b20941808616ece19970896872b00'
canonical={str(p):hashlib.sha256(get(old,'src/tosbot_ai/'+p.name)).hexdigest() for p in paths}
actual={str(p):sha(p) for p in paths if p.is_file() and not p.is_symlink()}
if len(actual)!=2:raise SystemExit('R11 source absent or invalid.')
accepted=[canonical]
for path in Path('/root/tosbot-backups').glob('nextcloud-r11-*/manifest.json'):
    try:
        data=json.loads(path.read_text())
        if set(data)==set(canonical):
            accepted.append({k:v['new_sha256'] for k,v in data.items()})
    except (OSError,ValueError,KeyError,TypeError):continue
if actual not in accepted:raise SystemExit('Unrecognized R11 baseline; stop.')
agent=stage/'agent'/'tosbot_ai'
shutil.copytree(root,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
p=agent/'bot.py';s=p.read_text()
for before,after in json.loads(get(base,'scripts/r111_group_bot_edits.json')):
    if s.count(before)!=1:raise SystemExit('Unexpected group routing anchor; stop.')
    s=s.replace(before,after,1)
p.write_text(s)
(agent/'nextcloud_search.py').write_bytes(get(base,'src/tosbot_ai/nextcloud_search.py'))
m={}
for path in paths:
    out=agent/path.name
    ast.parse(out.read_bytes())
    m[str(path)]={'staged':str(out),'old_sha256':actual[str(path)],'new_sha256':sha(out)}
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
BACKUP="$(mktemp -d /root/tosbot-backups/nextcloud-r111-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
cp -a "$AG/bot.py" "$AG/nextcloud_search.py" "$BACKUP/"
cp -a "$STAGE/manifest.json" "$BACKUP/manifest.json"
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-ai || true
    cp -a "$BACKUP/bot.py" "$AG/bot.py"
    cp -a "$BACKUP/nextcloud_search.py" "$AG/nextcloud_search.py"
    systemctl start tosbot-ai || true
    echo "R11.1 rollback source: $BACKUP"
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
echo "R11.1 TRUSTED GROUP DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer
echo 'Existing Nextcloud credentials unchanged. Test private and addressed trusted group messages.'
