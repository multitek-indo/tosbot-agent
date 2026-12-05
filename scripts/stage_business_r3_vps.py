#!/usr/bin/env python3
"""Stage R3 against actual R2/R1 production source. Never modify live files."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE='bbdf52550769b5e76f9d21f423fd2fc7025c56c4'
OLD='20df0094f9e90f45ecbd8ef77a5ad2c85890a160'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')
R1=Path('/root/tosbot-backups/business-r1-20261205-181514-PWPZ57/manifest.json')
R2=Path('/root/tosbot-backups/ai-r2-20261205-182909-OiaP44/manifest.json')
def get(commit,p):return subprocess.check_output(['git','show',commit+':'+p])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    r1=json.loads(R1.read_text());r2=json.loads(R2.read_text())
    edits=json.loads(get(BASE,'scripts/r3_source_edits.json'))
    assert set(edits)=={'ai.py','brain.py','engine.py','business_bridge.py'}
    expected={str(AG/n):r2[str(AG/n)]['new_sha256'] for n in edits}
    for n in ('main.py','storage.py','static/app.js'):
        expected[str(DASH/n)]=r1[str(DASH/n)]['new_sha256']
    expected[str(DASH/'finance_reports.py')]=hashlib.sha256(get(OLD,'dashboard/app/finance_reports.py')).hexdigest()
    expected[str(DASH/'receivables.py')]=None
    for dest,digest in expected.items():
        p=Path(dest)
        if p.is_symlink() or (digest is None and p.exists()) or (digest is not None and (not p.is_file() or sha(p)!=digest)):
            raise SystemExit('Source drift; stop without changing production: '+dest)
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r3-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai'
    dash=stage/'dashboard'/'app'
    ignore=shutil.ignore_patterns('__pycache__','*.pyc')
    shutil.copytree(AG,agent,ignore=ignore)
    shutil.copytree(DASH,dash,ignore=ignore)
    shutil.copytree(DASH.parent/'vendor',stage/'dashboard'/'vendor',ignore=ignore)
    for n,replacements in edits.items():
        s=(agent/n).read_text()
        for old,new in replacements:
            if s.count(old)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+old[:90])
            s=s.replace(old,new,1)
        (agent/n).write_text(s)
    for n in ('main.py','storage.py','static/app.js','finance_reports.py','receivables.py'):
        (dash/n).write_bytes(get(BASE,'dashboard/app/'+n))
    for root in (agent,dash):
        for p in root.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    tests=stage/'dashboard'/'tests';tests.mkdir()
    for n in ('test_app.py','test_receivables.py','test_finance_reports.py'):
        (tests/n).write_bytes(get(BASE,'dashboard/tests/'+n))
    at=stage/'agent-tests';at.mkdir()
    for n in ('test_receivables.py','test_finance_reports.py','test_finance_confirmation.py','test_business_bridge.py'):
        (at/n).write_bytes(get(BASE,'tests/'+n))
    m={}
    for dest,digest in expected.items():
        p=Path(dest)
        src=agent/p.relative_to(AG) if p.is_relative_to(AG) else dash/p.relative_to(DASH)
        m[dest]={'staged':str(src),'old_sha256':digest,'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    Path('/root/tosbot-r3-stage-path.txt').write_text(str(stage)+'\n')
    print('R3 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
