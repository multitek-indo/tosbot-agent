#!/usr/bin/env python3
"""Stage R2 against the audited R1 deployment. No production writes."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE='20df0094f9e90f45ecbd8ef77a5ad2c85890a160'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
R1=Path('/root/tosbot-backups/business-r1-20261205-181514-PWPZ57/manifest.json')
EXTRA={
    'ai.py':'45110070c6f25fe0735b849e8a8cc11a2b93141b61ebebeb11801182e8f33e26',
    'brain.py':'3af4e113b4d3d25967b68a08a100a0edd7c056dca3bd261ca96efe7ba2facf6f',
}
def get(p):
    return subprocess.check_output(['git','show',BASE+':'+p]).decode()
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    r1=json.loads(R1.read_text())
    edits=json.loads(get('scripts/r2_source_edits.json'))
    expected={n:r1[str(AG/n)]['new_sha256'] for n in ('engine.py','business_bridge.py','finance_reports.py','bot.py')}
    expected.update(EXTRA)
    if set(edits)!=set(expected):raise SystemExit('Unexpected patch file set')
    for n,digest in expected.items():
        p=AG/n
        if p.is_symlink() or not p.is_file() or sha(p)!=digest:raise SystemExit('Source drift; stop: '+str(p))
    new='finance_confirmation.py'
    if (AG/new).exists() or (AG/new).is_symlink():raise SystemExit('New module already exists; stop.')
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r2-stage-',dir='/root'))
    target=stage/'agent'/'tosbot_ai'
    shutil.copytree(AG,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for n,replacements in edits.items():
        s=(target/n).read_text()
        for old,new_text in replacements:
            if n=='engine.py' and old.startswith('        # A PDF conversion'):
                old='        if finance_pdf_followup(text):'
                new_text='        finance_control=handle_finance_control(self,text)\n        if finance_control is not None:return finance_control,None\n'+old
            if n=='engine.py' and old.startswith('💰 "Catat'):
                old='💰 "Catat pengeluaran bensin 50 ribu", "Laporan keuangan bulan ini".'
                new_text='💰 "Catat pengeluaran bensin 50 ribu" (periksa rancangan, tekan Simpan atau Batal), "Laporan keuangan bulan ini".'
            if s.count(old)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+old[:90])
            s=s.replace(old,new_text,1)
        (target/n).write_text(s)
    (target/new).write_text(get('src/tosbot_ai/'+new))
    for p in target.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    (stage/'test_finance_confirmation.py').write_text(get('tests/test_finance_confirmation.py'))
    manifest={}
    for n in (*expected,new):
        manifest[str(AG/n)]={'staged':str(target/n),'old_sha256':expected.get(n),'new_sha256':sha(target/n)}
        print('STAGED',n)
    (stage/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    Path('/root/tosbot-r2-stage-path.txt').write_text(str(stage)+'\n')
    print('R2 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
