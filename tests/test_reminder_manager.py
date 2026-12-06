from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from types import SimpleNamespace
from unittest.mock import Mock
from tosbot_ai.storage import Store
from tosbot_ai import reminder_manager as rm

TZ=ZoneInfo('Asia/Jakarta')
def test_repeat_and_replay(tmp_path,monkeypatch):
    now=datetime(2026,12,7,8,tzinfo=TZ);ts=int(now.timestamp())
    monkeypatch.setattr(rm.time,'time',lambda:ts)
    db=Store(tmp_path/'db.sqlite')
    e=SimpleNamespace(db=db,s=SimpleNamespace(owner_id=55,tz=TZ))
    d={'title':'Follow up','due':(now+timedelta(hours=1)).isoformat(),'repeat':'weekly'}
    try:
        a=rm.add(e,d);b=rm.add(e,d)
        assert a.keyboard==b.keyboard
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==1
        cb=a.keyboard[0][0]['callback_data']
        assert 'tidak berlaku' in rm.act(db,99,TZ,cb,ts)
        changed=rm.act(db,55,TZ,cb,ts)
        assert 'Jadwal diubah' in changed
        assert 'sudah berubah' in rm.act(db,55,TZ,cb,ts)
        due=db.db.execute('SELECT due FROM reminders').fetchone()[0]
        assert due==ts+5400
        tg=Mock()
        rm.deliver_due(db,tg,TZ,due+86400*15)
        assert tg.say.call_count==1
        nxt=db.db.execute('SELECT due FROM reminders').fetchone()[0]
        assert nxt==due+86400*21
        rm.deliver_due(db,tg,TZ,due+86400*15)
        assert tg.say.call_count==1
        keyboard=tg.say.call_args.kwargs['reply_markup']['inline_keyboard']
        cb=keyboard[0][0]['callback_data']
        assert 'Jadwal rutin tidak berubah' in rm.act(db,55,TZ,cb,due+86400*15)
        assert 'sudah berubah' in rm.act(db,55,TZ,cb,due+86400*15)
        assert db.db.execute('SELECT due FROM reminders WHERE id=1').fetchone()[0]==nxt
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==2
        listing=rm.list_active(db,55,TZ)
        cancel=next(x['callback_data'] for row in listing.keyboard for x in row if x['callback_data'].startswith('rem:cancel:1:'))
        assert 'dibatalkan' in rm.act(db,55,TZ,cancel,due)
        assert db.db.execute('SELECT state FROM reminders WHERE id=1').fetchone()[0]=='cancelled'
    finally:db.db.close()

def test_legacy_uncertain_delivery_and_restart(tmp_path):
    path=tmp_path/'db.sqlite';db=Store(path)
    now=int(datetime(2026,12,7,8,tzinfo=TZ).timestamp())
    rid=db.add_reminder(55,'Legacy',now)
    tg=Mock();tg.say.side_effect=RuntimeError('ambiguous')
    rm.deliver_due(db,tg,TZ,now)
    assert db.db.execute('SELECT state FROM reminders WHERE id=?',(rid,)).fetchone()[0]=='uncertain'
    db.db.close()
    db=Store(path)
    try:
        rm.deliver_due(db,tg,TZ,now+60)
        assert tg.say.call_count==1
        listing=rm.list_active(db,55,TZ)
        assert 'belum terkonfirmasi' in listing
        cb=listing.keyboard[0][0]['callback_data']
        assert 'Jadwal diubah' in rm.act(db,55,TZ,cb,now+60)
        tg.say.side_effect=None
        rm.deliver_due(db,tg,TZ,now+1860)
        assert tg.say.call_count==2
        assert db.db.execute('SELECT state FROM reminders WHERE id=?',(rid,)).fetchone()[0]=='sent'
        cb=tg.say.call_args.kwargs['reply_markup']['inline_keyboard'][0][0]['callback_data']
        assert 'Jadwal diubah' in rm.act(db,55,TZ,cb,now+1860)
    finally:db.db.close()

def test_pagination_and_callback(tmp_path):
    from tosbot_ai.bot import process_update,_say_finance_aware
    db=Store(tmp_path/'db.sqlite');s=SimpleNamespace(owner_id=55,tz=TZ,groups_enabled=True,trusted_group_admin=True,allowed_group_ids=(-10099,))
    e=SimpleNamespace(db=db,s=s);tg=Mock()
    try:
        for i in range(7):db.add_reminder(55,'Task '+str(i),100+i)
        db.add_reminder(-10099,'Group task',100)
        reply=rm.list_active(db,55,TZ)
        assert 'dari 7' in reply and 'Group task' not in reply
        _say_finance_aware(tg,55,reply)
        assert tg.say.call_args.kwargs['reply_markup']['inline_keyboard']==reply.keyboard
        data=reply.keyboard[-1][0]['callback_data']
        def click(data,actor=55,chat=55):
            process_update({'callback_query':{'id':'cb','from':{'id':actor},'data':data,'message':{'message_id':1,
                'chat':{'id':chat,'type':'private' if chat>0 else 'supergroup'},'from':{'id':777,'is_bot':True}}}},tg,e,s,db=db,bot_user_id=777)
        click(data)
        assert '6–7 dari 7' in tg.call.call_args.args[1]['text']
        cancel=reply.keyboard[0][2]['callback_data']
        click(cancel,actor=99)
        assert db.db.execute("SELECT COUNT(*) FROM reminders WHERE state='cancelled'").fetchone()[0]==0
        click(cancel)
        assert db.db.execute("SELECT COUNT(*) FROM reminders WHERE state='cancelled'").fetchone()[0]==1
        gp=rm.list_active(db,-10099,TZ)
        click(gp.keyboard[0][2]['callback_data'],actor=99,chat=-10099)
        assert db.db.execute("SELECT COUNT(*) FROM reminders WHERE state='cancelled'").fetchone()[0]==2
    finally:db.db.close()


def test_reminder_with_invoice_context_never_edits_draft(tmp_path,monkeypatch):
    from tosbot_ai.config import Settings
    from tosbot_ai.engine import Engine
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'engine.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'docs'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    draft={'type':'invoice','customer':'Existing','items':[]}
    db.save_draft(s.owner_id,draft)
    due=(datetime.now(s.tz)+timedelta(days=1)).isoformat()
    try:
        e.ai.understand=Mock(return_value={'action':'reminder_add','data':{'title':'buat invoice PT Example','due':due,'repeat':'daily'}})
        reply,_=e.handle('Ingatkan setiap hari jam 9 untuk buat invoice PT Example')
        assert isinstance(reply,rm.ReminderMessage)
        assert db.get_draft(s.owner_id)==draft
        assert e.ai.understand.call_args.args[2] is None
        e.ai.understand.return_value={'action':'document_create','data':{'customer':'Wrong'}}
        reply,_=e.handle('Ingatkan saya buat invoice baru besok')
        assert 'Tidak ada dokumen' in reply
        assert db.get_draft(s.owner_id)==draft
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==1
    finally:db.db.close()


def test_missing_time_and_unrequested_reminder_do_not_write(tmp_path,monkeypatch):
    from tosbot_ai.config import Settings
    from tosbot_ai.engine import Engine
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'engine.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'docs'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    if e.flow:e.flow.close()
    e.flow=None
    draft={'type':'invoice','customer':'Existing','items':[]}
    db.save_draft(s.owner_id,draft)
    due=(datetime.now(s.tz)+timedelta(days=1)).isoformat()
    try:
        e.ai.understand=Mock(return_value={'action':'reminder_add','data':{'title':'buat invoice PT Example','due':due,'repeat':'once'}})
        reply,_=e.handle('Ingatkan besok untuk bikin invoice PT Example')
        assert 'Jam berapa' in reply
        assert db.get_draft(s.owner_id)==draft
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==0
        reply,_=e.handle('Rencana bayar invoice PT Example besok 1 juta, belum dibayar')
        assert 'hanya rencana' in reply
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==0
        assert db.db.execute('SELECT COUNT(*) FROM finance').fetchone()[0]==0
        assert db.get_draft(s.owner_id)==draft
    finally:db.db.close()
