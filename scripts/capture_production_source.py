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

# Semantic runtime lives outside the main agent installation.
# Collect only top-level code and rc4 source, never weights, private configs,
# indexes, cached documents, virtualenvs, or production state.
semantic = Path('/opt/tosbot-semantic')
for p in sorted(semantic.glob('*')):
    if p.is_file() and (p.suffix in {'.py','.sh'} or p.name in {'requirements.txt','requirements.lock','pyproject.toml'}):
        add(p, 'installed/semantic/' + p.name)
walk(semantic / 'rc4', 'installed/semantic/rc4', {'.py','.sh'}, ('requirements.txt','requirements.lock','pyproject.toml'))
for rel in ('rc5b_query.py','rc4/semantic.py'):
    if not (semantic / rel).is_file():
        skipped.append(str(semantic / rel) + ' (required runtime source missing)')
model_manifest = semantic / 'models/multilingual-e5-small/SHA256SUMS'
if model_manifest.is_file():
    add(model_manifest, 'installed/semantic/model-manifest/SHA256SUMS')

# Inventory unit names and source locations only, not environment values or logs.
def run(args):
    r = subprocess.run(args, capture_output=True, text=True, check=False)
    return r.stdout if r.returncode == 0 else ''
unit_lines = run(['systemctl','list-unit-files','--no-legend','--no-pager','tosbot*'])
units = sorted({line.split()[0] for line in unit_lines.splitlines() if line.split() and line.split()[0].endswith(('.service','.timer','.socket','.path'))})
inventory = {}
for unit in units:
    inventory[unit] = run(['systemctl','show',unit,'--property=FragmentPath,DropInPaths,UnitFileState,ActiveState','--no-pager']).strip()

# Allowlisted systemd directives for rebuilding installers. Environment values,
# credentials, descriptions, arbitrary comments and inline shell commands with
# recognizable secret patterns are never included automatically.
allowed = {'After','Before','Wants','Requires','PartOf','WantedBy','RequiredBy',
           'Type','User','Group','WorkingDirectory','EnvironmentFile',
           'ExecStart','ExecStartPre','ExecStartPost','ExecStop',
           'Restart','RestartSec','UMask','NoNewPrivileges','PrivateTmp',
           'PrivateDevices','ProtectSystem','ProtectHome','ProtectKernelTunables',
           'ProtectKernelModules','ProtectControlGroups','ProtectClock',
           'RestrictSUIDSGID','RestrictAddressFamilies','ReadWritePaths',
           'ReadOnlyPaths','InaccessiblePaths','RuntimeDirectory','StateDirectory',
           'MemoryMax','TasksMax','TimeoutStartSec','TimeoutStopSec',
           'OnCalendar','OnBootSec','OnUnitActiveSec','OnUnitInactiveSec',
           'AccuracySec','Persistent','Unit','RandomizedDelaySec'}
for unit in units:
    raw = run(['systemctl','cat',unit,'--no-pager'])
    lines = []
    envkeys = set()
    # Join continuation lines before applying the directive allowlist.
    for line in re.sub(r'\\\n[ \t]*', ' ', raw).splitlines():
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            lines.append(line)
            continue
        if '=' not in line or line.startswith(('#',';')):
            continue
        key, value = line.split('=',1)
        key = key.strip()
        if key == 'Environment':
            # Names only, deliberately omit all values.
            envkeys.update(re.findall(r'(?:^|[\s"])(([A-Z_][A-Z0-9_]*))=',value))
        elif key in allowed:
            if any(p.search(line) for p in patterns) or re.search(r'(?i)(?:--(?:token|password|secret|api-key)(?:=|\s)|(?:TOKEN|PASSWORD|SECRET|API_KEY)=)',line):
                flags.append('unit-directive:' + unit + ':' + key)
            else:
                lines.append(line)
    if envkeys:
        lines.append('# Environment key names only: ' + ', '.join(sorted({a for a,b in envkeys})))
    if lines:
        dest = stage / 'unit-directives' / (unit + '.txt')
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text('\n'.join(lines) + '\n')
        manifest.append({'path':str(dest.relative_to(stage)), 'origin':'systemctl cat (allowlisted directives)', 'sha256':hashlib.sha256(dest.read_bytes()).hexdigest(), 'bytes':dest.stat().st_size})

# Installed distribution names and versions only; no pip URLs or credentials.
packages = {}
for name, exe in [('agent','/opt/tosbot-ai/venv/bin/python'),('dashboard','/opt/tosbot-dashboard/venv/bin/python'),('semantic','/opt/tosbot-semantic/venv/bin/python')]:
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
