#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$EUID" == 0 ]] || { echo 'Run with sudo'; exit 1; }
# Validate as the runtime user, never display credentials.
runuser -u tosbot-ai -- env PYTHONPATH=/opt/tosbot-ai/src /opt/tosbot-ai/venv/bin/python - <<'PY'
from pathlib import Path
from urllib.parse import urlsplit
from tosbot_ai.intelligence import config
c=config()
assert c['enabled'] is True and c['source']=='webdav' and c['ai_enabled'] is False, 'Configure enabled local WebDAV first'
u=urlsplit(c['dav_url'])
assert u.scheme=='https' and u.hostname and not u.username and not u.password and not u.query and not u.fragment and '/remote.php/dav/files/' in u.path, 'Invalid WebDAV URL'
assert c['dav_user'] and Path(c['dav_password_file']).read_text().strip(), 'Missing DAV credential'
print('Knowledge configuration validated; values not displayed.')
PY
(cd /opt/tosbot-semantic/models/multilingual-e5-small; sha256sum --strict -c SHA256SUMS)
systemctl enable --now tosbot-knowledge-sync.timer tosbot-semantic-index.timer
systemctl start tosbot-knowledge-sync.service
echo 'Knowledge timer enabled; use /kbstatus to check index readiness. Semantic builds on a ready knowledge index.'
