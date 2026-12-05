#!/usr/bin/env python3
"""Exercise staged local RC5D with synthetic finance data, no live providers."""
import os,tempfile
from pathlib import Path
from dataclasses import replace
from unittest.mock import Mock,patch
from tosbot_ai.config import Settings
from tosbot_ai.storage import Store
from tosbot_ai.engine import Engine
from tosbot_ai.business_bridge import BusinessBridge
from tosbot_ai.bot import process_update

class Bridge(BusinessBridge):
    def __init__(self):
        super().__init__(token='synthetic-'+'x'*40)
        self.calls=[]
    def get(self,path,params=None):
        self.calls.append((path,params))
        return {'income':0,'expense':200000,'difference':-200000,'count':1,
                'filters':{'start_date':'2026-11-01','end_date':'2026-11-30','kind':'expense'},
                'snapshot':{'available':True,'age_seconds':60},'rows':[]}
    def finance_pdf(self,params):
        self.calls.append(('pdf',params))
        return b'%PDF-1.4 synthetic'

with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{
    'TELEGRAM_OWNER_ID':'55','TOSBOT_DB_PATH':td+'/db.sqlite',
    'TOSBOT_OUTPUT_DIR':td+'/documents'},clear=True):
    s=replace(Settings.load(),groups_enabled=True,trusted_group_admin=True,allowed_group_ids=(-10099,))
    db=Store(s.db_path)
    b=Bridge(); tg=Mock(); owner=Engine(s,db); group=Engine(replace(s,owner_id=-10099),db)
    for e in (owner,group):
        if e.flow:e.flow.close()
        e.flow=None
        e.ai.understand=Mock(return_value={'action':'finance_report','data':{'period':'2026-11','kind':'expense','format':'text'}})
    owner.business_bridge=b
    try:
        assert '200.000' in owner.handle('rincian keuangan November 2026')[0]
        reply,p=owner.handle('jadikan laporan keuangan tadi dalam bentuk PDF')
        assert p and p.read_bytes().startswith(b'%PDF')
        p.unlink()
        assert b.calls[-1][1]['scope']=='2026-11' and b.calls[-1][1]['kind']=='expense'
        assert owner.ai.understand.call_count==1
        print('OWNER FINANCE CONTEXT: PASS')
        msg={'chat':{'type':'supergroup','id':-10099},'from':{'id':21},'message_id':1,'text':'@testbot berapa pengeluaran November 2026?'}
        routers={-10099:(Mock(handle=Mock(return_value=None)),group)}
        process_update({'message':msg},tg,owner,s,group_assistant=object(),bot_username='testbot',db=db,trusted_routers=routers,business_bridge=b)
        assert group.ai.understand.call_count==1
        assert b.calls[-1][1]['scope']=='2026-11' and b.calls[-1][1]['kind']=='expense'
        assert '200.000' in tg.say.call_args.args[1]
        print('TRUSTED GROUP FINANCE: PASS')
        assert 'bulat' in owner._finance_add({'kind':'expense','amount':True})
        assert 'bulat' in owner._finance_add({'kind':'expense','amount':1.5})
        print('INVALID NOMINAL REJECTED: PASS')
    finally:db.db.close()
