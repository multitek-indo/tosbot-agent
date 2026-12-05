from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
import re

from tosbot_ai.storage import Store
from tosbot_ai.finance_confirmation import prepare_finance,handle_finance_control
from tosbot_ai.finance_reports import freeze_report
from tosbot_ai.brain import dispatch

def fixture(tmp_path):
    db=Store(tmp_path/'test.sqlite')
    return SimpleNamespace(db=db,s=SimpleNamespace(owner_id=55,tz=ZoneInfo('Asia/Jakarta')))

def code_from(reply):
    return re.search(r'/konfirmasiuang ([0-9a-f]{8})',reply).group(1)

def count(e):
    return e.db.db.execute('SELECT COUNT(*) FROM finance').fetchone()[0]

def test_confirm_once_cancel_expiry_and_chat_scope(tmp_path):
    e=fixture(tmp_path)
    try:
        d={'kind':'expense','amount':50000,'category':'Bensin','date':'2026-11-30'}
        code=code_from(prepare_finance(e,d))
        assert count(e)==0
        assert code_from(prepare_finance(e,d))==code
        assert 'Masih ada' in prepare_finance(e,{**d,'amount':60000})
        assert handle_finance_control(e,'iya') is None
        other=SimpleNamespace(db=e.db,s=SimpleNamespace(owner_id=-10099,tz=e.s.tz))
        assert 'tidak ditemukan' in handle_finance_control(other,'/konfirmasiuang '+code)
        assert 'Tercatat' in handle_finance_control(e,'/konfirmasiuang '+code)
        assert count(e)==1
        assert 'sudah tercatat' in handle_finance_control(e,'/konfirmasiuang '+code)
        assert count(e)==1
        row=e.db.db.execute('SELECT * FROM finance').fetchone()
        assert row['amount']==50000 and datetime.fromtimestamp(row['ts'],e.s.tz).date().isoformat()=='2026-11-30'
        code=code_from(prepare_finance(e,d))
        assert 'dibatalkan' in handle_finance_control(e,'/bataluang '+code)
        assert 'kedaluwarsa' in handle_finance_control(e,'/konfirmasiuang '+code)
        code=code_from(prepare_finance(e,d))
        with e.db.db:e.db.db.execute('UPDATE finance_proposals SET created=0 WHERE code=?',(code,))
        assert 'kedaluwarsa' in handle_finance_control(e,'/konfirmasiuang '+code)
        assert count(e)==1
        assert 'bulat' in prepare_finance(e,{**d,'amount':True})
        assert 'bulat' in prepare_finance(e,{**d,'amount':50.5})
        assert 'Tanggal tidak valid' in prepare_finance(e,{**d,'date':'2026-02-30'})
        assert count(e)==1
    finally:e.db.db.close()

def test_freeze_relative_dates_and_filters():
    now=datetime(2026,12,31,23,59,tzinfo=ZoneInfo('Asia/Jakarta'))
    d=freeze_report({'period':'this_month','kind':'expense','category':'Transport'},now)
    assert d['period']=='2026-12' and d['category']=='Transport'
    d=freeze_report({'period':'today','kind':'income'},now)
    assert d['period']=='all' and d['start_date']==d['end_date']=='2026-12-31'

def test_explicit_document_negation_does_not_create(tmp_path):
    e=fixture(tmp_path)
    try:
        e.handle=Mock(return_value=('ok',None))
        e.db.save_draft(55,{'type':'invoice','customer':'Example'})
        update={'message':{'chat':{'type':'private','id':55},'from':{'id':55}}}
        answer,_=dispatch(update,e,'buat invoice PT ABC, tapi jangan dibuat sekarang',e.s)
        assert 'tidak dibuat' in answer
        assert e.db.get_draft(55)['customer']=='Example'
        e.handle.assert_not_called()
        dispatch(update,e,'konfirmasi transaksi aabbccdd',e.s)
        e.handle.assert_called_once_with('konfirmasi transaksi aabbccdd')
    finally:e.db.db.close()

def test_ai_finance_preview_not_write(tmp_path,monkeypatch):
    from tosbot_ai.config import Settings
    from tosbot_ai.engine import Engine
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'engine.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'docs'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    e.ai.understand=Mock(return_value={'action':'finance_add','data':{'kind':'expense','amount':50000,'note':'Bensin'}})
    try:
        answer,_=e.handle('catat pengeluaran bensin 50000')
        code=code_from(answer)
        assert count(e)==0
        assert 'Tercatat' in e.handle('/konfirmasiuang '+code)[0]
        assert count(e)==1
        assert 'sudah tercatat' in e.handle('/konfirmasiuang '+code)[0]
        assert e.ai.understand.call_count==1
        assert count(e)==1
    finally:db.db.close()
