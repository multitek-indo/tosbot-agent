"""Synthetic tests for active production extensions, no real credentials."""
import importlib.util
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from tosbot_ai import brain,intelligence,hybrid_bridge,knowledge_ocr,knowledge_incremental,knowledge_sync,local_evidence,retrieval_guard
from tosbot_ai.storage import Store

def test_owner_routing_and_draft_bank(tmp_path):
    owner=10
    store=Store(tmp_path/'drafts.sqlite3')
    try:
        old={'type':'invoice','customer':'Example'}
        store.save_draft(owner,old)
        engine=SimpleNamespace(db=store,s=SimpleNamespace(owner_id=owner),handle=Mock(return_value=('ok',None)))
        bank=brain.DraftBank(engine)
        key=bank.swap(old,None,park_only=True)
        assert store.get_draft(owner) is None and bank.list()[key]['draft']==old
        bank.swap(None,old,restore=key)
        assert store.get_draft(owner)==old
        u={'message':{'chat':{'type':'private','id':owner},'from':{'id':owner}}}
        assert brain.dispatch(u,engine,'laporan keuangan Desember 2026',engine.s)==('ok',None)
        u['message']['chat']['type']='group'
        assert brain.dispatch(u,engine,'laporan keuangan',engine.s)[0]=='Akses tidak diizinkan.'
        assert engine.handle.call_count==1
    finally:store.db.close()

def test_private_memory_and_finance_classification(tmp_path):
    c=intelligence.DEFAULT|{'enabled':True}
    assert 'tersimpan' in intelligence.handle('save','test | sample',10,None,c,tmp_path)
    assert 'sample' in intelligence.handle('recall','test',10,None,c,tmp_path)
    assert 'sample' not in intelligence.handle('recall','test',11,None,c,tmp_path)
    assert intelligence.classify('berkan saya pdf ringkasan keuangan di bulan desember 2026') is None
    assert retrieval_guard.SECRET.search('password')

def test_semantic_stale_vector_invalidation(tmp_path):
    p=Path(__file__).resolve().parents[1]/'semantic/rc4/semantic.py'
    spec=importlib.util.spec_from_file_location('semantic_test',p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    c=sqlite3.connect(tmp_path/'src.sqlite3')
    try:
        c.execute('CREATE TABLE chunks(path,page,body)')
        c.execute("INSERT INTO chunks VALUES('manual','1','test')");c.commit()
        with m.store(tmp_path/'vec.sqlite3') as d:
            total,jobs=m.reconcile(c,d,'src','model')
            assert total==1 and len(jobs)==1
            d.execute('INSERT INTO vectors VALUES(?,?,?)',(jobs[0][0],jobs[0][1],b'test'));d.commit()
            assert m.reconcile(c,d,'src','model')[1]==[]
            c.execute("UPDATE chunks SET body='changed'");c.commit()
            assert len(m.reconcile(c,d,'src','model')[1])==1
            assert d.execute('SELECT count(*) FROM vectors').fetchone()[0]==0
    finally:c.close()

def test_private_bot_dispatch_and_acl():
    from tosbot_ai.engine import Engine
    from tosbot_ai.bot import process_update
    owner=10
    settings=SimpleNamespace(owner_id=owner)
    engine=object.__new__(Engine)
    engine.s=settings
    engine.handle=Mock(return_value=('finance answer',None))
    tg=Mock()
    prompt='bagaimana rincian keuangan Desember 2026?'
    msg={'message_id':1,'text':prompt,'chat':{'type':'private','id':owner},'from':{'id':owner}}
    process_update({'message':msg},tg,engine,settings)
    engine.handle.assert_called_once_with(prompt)
    tg.say.assert_called_once_with(owner,'finance answer')
    for bad in ({**msg,'from':{'id':11}},
                {**msg,'chat':{'type':'private','id':11}},
                {**msg,'from':{'id':owner,'is_bot':True}},
                {**msg,'sender_chat':{'id':11}}):
        process_update({'message':bad},tg,engine,settings)
    assert engine.handle.call_count==1 and tg.say.call_count==1
