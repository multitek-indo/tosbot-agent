import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tosbot_ai.finance_reports import report_params,run_report
from tosbot_ai.business_bridge import BusinessBridge
from tosbot_ai.bot import process_update
from tosbot_ai.engine import Engine


class Bridge(BusinessBridge):
    def __init__(self):super().__init__(token='x'*48);self.calls=[]
    def get(self,path,params=None):
        self.calls.append((path,params))
        return {'income':2800000,'expense':2300000,'difference':500000,'count':1,
                'filters':{'start_date':'2026-12-01','end_date':'2026-12-31'},
                'snapshot':{'available':True,'age_seconds':60},
                'rows':[{'ts':1796086800,'kind':'income','amount':2800000,
                         'category':'penjualan','note':'Jack A4S','source':'telegram'}]}
    def finance_pdf(self,params):
        self.calls.append(('pdf',params))
        return b'%PDF-1.4 test'


def test_ai_parameters_and_report(tmp_path):
    b=Bridge()
    text,p=run_report(b,{'period':'2026-12','detail':True},tmp_path)
    assert 'Rp500.000' in text and 'Jack A4S' in text and p is None
    assert b.calls[0][1]['scope']=='2026-12'
    text,p=run_report(b,{'period':'2026-12','format':'pdf','detail':False},tmp_path)
    assert p.read_bytes().startswith(b'%PDF') and b.calls[-1][1]['scope']=='2026-12'
    p.unlink()
    with pytest.raises(ValueError):report_params({'period':'2026-13'})
    with pytest.raises(ValueError):report_params({'period':'2026-12','start_date':'2026-12-01'})


def test_owner_natural_request_reaches_engine_and_unauthorized_does_not():
    b=Bridge()
    calls=[]
    class E:
        def handle(self,text):calls.append(text);return 'ok',None
    class T:
        def say(self,*args,**kwargs):pass
    settings=SimpleNamespace(owner_id=55)
    msg={'message_id':1,'chat':{'id':55,'type':'private'},'from':{'id':55},
         'text':'berkan saya pdf ringkasan keuangan di bulan desember 2026'}
    process_update({'message':msg},T(),E(),settings,business_bridge=b)
    assert calls==[msg['text']]
    process_update({'message':{**msg,'from':{'id':99}}},T(),E(),settings,business_bridge=b)
    assert len(calls)==1


def test_finance_nlu_does_not_get_preempted_by_bridge():
    b=Bridge()
    assert b.answer('bagaimana rincian keuangan di bulan desember 2026?') is None
    assert b.answer('berapa pengeluaran service bulan desember 2026?') is None
    assert b.answer('tolong catat pengeluaran bensin 50000') is None

def test_trusted_group_finance_uses_nlu_and_same_bridge(tmp_path,monkeypatch):
    from tosbot_ai.config import Settings
    from tosbot_ai.storage import Store
    from dataclasses import replace
    from unittest.mock import Mock
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'bot.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'documents'))
    s=replace(Settings.load(),groups_enabled=True,trusted_group_admin=True,allowed_group_ids=(-10099,))
    db=Store(s.db_path)
    group=Engine(replace(s,owner_id=-10099),db)
    if group.flow:group.flow.close()
    group.flow=None
    group.ai.understand=Mock(return_value={'action':'finance_report','data':{'period':'2026-11','kind':'expense','format':'text'}})
    b=Bridge();tg=Mock()
    routers={-10099:(Mock(handle=Mock(return_value=None)),group)}
    msg={'chat':{'type':'supergroup','id':-10099},'from':{'id':21},'message_id':1,'text':'@testbot berapa pengeluaran November 2026?'}
    try:
        process_update({'message':msg},tg,Mock(),s,group_assistant=object(),bot_username='testbot',db=db,trusted_routers=routers,business_bridge=b)
        assert b.calls[-1][1]['scope']=='2026-11'
        assert b.calls[-1][1]['kind']=='expense'
        assert group.ai.understand.call_count==1
    finally:db.db.close()


def test_explicit_finance_pdf_followup_preserves_filters(tmp_path,monkeypatch):
    from tosbot_ai.config import Settings
    from tosbot_ai.storage import Store
    from unittest.mock import Mock
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'bot.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'documents'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None;e.business_bridge=Bridge()
    e.ai.understand=Mock(return_value={'action':'finance_report','data':{'period':'2026-11','kind':'expense','format':'text'}})
    try:
        e.handle('rincian keuangan November 2026')
        text,p=e.handle('jadikan laporan keuangan tadi dalam bentuk PDF')
        assert p and p.read_bytes().startswith(b'%PDF')
        assert e.business_bridge.calls[-1][1]['scope']=='2026-11'
        assert e.business_bridge.calls[-1][1]['kind']=='expense'
        assert e.ai.understand.call_count==1
        p.unlink()
    finally:db.db.close()
