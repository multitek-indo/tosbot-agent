#!/usr/bin/env bash
# Interactive provisioning; no credential on command line, stdout or Git.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 ]] || { echo 'Run as root'; exit 1; }
U="$(systemctl show tosbot-ai --property=User --value)"
U="${U:-root}"
G="$(id -gn "$U")"
export NC_RUNTIME_GROUP="$G"
test -f /opt/tosbot-ai/src/tosbot_ai/nextcloud_search.py
python3 - <<'PY'
import getpass,grp,json,os,re,stat
from pathlib import Path
from urllib.parse import urlsplit
root=Path('/etc/tosbot-ai')
cfg=root/'nextcloud-search.json';pw=root/'nextcloud-search.password'
if not root.is_dir() or root.is_symlink():raise SystemExit('Invalid configuration directory')
if any(p.exists() or p.is_symlink() for p in (cfg,pw)):
    raise SystemExit('Configuration already exists. Edit existing files privately; no overwrite.')
# /dev/tty is necessary because stdin is occupied by this Python script.
with open('/dev/tty','r',encoding='utf-8') as inp, open('/dev/tty','w',encoding='utf-8') as tty:
    def ask(label):
        tty.write(label);tty.flush();return inp.readline().strip()
    base=ask('Nextcloud HTTPS URL (origin only): ').rstrip('/')
    user=ask('Dedicated Nextcloud username: ')
    folder=ask('Folder scope (empty = all accessible files): ').strip('/')
    password=getpass.getpass('Nextcloud app password (hidden): ',stream=tty).strip()
u=urlsplit(base)
if u.scheme!='https' or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:raise SystemExit('HTTPS origin required')
if not re.fullmatch(r'[A-Za-z0-9_.@+-]{1,128}',user) or user in ('.','..'):raise SystemExit('Invalid username')
if folder and any(not p or p in ('.','..') or '\\' in p or any(ord(c)<32 for c in p) for p in folder.split('/')):raise SystemExit('Invalid folder')
if not password or len(password)>512 or any(ord(c)<32 for c in password):raise SystemExit('Invalid app password')
gid=grp.getgrnam(os.environ['NC_RUNTIME_GROUP']).gr_gid
created=[]
try:
    for path,content in ((pw,password+'\n'),(cfg,json.dumps({'enabled':True,'base_url':base,'username':user,'folder':folder},ensure_ascii=False,indent=2)+'\n')):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        created.append(path)
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            os.fchown(f.fileno(),0,gid)
            os.fchmod(f.fileno(),0o640)
            f.write(content);f.flush();os.fsync(f.fileno())
except Exception:
    for p in created:p.unlink(missing_ok=True)
    raise
print('Configuration stored privately.')
PY
runuser -u "$U" -- env PYTHONPATH=/opt/tosbot-ai/src /opt/tosbot-ai/venv/bin/python -m tosbot_ai.nextcloud_search --check
echo 'Nextcloud integration is ready for owner-private and trusted-group Telegram tests. No service restart required for config changes.'
