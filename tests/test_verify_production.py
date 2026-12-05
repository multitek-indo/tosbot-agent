import importlib.util
from pathlib import Path
from datetime import date
import sqlite3
import pytest

p=Path(__file__).resolve().parents[1]/'scripts'/'verify_production.py'
spec=importlib.util.spec_from_file_location('verify_production',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def test_independent_aggregate_and_restore(tmp_path):
    db=tmp_path/'fixture.sqlite3'
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE finances(id INTEGER,kind TEXT,amount INTEGER,ts INTEGER)')
        c.execute('CREATE TABLE finance_voids(finance_id INTEGER)')
        c.executemany('INSERT INTO finances VALUES(?,?,?,?)',[(1,'income',100,10),(2,'income',200,10),(3,'expense',30,10),(4,'income',999,20)])
        c.execute('INSERT INTO finance_voids VALUES(2)')
        assert m.finance_sum(c,'finances',0,20,True)==(100,30,2)
    m.verify_backup(db)
    d={'month':(100,30,2),'today':(50,20,1),'docs':(2,1,1),'jobs':(3,2,1),'customers':1}
    a={'outstanding':70,'overdue':10,'due_today':20,'unknown_matching_query':1,'review_count':0,'missing_tracked_count':0}
    f={'income':100,'expense':30,'difference':70,'count':2}
    b={'date':'2026-12-06','cash':{'today':{'income':50,'expense':20},'month':{'income':100,'expense':30}},'jobs':{'active':2},'receivables':a}
    docs={'count':2,'invoices':1,'offers':1}
    j={'jobs':3,'active_jobs':2,'completed_jobs':1,'customers':1}
    m.compare(d,(f,a,b,docs,j),date(2026,12,6))
    with pytest.raises(AssertionError):m.compare(d,({**f,'expense':31},a,b,docs,j),date(2026,12,6))
