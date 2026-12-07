from dataclasses import replace
from datetime import datetime,timedelta
from unittest.mock import Mock
from tosbot_ai.config import Settings
from tosbot_ai.storage import Store
from tosbot_ai.engine import Engine
from tosbot_ai.bot import process_update
from tosbot_ai import conversation_control as dialogue, nextcloud_search as nc

def make(tmp_path,monkeypatch):
    monkeypatch.setenv('TELEGRAM_OWNER_ID','55')
    monkeypatch.setenv('TELEGRAM_GROUPS_ENABLED','true')
    monkeypatch.setenv('TELEGRAM_TRUSTED_GROUP_ADMIN','true')
    monkeypatch.setenv('TELEGRAM_ALLOWED_GROUP_IDS','-10099')
    monkeypatch.setenv('TOSBOT_DB_PATH',str(tmp_path/'engine.sqlite'))
    monkeypatch.setenv('TOSBOT_OUTPUT_DIR',str(tmp_path/'docs'))
    s=Settings.load();db=Store(s.db_path);e=Engine(s,db)
    return s,db,e

def test_explicit_schedule_and_followup(tmp_path,monkeypatch):
    s,db,e=make(tmp_path,monkeypatch)
    e.ai.understand=Mock(side_effect=AssertionError('unexpected AI'))
    day=datetime.now(s.tz).date()+timedelta(days=2)
    try:
        reply,_=e.handle(f'Buatkan pengingat tanggal {day.isoformat()} jam 9 pagi untuk kirim penawaran mesin')
        assert '09:00 WIB' in reply and 'tersimpan' in reply
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==1
        reply,_=e.handle(f'Buatkan pengingat tanggal {day.isoformat()} untuk cek mesin')
        assert 'Jam berapa' in reply and 'Belum tersimpan' in reply
        reply,_=e.handle('09.00')
        assert '09:00 WIB' in reply
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==2
        reply,_=e.handle('09.00')
        assert 'Tidak ada pengingat baru' in reply
        assert 'tidak perlu' in e.handle('simpan')[0]
        assert 'sudah lewat' in e.handle('buatkan pengingat tanggal 1 desember 2000 jam 9 pagi untuk tes')[0]
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==2
        e.ai.understand.assert_not_called()
    finally:
        if e.flow:e.flow.close()
        db.db.close()

def test_cancel_and_greeting_restart_checkpoint(tmp_path,monkeypatch):
    s,db,e=make(tmp_path,monkeypatch)
    try:
        e._remember('Cari file mesin','Path directory mana?')
        e._set_state('pending_directory',{'operation':'list','path':None,'created_at':9999999999})
        e.directory_agent.run=Mock(side_effect=AssertionError('unexpected tool'))
        e.ai.understand=Mock(side_effect=AssertionError('unexpected AI'))
        assert 'Halo' in e.handle('test')[0]
        assert e._get_state('pending_directory') is None
        assert e._history()==[]
        e._remember('old','old')
        assert 'konteks' in e.handle('/batal')[0]
        assert e._history()==[]
        if e.flow:e.flow.close()
        e=Engine(s,db)
        assert e._history()==[]
        assert 'Halo' in e.handle('halo')[0]
    finally:
        if e.flow:e.flow.close()
        db.db.close()

def test_group_transcript_routes_and_scope(tmp_path,monkeypatch):
    s,db,owner=make(tmp_path,monkeypatch)
    group=Engine(replace(s,owner_id=-10099),db)
    group.ai.understand=Mock(side_effect=AssertionError('unexpected AI'))
    terminal=Mock();terminal.handle.return_value=None
    tg=Mock();assistant=Mock();bridge=Mock();bridge.answer.return_value=None
    monkeypatch.setattr(nc,'load',lambda:nc.Config('https://cloud.example.invalid','fixture','','fixture'))
    lookup=Mock(return_value=([],False));monkeypatch.setattr(nc,'search',lookup)
    def send(t,actor=77,topic=12,chat=-10099):
        process_update({'message':{'text':t,'chat':{'id':chat,'type':'supergroup'},'from':{'id':actor},
                        'message_id':5,'message_thread_id':topic}},tg,owner,s,group_assistant=assistant,
                        bot_username='fixturebot',db=db,trusted_routers={-10099:(terminal,group)},
                        bot_user_id=999,business_bridge=bridge)
        return tg.say.call_args.args[1] if tg.say.called else ''
    try:
        assert 'R13' in send('@fixturebot /routecheck')
        assert 'SEARCH merespons' in send('@fixturebot /nextcloudstatus')
        assert 'Tidak ditemukan' in send('@fixturebot Cari file JUKI')
        assert lookup.call_count==2
        terminal.handle.assert_not_called()
        assert 'Halo' in send('@fixturebot test')
        assert 'Halo' in send('@fixturebot halo')
        assert 'konteks' in send('@fixturebot /batal')
        assert 'Halo' in send('@fixturebot halo')
        day=datetime.now(s.tz).date()+timedelta(days=2)
        assert 'Jam berapa' in send(f'@fixturebot buatkan pengingat tanggal {day.isoformat()} untuk kirim dokumen')
        assert 'Tidak ada pengingat baru' in send('@fixturebot 09.00',actor=88)
        assert 'Tidak ada pengingat baru' in send('@fixturebot 09.00',topic=13)
        assert '09:00 WIB' in send('@fixturebot 09.00')
        assert db.db.execute('SELECT COUNT(*) FROM reminders WHERE owner=-10099').fetchone()[0]==1
        assert 'tidak perlu' in send('@fixturebot simpan')
        assert db.db.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]==1
        group.ai.understand.assert_not_called()
    finally:
        for e in (owner,group):
            if e.flow:e.flow.close()
        db.db.close()

def test_ai_numeric_clock_is_exact():
    from zoneinfo import ZoneInfo
    tz=ZoneInfo('Asia/Jakarta')
    d={'due':'2027-12-08T09:30:00','title':'Fixture'}
    out=dialogue.exact_time('Ingatkan tanggal 7 desember 2027 jam 9 pagi untuk kirim penawaran',d,tz)
    assert out['due']=='2027-12-07T09:00:00+07:00'
