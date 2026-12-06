from dataclasses import replace
from unittest.mock import Mock
import httpx
import pytest
from tosbot_ai import ai as m
from tosbot_ai.config import Settings

def fixture(monkeypatch):
    monkeypatch.setattr(m,'_RATE_LIMIT_UNTIL',{})
    cfg=replace(Settings.load(),groq_key='fixture-groq',gemini_key='fixture-gemini')
    req=httpx.Request('POST','https://example.invalid')
    def reply(code,content='',headers=None):
        return httpx.Response(code,request=req,headers=headers,json={'choices':[{'message':{'content':content}}]})
    client=Mock()
    client.__enter__=Mock(return_value=client)
    client.__exit__=Mock(return_value=False)
    monkeypatch.setattr(m.httpx,'Client',Mock(return_value=client))
    return cfg,client,reply

def test_rate_limit_shared_and_groq_recovers(monkeypatch):
    cfg,client,reply=fixture(monkeypatch)
    clock=[100.0];monkeypatch.setattr(m.time,'monotonic',lambda:clock[0])
    client.post.side_effect=[reply(429,headers={'Retry-After':'90'}),reply(200,'fallback'),reply(200,'fallback2'),reply(200,'primary')]
    a=m.AI(cfg)
    assert a._complete([])=='fallback'
    assert m.AI(cfg)._complete([])=='fallback2'
    assert client.post.call_count==3
    assert 'gemini' in client.post.call_args_list[2].kwargs['headers']['Authorization']
    clock[0]=191
    assert a._complete([])=='primary'
    assert client.post.call_count==4
    assert 'groq' in client.post.call_args.kwargs['headers']['Authorization']

def test_both_limited_no_repeated_calls(monkeypatch):
    cfg,client,reply=fixture(monkeypatch)
    client.post.side_effect=[reply(429),reply(429)]
    a=m.AI(cfg)
    for _ in range(2):
        with pytest.raises(RuntimeError,match='batas permintaan'):a._complete([])
    assert client.post.call_count==2

def test_clarification_not_repaired(monkeypatch):
    cfg,_,_=fixture(monkeypatch)
    a=m.AI(cfg)
    a._complete=Mock(return_value='{"action":"clarify","data":{},"ambiguity":"Jam berapa?"}')
    assert a.understand('Ingatkan besok untuk membuat invoice',[],None)['action']=='clarify'
    a._complete.assert_called_once()

def test_bad_header_defaults(monkeypatch):
    _,_,reply=fixture(monkeypatch)
    assert m._retry_seconds(reply(429,headers={'Retry-After':'bogus'}))==60
    assert m._retry_seconds(reply(429,headers={'Retry-After':'120'}))==120
