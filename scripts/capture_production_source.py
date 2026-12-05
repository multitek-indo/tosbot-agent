#!/usr/bin/env python3
"""Local-only intake of installed TosBot source for a reviewed master-source merge.

Never uploads anything, stops services, or reads production databases or .env files.
Run as root on the installed VPS. Review the resulting archive before sharing.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

os.umask(0o077)
OUT = Path('/root/tosbot-master-intake')
OUT.mkdir(mode=0o700, exist_ok=True)
stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
stage = Path(tempfile.mkdtemp(prefix='review-', dir=OUT))
archive = OUT / ('tosbot-source-review-' + stamp + '.zip')
if archive.exists():
    raise SystemExit('Archive already exists; run again later.')
manifest = []
skipped = []
flags = []
patterns = [
    re.compile(r'\b\d{7,12}:[A-Za-z0-9_-]{30,}\b'),
    re.compile(r'\b(?:gsk_|ghp_|github_pat_|gho_|ghu_|ghs_|sk-proj-)[A-Za-z0-9_-]{15,}\b'),
    re.compile(r'\bAIza[A-Za-z0-9_-]{20,}\b'),
    re.compile(r'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----'),
    re.compile(r'(?i)\b(?:https?://)[^/\s:@]+:[^/\s@]+@'),
    re.compile(r'''(?im)^\s*(?:[A-Z_]*(?:TOKEN|PASSWORD|PASSWD|SECRET|API_KEY|BRIDGE_KEY|PRIVATE_KEY)[A-Z_]*)\s*=\s*["']?(?!ISI_|YOUR_|REPLACE_|os\.|env\(|None\b|False\b|True\b)[A-Za-z0-9_./+:-]{16,}["']?\s*$'''),
]
def add(src, rel):
    if src.is_symlink() or not src.is_file():
        skipped.append(str(src))
        return
    if src.stat().st_size > 2 * 1024 * 1024:
        skipped.append(str(src) + ' (over 2 MiB)')
        return
    try:
        data = src.read_bytes()
        text = data.decode('utf-8')
    except (OSError, UnicodeError):
        skipped.append(str(src) + ' (not readable UTF-8)')
        return
    if any(p.search(text) for p in patterns):
        flags.append(rel)
        return
    dest = stage / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    manifest.append({'path': rel, 'origin': str(src), 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})

def walk(root, prefix, suffixes, fixed_names=()):
    if not root.is_dir():
        skipped.append(str(root) + ' (missing directory)')
        return
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if any(part.startswith('.') or part in ('__pycache__','venv','data','output','backups','exports','node_modules') for part in rel.parts):
            continue
        if any((root / Path(*rel.parts[:i])).is_symlink() for i in range(1, len(rel.parts)+1)):
            skipped.append(str(p) + ' (symlink)')
            continue
        if p.is_file() and (p.suffix in suffixes or p.name in fixed_names):
            add(p, prefix + '/' + rel.as_posix())

walk(Path('/opt/tosbot-ai/src/tosbot_ai'), 'installed/agent/src/tosbot_ai', {'.py'})
walk(Path('/opt/tosbot-ai/scripts'), 'installed/agent/scripts', {'.py','.sh'})
walk(Path('/opt/tosbot-dashboard/app'), 'installed/dashboard/app', {'.py','.js','.html','.css'})
walk(Path('/opt/tosbot-dashboard/vendor'), 'installed/dashboard/vendor', {'.py'})
walk(Path('/opt/tosbot-dashboard/scripts'), 'installed/dashboard/scripts', {'.py','.sh'})
for p in sorted(Path('/usr/local/sbin').glob('tosbot-*')):
    if p.is_file():
        add(p, 'installed/host-helpers/' + p.name)

# Inventory unit names and source locations only, not environment values or logs.
def run(args):
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    return r.stdout if r.returncode == 0 else ''
unit_lines = run(['systemctl','list-unit-files','--no-legend','--no-pager','tosbot*'])
units = sorted({line.split()[0] for line in unit_lines.splitlines() if line.split() and line.split()[0].endswith(('.service','.timer','.socket','.path'))})
inventory = {}
for unit in units:
    inventory[unit] = run(['systemctl','show',unit,'--property=FragmentPath,DropInPaths,UnitFileState,ActiveState','--no-pager']).strip()

# Installed distribution names and versions only; no pip URLs or credentials.
packages = {}
for name, exe in [('agent','/opt/tosbot-ai/venv/bin/python'),('dashboard','/opt/tosbot-dashboard/venv/bin/python')]:
    if Path(exe).is_file():
        result = run([exe,'-c','import importlib.metadata as m,json; print(json.dumps(sorted((d.metadata.get("Name") or "",d.version) for d in m.distributions())))'])
        try:
            packages[name] = json.loads(result)
        except ValueError:
            packages[name] = 'Unavailable'

report = {'created_utc': stamp, 'files': manifest, 'skipped': skipped, 'flagged_paths_not_copied': flags, 'units': inventory, 'installed_packages': packages}
(stage / 'inventory.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
print('REVIEW DIRECTORY:', stage)
print('SOURCE FILES:', len(manifest))
print('SKIPPED:', len(skipped))
print('FLAGGED:', len(flags))
if flags:
    print('Potential secrets; not copied. Review these paths locally:', *flags, sep='\n')
    print('No archive created; review and sanitize locally before sharing.')
    sys.exit(2)
with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
    for p in sorted(stage.rglob('*')):
        if p.is_file():
            z.write(p, p.relative_to(stage).as_posix())
with zipfile.ZipFile(archive) as z:
    if z.testzip() is not None:
        raise SystemExit('Archive integrity check failed')
print('SOURCE REVIEW ARCHIVE:', archive)
print('Local secret scan is heuristic, not proof. Manually review source before uploading.')
