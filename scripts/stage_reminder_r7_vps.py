#!/usr/bin/env python3
"""Stage R7 on the deployed R4 agent. R5/R6 changed dashboard only."""
import ast,hashlib,json,os,shutil,subprocess,tempfile
from pathlib import Path

BASE='771dddce4503e5d9295f15fbb3e1a7238c7ff57d'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
PREV=Path('/root/tosbot-backups/proactive-r4-20261205-233948-Lv3Psm/manifest.json')
def get(p):return subprocess.check_output(['git','show',BASE+':'+p])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    previous=json.loads(PREV.read_text())
    edits=json.loads(get('scripts/r7_source_edits.json'))
    assert set(edits)=={'ai.py','brain.py','engine.py','business_bridge.py','bot.py'}
    expected={str(AG/n):previous[str(AG/n)]['new_sha256'] for n in edits}
    expected[str(AG/'reminder_manager.py')]=None
    for dest,digest in expected.items():
        p=Path(dest)
        if p.is_symlink() or (digest is None and p.exists()) or (digest is not None and (not p.is_file() or sha(p)!=digest)):
            raise SystemExit('Source drift; stop: '+dest)
    stage=Path(tempfile.mkdtemp(prefix='tosbot-r7-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai'
    shutil.copytree(AG,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for n,replacements in edits.items():
        p=agent/n;s=p.read_text()
        for old,new in replacements:
            # Installed RC5D predates canonical document reuse/normalization.
            # Preserve that variant; hash gate above pins the actual R4 source.
            if n=='engine.py' and old=='        reuse = reuse_request(text)' and old not in s:
                if 'reuse_request(' in s:raise RuntimeError('Unexpected reuse variant')
                continue
            if n=='engine.py' and old=='        text=normalize_create(text)\n        fresh_doc = is_new_document_request(text)' and old not in s:
                if 'normalize_create(' in s:raise RuntimeError('Unexpected normalization variant')
                old='        fresh_doc = is_new_document_request(text)'
                new='        fresh_doc = not reminder_context and is_new_document_request(text)'
            if s.count(old)!=1:raise RuntimeError('Unexpected anchor in '+n+': '+old[:100])
            s=s.replace(old,new,1)
        p.write_text(s)
    (agent/'reminder_manager.py').write_bytes(get('src/tosbot_ai/reminder_manager.py'))
    for p in agent.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    at=stage/'agent-tests';at.mkdir()
    for n in ('test_receivables.py','test_finance_reports.py','test_finance_confirmation.py','test_business_bridge.py','test_daily_briefing.py','test_reminder_manager.py'):
        (at/n).write_bytes(get('tests/'+n))
    m={}
    for dest,digest in expected.items():
        p=Path(dest);src=agent/p.name
        m[dest]={'staged':str(src),'old_sha256':digest,'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    Path('/root/tosbot-r7-stage-path.txt').write_text(str(stage)+'\n')
    print('R7 STAGE:',stage)
    print('SOURCE HASH AND SYNTAX: PASS')
if __name__=='__main__':main()
