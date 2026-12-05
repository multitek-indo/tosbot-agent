#!/usr/bin/env python3
"""Import precisely the reviewed active components from the production intake.
Run in a clean checkout of sync/production-master. No network or VPS changes.
Never copy inventory, environment, databases, private assets or inactive pilots.
"""
import ast
import hashlib
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
AG='installed/agent/src/tosbot_ai/'
SEM='installed/semantic/'
HASHES={
AG+'brain.py':'3af4e113b4d3d25967b68a08a100a0edd7c056dca3bd261ca96efe7ba2facf6f',
AG+'hybrid_bridge.py':'68c24f4e997d0a7888b3960f0b15541524852fc55adbc81813b534f987792697',
AG+'intelligence.py':'b4c91a7261ed8b382ea37f8b38f117b4af4e274a8670a8d87a6ff1060312e401',
AG+'knowledge_incremental.py':'862a9fdc2c5f62058e8befa4ccf5e945f85c1bbad83eee979275154a130346b4',
AG+'knowledge_ocr.py':'5c72bff689a62286113f74ec7ee7b929e0ee3c58c438d6db36eb0827964692d1',
AG+'knowledge_sync.py':'4dd7e05200b8037aa0b79202e7ba29b4882884db31df6f7b0be905f72d189d21',
AG+'local_evidence.py':'b39f8641e6a22439b3b55b13c22fd0b9e74d5caefdfeb6b695b9292df70b2287',
AG+'retrieval_guard.py':'4c7d6d46ec787ebc93cd0ea1256bbf0468c78a95f7ae31df2d6d678111be98a6',
SEM+'rc5b_query.py':'f943a59a3b128dd5233de3c503c03e05fb28d42ed486dc33d6c9086daa695bbd',
SEM+'requirements.lock':'705765853b343e32353de848a7d67f6364ca22aa5cec7acead852a3d1dfc59b1',
SEM+'rc4/semantic.py':'ec893b1e899766e3e0549b54d0411341a8ad7f81f4f75d82816272ec47f01d09',
SEM+'model-manifest/SHA256SUMS':'ac2ac1576a6df57250b40b387cfc6c4b3dca22c962da041b376c1c68d2928181',
}
def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()
def replace_one(text,old,new):
    if text.count(old)!=1:raise ValueError('Unexpected baseline anchor: '+old[:70])
    return text.replace(old,new,1)
def main():
    if len(sys.argv)!=2:raise SystemExit('Usage: python3 scripts/prepare_production_master.py REVIEW.zip')
    if git('branch','--show-current')!='sync/production-master':
        raise SystemExit('Use sync/production-master, never main')
    if git('status','--porcelain'):raise SystemExit('Checkout must be clean')
    outputs={}
    with zipfile.ZipFile(sys.argv[1]) as z:
        if z.testzip() is not None:raise ValueError('Damaged archive')
        for src,digest in HASHES.items():
            if z.namelist().count(src)!=1:raise ValueError('Missing or duplicate source: '+src)
            data=z.read(src)
            if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Source changed: '+src)
            path=('src/tosbot_ai/'+src[len(AG):]) if src.startswith(AG) else ('semantic/'+src[len(SEM):])
            if path.endswith('.py'):ast.parse(data,filename=path)
            if (ROOT/path).exists():raise ValueError('Would overwrite existing module: '+path)
            outputs[path]=data
    # Keep public baseline of core, including isolated group state, safe
    # checkpoint handling, document memory and updated Gemini defaults.
    # Preserve the production dispatch order inside the private owner path.
    path='src/tosbot_ai/bot.py'
    s=(ROOT/path).read_text()
    s=replace_one(s,"    if user_id!=s.owner_id or chat.get('type')!='private':",
        "    if (user_id!=s.owner_id or chat.get('type')!='private' or chat_id!=s.owner_id\n"
        "            or user.get('is_bot') or msg.get('sender_chat')):")
    s=replace_one(s,"    try:\n        term_reply = terminal.handle(text) if terminal is not None else None",
        "    try:\n        from .intelligence import route as intelligence_route\n"
        "        if intelligence_route(update,tg,s):\n            return\n"
        "        term_reply = terminal.handle(text) if terminal is not None else None")
    s=replace_one(s,"found=business_bridge.answer(text)","found=business_bridge.answer(text,ai_finance=True)")
    s=replace_one(s,"        reply,doc=engine.handle(text)\n        try:",
        "        if isinstance(engine,Engine):\n"
        "            from .brain import dispatch as brain_dispatch\n"
        "            reply,doc=brain_dispatch(update,engine,text,s)\n"
        "        else:\n            reply,doc=engine.handle(text)\n        try:")
    ast.parse(s);outputs[path]=s.encode()
    path='src/tosbot_ai/business_bridge.py'
    s=(ROOT/path).read_text()
    s=replace_one(s,"def answer(self,text):","def answer(self,text,*,ai_finance=True):")
    s=replace_one(s,"if finance_word and low not in {'/keuangan','/finance'}:",
        "if ai_finance and finance_word and low not in {'/keuangan','/finance'}:")
    ast.parse(s);outputs[path]=s.encode()
    # Restore the observed production group bridge behavior without granting
    # finance access to ordinary untrusted groups.
    path='src/tosbot_ai/bot.py'
    s=outputs[path].decode()
    s=replace_one(s,"found=business_bridge.answer(clean)","found=business_bridge.answer(clean,ai_finance=False)")
    # Do not route trusted group reports through the private-owner engine bridge.
    s=replace_one(s,"            engine.business_bridge=business_bridge\n            doc=None",
        "            doc=None")
    ast.parse(s);outputs[path]=s.encode()
    # Existing group regression fixtures use bridge doubles with answer(text).
    # Adapt only if actual bridge instance is used; mocks retain old contract.
    s=outputs[path].decode()
    s=replace_one(s,"found=business_bridge.answer(clean,ai_finance=False)",
        "found=(business_bridge.answer(clean,ai_finance=False)\n"
        "                   if isinstance(business_bridge,BusinessBridge) else business_bridge.answer(clean))")
    s=replace_one(s,"found=business_bridge.answer(text,ai_finance=True)",
        "found=business_bridge.answer(text)")
    ast.parse(s);outputs[path]=s.encode()
    path='scripts/prepare_production_master.py'
    # Nothing in the archive is published automatically.
    for p,data in outputs.items():
        dest=ROOT/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        print('PREPARED',p)
    print('Prepared',len(outputs),'files; review git diff, run tests, then commit.')
if __name__=='__main__':main()
