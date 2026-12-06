import importlib.util,json
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'scripts'/'benchmark_nlu.py'
spec=importlib.util.spec_from_file_location('benchmark_nlu',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_score_strict_amount_nested_and_nullable():
    c={'actions':['document_create'],'fields':{'items.0.price':500000,'items.0.qty':None}}
    assert m.score(c,{'action':'document_create','data':{'items':[{'price':500000}]}})==(True,[])
    assert m.score(c,{'action':'document_create','data':{'items':[{'price':'500000','qty':1}]}})==(False,['items.0.price','items.0.qty'])
    assert not m.score(c,{'action':'finance_add','data':{}})[0]
    assert not m.equal(True,1)
    assert m.score({'actions':['reminder_add'],'fields':{'due':'2026-12-08T09:00:00'}},{'action':'reminder_add','data':{'due':'2026-12-08T02:00:00Z'}})[0]

def test_fixture_integrity():
    from tosbot_ai.ai import ACTIONS
    cases=json.loads((p.parent/'benchmark_nlu_cases.json').read_text())
    assert len(cases)==38
    assert len({c['id'] for c in cases})==len(cases)
    assert sum(bool(c.get('quick')) for c in cases)==13
    assert all(c['actions'] and set(c['actions'])<=ACTIONS for c in cases)
    assert all(c['text'] for c in cases)
