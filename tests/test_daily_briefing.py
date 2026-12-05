from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import Mock
from tosbot_ai.storage import Store
from tosbot_ai.daily_briefing import build_briefing,control,tick

TZ=ZoneInfo('Asia/Jakarta')

def test_briefing_and_schedule(tmp_path):
    db=Store(tmp_path/'db.sqlite')
    now=datetime(2026,12,6,7,0,tzinfo=TZ)
    b=Mock();b.token='x'*48
    snap={'available':False,'age_seconds':None}
    b.get.return_value={'date':'2026-12-06','jobs':{'active':1,'today_count':1,'late_count':0,'unscheduled':0,'invalid_dates':0,
        'today':[{'id':1,'customer':'PT Example','machine':'JUKI','scheduled_date':'2026-12-06'}],'late':[]},
        'cash':{'today':{'income':100000,'expense':20000},'month':{'income':500000,'expense':200000},'snapshot':snap},
        'receivables':{'outstanding':300000,'due_today':100000,'overdue':0,'unknown_matching_query':2,'review_count':0,'missing_tracked_count':0,'snapshot':snap}}
    tg=Mock()
    try:
        db.add_reminder(55,'Owner reminder',int(now.timestamp())+120)
        db.add_reminder(99,'Other reminder',int(now.timestamp())+120)
        reply=build_briefing(db,55,b,now)
        assert 'Rp300.000' in reply and 'Owner reminder' in reply and 'Other reminder' not in reply
        assert 'Snapshot Telegram' in reply
        tick(db,55,b,tg,now)
        tg.say.assert_not_called()
        assert 'aktif' in control(db,55,'aktifkan ringkasan harian jam 07:00')
        tick(db,55,b,tg,now)
        tick(db,55,b,tg,now)
        tg.say.assert_called_once()
        assert 'terkirim' in control(db,55,'status ringkasan harian')
        assert 'dinonaktifkan' in control(db,55,'nonaktifkan ringkasan harian')
        assert control(db,55,'apa ringkasan harian?') is None
    finally:db.db.close()


def test_subscription_failure_does_not_claim_delivery(tmp_path):
    import httpx
    from tosbot_ai.daily_briefing import KEY
    db=Store(tmp_path/'retry.sqlite')
    now=datetime(2026,12,6,7,0,tzinfo=TZ)
    b=Mock();b.token='x'*48;b.get.side_effect=httpx.ConnectError('fixture')
    tg=Mock()
    try:
        control(db,55,'aktifkan ringkasan harian jam 07:00')
        tick(db,55,b,tg,now)
        tick(db,55,b,tg,now.replace(minute=1))
        b.get.assert_called_once()
        assert not db.get_kv(f'{KEY}:55').get('attempt_day')
        tick(db,55,b,tg,now.replace(minute=5))
        assert b.get.call_count==2
        tg.say.assert_not_called()
    finally:db.db.close()
