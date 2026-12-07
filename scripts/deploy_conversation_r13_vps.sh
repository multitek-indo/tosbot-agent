#!/usr/bin/env bash
# Existing R11.1 installation; preserve configuration and existing records.
# Run from an existing checkout with the reviewed R11 commit fetched.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 && $# == 1 ]] || { echo 'Usage: sudo bash scripts/deploy_conversation_r13_vps.sh <reviewed-commit>'; exit 1; }
BASE="$(git rev-parse "$1^{commit}")"
AG=/opt/tosbot-ai/src/tosbot_ai
PY=/opt/tosbot-ai/venv/bin/python
TESTPY=/root/tosbot-upgrades/tosbot-finance-update/.venv-test/bin/python
[[ -x "$TESTPY" ]] || { echo 'Existing test environment required; do not install into the runtime venv'; exit 1; }
STAGE="$(mktemp -d /root/tosbot-r13-stage-XXXXXX)"
export BASE AG STAGE
python3 - <<'PY'
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
root=Path(os.environ['AG']);stage=Path(os.environ['STAGE']);base=os.environ['BASE']
names=('bot.py','nextcloud_search.py','engine.py','brain.py','reminder_manager.py','conversation_control.py')
paths=[root/n for n in names]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def get(ref,path):return subprocess.check_output(['git','show',ref+':'+path])
old='08f7c7370fe779aef905eaf8c777952f1cd8ebe3'
expected={}
for p in paths[:-1]:
    expected[str(p)]={hashlib.sha256(get(old,'src/tosbot_ai/'+p.name)).hexdigest()}
for pattern in ('nextcloud-r111-*/manifest.json','action-evidence-r92-*/manifest.json','reminder-r7-*/manifest.json','telegram-r8-*/manifest.json'):
    for manifest in Path('/root/tosbot-backups').glob(pattern):
        try:
            data=json.loads(manifest.read_text())
            for p in paths[:-1]:
                row=data.get(str(p),{})
                if isinstance(row,dict) and isinstance(row.get('new_sha256'),str):expected[str(p)].add(row['new_sha256'])
        except (OSError,ValueError,TypeError):continue
actual={}
for p in paths:
    if p.is_symlink():raise SystemExit('Symlink refused: '+str(p))
    if p.name=='conversation_control.py':
        if p.exists():raise SystemExit('R13 already present or unexpected file.')
        actual[str(p)]=None;continue
    if not p.is_file() or sha(p) not in expected[str(p)]:raise SystemExit('Source drift; stop: '+str(p))
    actual[str(p)]=sha(p)
agent=stage/'agent'/'tosbot_ai'
shutil.copytree(root,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
edits=json.loads(get(base,'scripts/r13_conversation_edits.json'))
assert set(edits)=={'src/tosbot_ai/'+p.name for p in paths[:-1]}
m={}
for p in paths:
    out=agent/p.name
    if p.name=='conversation_control.py':out.write_bytes(get(base,'src/tosbot_ai/'+p.name))
    else:
        s=out.read_text()
        for before,after in edits['src/tosbot_ai/'+p.name]:
            if s.count(before)!=1:raise SystemExit('Unexpected source anchor: '+p.name)
            s=s.replace(before,after,1)
        out.write_text(s)
    ast.parse(out.read_bytes())
    m[str(p)]={'staged':str(out),'old_sha256':actual[str(p)],'new_sha256':sha(out)}
    print('STAGED',p)
(stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
tests=stage/'tests';tests.mkdir()
for n in ('test_nextcloud_search.py','test_invoice_payment.py','test_reminder_manager.py','test_daily_briefing.py','test_finance_confirmation.py','test_finance_reports.py','test_receivables.py','test_business_bridge.py','test_ai_r9.py','test_action_evidence_r9.py','test_dialogue_r13.py'):
    (tests/n).write_bytes(get(base,'tests/'+n))
print('SOURCE HASH AND SYNTAX: PASS')
PY
PYTHONPATH="$STAGE/agent" "$TESTPY" -m pytest -q "$STAGE/tests"
if [[ -f /root/test_business_hotfix_stage.py ]]; then
    PYTHONPATH="$STAGE/agent" "$PY" /root/test_business_hotfix_stage.py
fi
mkdir -p -m 700 /root/tosbot-backups
BACKUP="$(mktemp -d /root/tosbot-backups/conversation-r13-$(date +%Y%m%d-%H%M%S)-XXXXXX)"
export BACKUP
for n in bot.py nextcloud_search.py engine.py brain.py reminder_manager.py; do cp -a "$AG/$n" "$BACKUP/"; done
cp -a "$STAGE/manifest.json" "$BACKUP/manifest.json"
rollback(){
    local rc=$?
    trap - ERR
    systemctl stop tosbot-ai || true
    for n in bot.py nextcloud_search.py engine.py brain.py reminder_manager.py; do cp -a "$BACKUP/$n" "$AG/$n"; done
    rm -f "$AG/conversation_control.py"
    systemctl start tosbot-ai || true
    echo "R13 rollback source: $BACKUP"
    exit "$rc"
}
trap rollback ERR
systemctl stop tosbot-ai
python3 - <<'PY'
import hashlib,json,os,shutil
from pathlib import Path
root=Path(os.environ['AG']);stage=Path(os.environ['STAGE'])
m=json.loads((Path(os.environ['BACKUP'])/'manifest.json').read_text())
assert set(m)=={str(root/n) for n in ('bot.py','nextcloud_search.py','engine.py','brain.py','reminder_manager.py','conversation_control.py')}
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
"$PY" -m compileall -q "$AG"
systemctl start tosbot-ai
sleep 5
systemctl is-active --quiet tosbot-ai
trap - ERR
echo "R13 CONVERSATION DEPLOYED — BACKUP: $BACKUP"
systemctl is-active tosbot-ai tosbot-dashboard tosbot-dashboard-sync.timer
echo 'Existing credentials unchanged. Test /routecheck, /nextcloudstatus, greeting and a future reminder in private and trusted group.'
