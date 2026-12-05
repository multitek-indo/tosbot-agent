#!/usr/bin/env python3
"""Stage wave-1 business data hotfix from the exact audited production capture.

Read-only with respect to installed files and services. Never reads .env or DB.
Abort if any targeted installed file has changed since the reviewed capture.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

COMMIT='741b9150a02c14cedf46b8484b41ee0b4cfbccfa'
AG=Path('/opt/tosbot-ai/src/tosbot_ai')
DASH=Path('/opt/tosbot-dashboard/app')
TARGETS={
    AG/'bot.py':'9cf188a05db620b5926e6d7d69a5e396136c92854390db39c7bcc7ffcd093eb1',
    AG/'engine.py':'edad4832b71a07134a6dde1b5bb1e189a50147386a285bb60bc6d9067ea243b7',
    AG/'business_bridge.py':'29090a060467f2361c29575116d1bebbf704fc2ea7e7fb7c50ef8db590a300af',
    AG/'finance_reports.py':'42349e8817349c88c1b3d2d83bdb92210414275c9983d5e32f6a72f870fec9ab',
    DASH/'main.py':'3f6095e6ea0c995c81133f88687076acb489eb2f234a6cc6e222b0c7ccf2b3d1',
    DASH/'storage.py':'f95bd0bdd9cd3c7446aa7e22f98d339fd7d4b5f51d7153302337ee3d64650aa2',
    DASH/'static/app.js':'c8ed1492b9b863fa53a48790736543ce199a49b60301a7594ad7f0dc50c41f02'
}
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def swap(s,old,new):
    if s.count(old)!=1:raise RuntimeError('Unexpected anchor: '+old[:70])
    return s.replace(old,new,1)
def get(p):
    return subprocess.check_output(['git','show',COMMIT+':'+p]).decode()
def main():
    if os.geteuid()!=0:raise SystemExit('Run as root')
    os.umask(0o077)
    for p,digest in TARGETS.items():
        if p.is_symlink() or not p.is_file() or sha(p)!=digest:
            raise SystemExit('Production source drift; stop without modifying installed files: '+str(p))
    stage=Path(tempfile.mkdtemp(prefix='tosbot-business-stage-',dir='/root'))
    agent=stage/'agent'/'tosbot_ai'
    dash=stage/'dashboard'/'app'
    shutil.copytree(AG,agent,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(DASH,dash,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    # Keep the running RC5D engine, bot, storage and all unrelated local behavior.
    # Only insert wave-1 changes; do not replace local engine.py with public core.
    bot=(agent/'bot.py').read_text()
    bot=swap(bot,'            terminal, engine=trusted_routers[chat_id]\n            doc=None','            terminal, engine=trusted_routers[chat_id]\n            engine.business_bridge=business_bridge\n            doc=None')
    (agent/'bot.py').write_text(bot)
    e=(agent/'engine.py').read_text()
    e=swap(e,'from .finance_reports import run_report, report_params','from .finance_reports import run_report, report_params, finance_pdf_followup')
    e=swap(e,"        try:amount=int(amount)\n        except (TypeError,ValueError):return 'Nominalnya berapa rupiah? Contoh: 150000 atau 150 ribu.'",
        "        if type(amount) is not int and not (isinstance(amount,str) and re.fullmatch(r'[0-9]{1,13}',amount)):\n            return 'Nominalnya harus bilangan rupiah bulat. Contoh: 150000 atau 150 ribu.'\n        amount=int(amount)")
    e=swap(e,"finance_context=bool(re.search(r'\\b(?:keuangan|pemasukan|pengeluaran|arus kas|laporan kas)\\b',low))",
        "finance_context=bool(re.search(r'\\b(?:keuangan|pemasukan|pengeluaran|arus kas|laporan kas|saldo)\\b',low))")
    e=swap(e,'        quick=self._quick(text)',"""        if finance_pdf_followup(text):
            last=self.db.get_kv(f'last_finance_report:{self.s.owner_id}',None)
            if not last or time.time()-last.get('saved',0)>3600:
                return 'Sebutkan periode dan filter laporan keuangan yang ingin dibuat PDF.',None
            if self.business_bridge is None or not self.business_bridge.token:
                return 'PDF laporan keuangan membutuhkan integrasi Dashboard aktif.',None
            return run_report(self.business_bridge,{**last['data'],'format':'pdf'},self.s.out_dir)
        quick=self._quick(text)""")
    e=swap(e,'                answer,attachment=run_report(self.business_bridge,d,self.s.out_dir)',
        "                answer,attachment=run_report(self.business_bridge,d,self.s.out_dir)\n                if attachment is not None or answer.startswith('📊 Keuangan '):\n                    self.db.set_kv(f'last_finance_report:{self.s.owner_id}',{'data':dict(d),'saved':int(time.time())})")
    (agent/'engine.py').write_text(e)
    for n in ('business_bridge.py','finance_reports.py'):
        (agent/n).write_text(get('src/tosbot_ai/'+n))
    for n in ('main.py','storage.py','static/app.js'):
        (dash/n).write_text(get('dashboard/app/'+n))
    for root in (agent,dash):
        for p in root.rglob('*.py'):ast.parse(p.read_bytes(),filename=str(p))
    mapping={}
    for dest in TARGETS:
        src=(agent/dest.relative_to(AG)) if dest.is_relative_to(AG) else (dash/dest.relative_to(DASH))
        mapping[str(dest)]={'staged':str(src),'old_sha256':TARGETS[dest],'new_sha256':sha(src)}
        print('STAGED',dest)
    (stage/'manifest.json').write_text(json.dumps(mapping,indent=2)+'\n')
    Path('/root/tosbot-business-stage-path.txt').write_text(str(stage)+'\n')
    print('STAGE:',stage)
    print('COMPILE: PASS; installed files unchanged.')
    print('Next: run synthetic compatibility tests before installing.')
if __name__=='__main__':main()
