#!/usr/bin/env python3
"""Read-only live NLU benchmark using synthetic fixtures and installed TosBot AI.

No Engine, Store, Telegram, dashboard, shell operation, or production data.
Only the configured model providers receive synthetic fixture text.
"""
from __future__ import annotations
import argparse, hashlib, json, os, statistics, subprocess, sys, time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

FIXED='2026-12-07T08:00:00+07:00'
MISSING=object()

def lookup(obj,path):
    for key in path.split('.'):
        if isinstance(obj,dict) and key in obj:obj=obj[key]
        elif isinstance(obj,list) and key.isdigit() and int(key)<len(obj):obj=obj[int(key)]
        else:return MISSING
    return obj

def equal(actual,expected):
    # Missing and explicit null are equivalent only for nullable expectations.
    if expected is None:return actual is MISSING or actual is None
    if actual is MISSING or type(actual) is not type(expected):return False
    if isinstance(expected,str):return actual.strip().casefold()==expected.strip().casefold()
    return actual==expected

def score(case,answer):
    if not isinstance(answer,dict):return False,['invalid_response']
    action=answer.get('action')
    if action not in case['actions']:return False,['action']
    data=answer.get('data')
    if not isinstance(data,dict):return False,['data']
    failures=[]
    checks={**case.get('fields',{}),**case.get('if_action',{}).get(action,{})}
    for path,want in checks.items():
        actual=lookup(data,path)
        # Local ISO timestamps with explicit WIB offset and without offset
        # describe the same local time for these synthetic cases.
        if path=='due' and isinstance(actual,str) and isinstance(want,str):
            try:
                from zoneinfo import ZoneInfo
                dt=datetime.fromisoformat(actual)
                if dt.tzinfo:dt=dt.astimezone(ZoneInfo('Asia/Jakarta')).replace(tzinfo=None)
                actual=dt.isoformat(timespec='seconds')
            except ValueError:pass
        if not equal(actual,want):failures.append(path)
    for path,choices in case.get('any_fields',{}).items():
        if not any(equal(lookup(data,path),v) for v in choices):failures.append(path)
    return not failures,failures

def service_env():
    pid=int(subprocess.check_output(['systemctl','show','tosbot-ai','--property=MainPID','--value']))
    if pid<=0:raise RuntimeError('TosBot AI service is not active')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc',str(pid),'environ').read_bytes().split(b'\0') if b'=' in x)
    # Do not import Telegram token, business profile, database path or group IDs.
    allowed={'GROQ_API_KEY','GROQ_MODEL','GROQ_BASE_URL','GEMINI_API_KEY','GEMINI_MODEL','GEMINI_BASE_URL','AI_TIMEOUT'}
    for k in allowed:
        os.environ.pop(k,None)
        if k in env:os.environ[k]=env[k]
    os.environ['TZ']='Asia/Jakarta'

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--fixtures',type=Path,required=True)
    ap.add_argument('--provider',choices=['groq','gemini','both'],default='groq')
    ap.add_argument('--suite',choices=['quick','full'],default='quick')
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--delay',type=float,default=30.0)
    ap.add_argument('--ids',help='Comma-separated case IDs; report is a separate targeted run')
    ap.add_argument('--stop-after-errors',type=int,default=2,help='Stop a provider after this many consecutive errors; remaining cases are not attempted')
    args=ap.parse_args()
    if not 0<=args.delay<=600:ap.error('delay must be between 0 and 600 seconds')
    if args.stop_after_errors<1:ap.error('stop-after-errors must be positive')
    if os.geteuid()!=0:raise SystemExit('Run as root to read the service provider configuration.')
    os.umask(0o077)
    # Validate output path before making paid/rate-limited API requests.
    if args.output.exists() or args.output.is_symlink():raise SystemExit('Output already exists; use a new path.')
    with args.output.open('x',encoding='utf-8') as report_file:
        service_env()
        from tosbot_ai.config import Settings
        import tosbot_ai.ai as ai_module
        from zoneinfo import ZoneInfo
        s=Settings.load()
        class FixedDateTime(datetime):
            @classmethod
            def now(cls,tz=None):
                d=datetime.fromisoformat(FIXED)
                return d.astimezone(tz) if tz else d.replace(tzinfo=None)
        # Freeze only the NLU prompt clock, not operating system time.
        ai_module.datetime=FixedDateTime
        raw=args.fixtures.read_bytes()
        cases=json.loads(raw)
        chosen=[c for c in cases if args.suite=='full' or c.get('quick')]
        if args.ids:
            ids={x.strip() for x in args.ids.split(',') if x.strip()}
            if not ids or not ids<={c['id'] for c in cases}:raise SystemExit('Unknown or empty case IDs')
            chosen=[c for c in cases if c['id'] in ids]
        report={'selected_ids':[c['id'] for c in chosen],'fixture_clock':FIXED,'fixture_sha256':hashlib.sha256(raw).hexdigest(),
                'installed_ai_sha256':hashlib.sha256(Path(ai_module.__file__).read_bytes()).hexdigest(),
                'suite':'targeted' if args.ids else args.suite,'providers':{}}
        for provider in (['groq','gemini'] if args.provider=='both' else [args.provider]):
            cfg=replace(s,gemini_key='') if provider=='groq' else replace(s,groq_key='')
            key=cfg.groq_key if provider=='groq' else cfg.gemini_key
            if not key or key.startswith('ISI_'):
                report['providers'][provider]={'status':'not_configured','planned':len(chosen)}
                print(provider.upper(),': NOT CONFIGURED',flush=True);continue
            bot=ai_module.AI(cfg)
            rows=[];consecutive=0
            for i,c in enumerate(chosen):
                if consecutive>=args.stop_after_errors:
                    rows.append({'id':c['id'],'group':c['group'],'status':'not_attempted','actual_action':None,
                                 'expected_actions':c['actions'],'failed_fields':['unscored'],'latency_ms':None,'critical':bool(c.get('critical'))})
                    continue
                start=time.monotonic();action=None
                try:
                    answer=bot.understand(c['text'],c.get('history',[]),c.get('draft'))
                    ok,fields=score(c,answer)
                    action=answer.get('action')
                    status='pass' if ok else 'mismatch'
                except Exception:
                    status='provider_or_runtime_error';fields=['unscored']
                ms=round((time.monotonic()-start)*1000)
                row={'id':c['id'],'group':c['group'],'status':status,'actual_action':action if action in ai_module.ACTIONS else None,
                     'expected_actions':c['actions'],'failed_fields':fields,'latency_ms':ms,'critical':bool(c.get('critical'))}
                rows.append(row)
                print(provider.upper(),c['id'],status.upper(),ms,'ms',','.join(fields),flush=True)
                consecutive=consecutive+1 if status=='provider_or_runtime_error' else 0
                if i+1<len(chosen) and consecutive<args.stop_after_errors:time.sleep(args.delay)
            n=len(rows);passed=sum(r['status']=='pass' for r in rows);errors=sum(r['status']=='provider_or_runtime_error' for r in rows)
            critical=[r['id'] for r in rows if r['critical'] and r['status']!='pass']
            skipped=sum(r['status']=='not_attempted' for r in rows)
            scored=[r['latency_ms'] for r in rows if r['status'] in ('pass','mismatch')]
            report['providers'][provider]={'status':'measured','planned':n,'passed':passed,'mismatched':n-passed-errors-skipped,
                    'errors':errors,'not_attempted':skipped,'accuracy_on_scored':round(100*passed/len(scored),2) if scored else None,'pass_percent':round(100*passed/n,2),'critical_not_passed':critical,
                    'median_successful_response_ms':round(statistics.median(scored)) if scored else None,'cases':rows}
            print(f'{provider.upper()} RESULT: {passed}/{n} PASS; {errors} ERROR; {skipped} NOT ATTEMPTED; {len(critical)} CRITICAL NOT PASSED',flush=True)
            # Persist after each provider so an interruption during the next
            # provider does not erase the completed provider results.
            report_file.seek(0);json.dump(report,report_file,indent=2,ensure_ascii=False);report_file.truncate();report_file.flush()
        report_file.seek(0);json.dump(report,report_file,indent=2,ensure_ascii=False);report_file.truncate()
    print('R9 BENCHMARK REPORT:',args.output)
    print('Synthetic prompts, live providers; no production data or business operations. No automatic provider switch.')

if __name__=='__main__':main()
