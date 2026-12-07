"""Persistent reminder recurrence and chat-scoped Telegram actions."""
from __future__ import annotations
import re,time,logging
from datetime import datetime,timedelta

LOG=logging.getLogger(__name__)
REPEAT={'once':'Sekali','daily':'Setiap hari','weekly':'Setiap minggu'}
LIST={'/pengingat','/reminders','daftar pengingat','lihat pengingat','pengingat saya','apa saja pengingat saya?'}
DOMAIN=re.compile(r'(?i)\b(?:ingatkan|pengingat|reminder|snooze)\b')
PAGE=5

class ReminderMessage(str):
    def __new__(cls,text,keyboard):
        obj=super().__new__(cls,text)
        obj.keyboard=keyboard
        return obj

def is_reminder_request(text):
    return bool(DOMAIN.search(text))

def ensure(db):
    with db.db:
        db.db.execute("""CREATE TABLE IF NOT EXISTS reminder_rules (
            reminder_id INTEGER PRIMARY KEY, repeat_kind TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 0)""")
    return db.db

def stamp(ts,tz):
    return datetime.fromtimestamp(ts,tz).strftime('%d/%m/%Y %H:%M WIB')

def button(label,action,rid,rev):
    return {'text':label,'callback_data':f'rem:{action}:{rid}:{rev}'}

def buttons(rid,rev):
    return [[button('Geser 30 menit','snooze',rid,rev),button('Geser 1 hari','tomorrow',rid,rev)],
            [button('Batalkan pengingat','cancel',rid,rev)]]

def add(engine,d):
    title=d.get('title')
    if not isinstance(title,str) or not title.strip():return 'Apa yang ingin saya ingatkan?'
    title=title.strip()[:250]
    raw=d.get('due')
    if not isinstance(raw,str) or not raw.strip():return 'Jam berapa pengingatnya? Contoh: besok jam 09.00.'
    repeat=d.get('repeat','once')
    if not isinstance(repeat,str) or repeat not in REPEAT:return 'Pengulangan tersedia: sekali, setiap hari, atau setiap minggu.'
    try:
        due=datetime.fromisoformat(raw.strip().replace('Z','+00:00'))
        if due.tzinfo is None:due=due.replace(tzinfo=engine.s.tz)
        ts=int(due.timestamp())
    except (ValueError,OverflowError,OSError):return 'Tanggal atau jam kurang jelas. Contoh: besok jam 09.00.'
    now=int(time.time())
    if ts<now+15:return 'Waktu pengingat sudah lewat. Pilih tanggal dan jam ke depan.'
    if ts>now+10*365*86400:return 'Tanggal pengingat terlalu jauh.'
    con=ensure(engine.db);owner=engine.s.owner_id
    with con:
        con.execute('BEGIN IMMEDIATE')
        old=con.execute("""SELECT r.id,COALESCE(m.revision,0) revision FROM reminders r
            LEFT JOIN reminder_rules m ON m.reminder_id=r.id
            WHERE r.owner=? AND r.title=? AND r.due=? AND r.state='pending'
            AND COALESCE(m.repeat_kind,'once')=? LIMIT 1""",(owner,title,ts,repeat)).fetchone()
        if old:rid,rev=old['id'],old['revision']
        else:
            rid=con.execute("INSERT INTO reminders(owner,title,due,created_at) VALUES(?,?,?,?)",
                (owner,title,ts,now)).lastrowid
            rev=0
            con.execute('INSERT INTO reminder_rules VALUES(?,?,?)',(rid,repeat,rev))
    return ReminderMessage(f'⏰ Pengingat tersimpan:\n{title}\n{stamp(ts,engine.s.tz)}\n{REPEAT[repeat]}\nSudah tersimpan; tidak perlu menekan Simpan. Tombol Geser mengubah jadwal.',buttons(rid,rev))

def list_active(db,owner,tz,offset=0):
    con=ensure(db)
    n=con.execute("SELECT COUNT(*) FROM reminders WHERE owner=? AND state IN ('pending','uncertain')",(owner,)).fetchone()[0]
    if not n:return 'Belum ada pengingat aktif.'
    offset=max(0,min(offset,((n-1)//PAGE)*PAGE))
    rows=con.execute("""SELECT r.*,COALESCE(m.repeat_kind,'once') repeat_kind,COALESCE(m.revision,0) revision
        FROM reminders r LEFT JOIN reminder_rules m ON m.reminder_id=r.id
        WHERE r.owner=? AND r.state IN ('pending','uncertain') ORDER BY r.due,r.id LIMIT ? OFFSET ?""",(owner,PAGE,offset)).fetchall()
    lines=[f'⏰ Pengingat aktif ({offset+1}–{offset+len(rows)} dari {n}):']
    keyboard=[]
    for i,r in enumerate(rows,offset+1):
        lines.append(f"{i}. {r['title']}\n{stamp(r['due'],tz)} · {REPEAT.get(r['repeat_kind'],'Tidak diketahui')}"+(' · Pengiriman belum terkonfirmasi' if r['state']=='uncertain' else ''))
        keyboard.append([button(f'{i}. Geser 30m','snooze',r['id'],r['revision']),
                         button(f'{i}. Geser 1 hari','tomorrow',r['id'],r['revision']),
                         button(f'{i}. Batal','cancel',r['id'],r['revision'])])
    nav=[]
    if offset:nav.append({'text':'Sebelumnya','callback_data':f'rem:list:{offset-PAGE}'})
    if offset+len(rows)<n:nav.append({'text':'Berikutnya','callback_data':f'rem:list:{offset+PAGE}'})
    if nav:keyboard.append(nav)
    return ReminderMessage('\n\n'.join(lines),keyboard)

def act(db,owner,tz,data,now=None):
    now=int(time.time() if now is None else now)
    page=re.fullmatch(r'rem:list:(\d{1,8})',data)
    if page:return list_active(db,owner,tz,int(page[1]))
    m=re.fullmatch(r'rem:(again|snooze|tomorrow|cancel):(\d{1,18}):(\d{1,18})',data)
    if not m:return 'Tombol pengingat tidak berlaku.'
    action,rid,rev=m[1],int(m[2]),int(m[3])
    con=ensure(db)
    with con:
        con.execute('BEGIN IMMEDIATE')
        r=con.execute("""SELECT r.*,COALESCE(m.repeat_kind,'once') repeat_kind,COALESCE(m.revision,0) revision
            FROM reminders r LEFT JOIN reminder_rules m ON m.reminder_id=r.id
            WHERE r.owner=? AND r.id=?""",(owner,rid)).fetchone()
        if not r or r['revision']!=rev or r['state'] not in ('pending','uncertain','sent'):
            return 'Pengingat sudah berubah atau tombol tidak berlaku. Ketik daftar pengingat.'
        if r['state']=='sent' and action=='cancel':return 'Pengingat ini sudah dikirim.'
        repeat=r['repeat_kind']
        if action=='again':
            if repeat not in ('daily','weekly') or r['state']!='pending':
                return 'Tombol pengingat tambahan tidak berlaku.'
            due=now+1800
            child=con.execute("INSERT INTO reminders(owner,title,due,created_at) VALUES(?,?,?,?)",
                (owner,r['title'],due,now)).lastrowid
            con.execute('INSERT INTO reminder_rules VALUES(?,?,0)',(child,'once'))
            # Consume this occurrence's button; leave the recurring due unchanged.
            con.execute('INSERT OR REPLACE INTO reminder_rules VALUES(?,?,?)',(rid,repeat,rev+1))
            return ReminderMessage(f"Pengingat tambahan tersimpan:\n{r['title']}\n{stamp(due,tz)}\nJadwal rutin tidak berubah.",buttons(child,0))
        if action=='cancel':
            con.execute("UPDATE reminders SET state='cancelled' WHERE id=?",(rid,))
            con.execute('INSERT OR REPLACE INTO reminder_rules VALUES(?,?,?)',(rid,repeat,rev+1))
            return 'Pengingat dibatalkan: '+r['title']
        if action=='snooze':due=max(now,r['due'])+1800
        else:
            old=datetime.fromtimestamp(r['due'],tz)
            next_day=max(old.date()+timedelta(days=1),datetime.fromtimestamp(now,tz).date()+timedelta(days=1))
            due=int(datetime.combine(next_day,old.timetz()).timestamp())
        con.execute("UPDATE reminders SET due=?,state='pending' WHERE id=?",(due,rid))
        con.execute('INSERT OR REPLACE INTO reminder_rules VALUES(?,?,?)',(rid,repeat,rev+1))
    text=f"⏰ Jadwal diubah:\n{r['title']}\n{stamp(due,tz)}\n{REPEAT[repeat]}"
    text+='\nPerubahan sudah tersimpan; tidak perlu menekan Simpan.'
    if repeat!='once':text+='\nPengulangan selanjutnya mengikuti jadwal baru.'
    return ReminderMessage(text,buttons(rid,rev+1))

def deliver_due(db,tg,tz,now=None):
    now=int(time.time() if now is None else now)
    con=ensure(db)
    ids=[r[0] for r in con.execute("SELECT id FROM reminders WHERE state='pending' AND due<=? ORDER BY due,id LIMIT 30",(now,))]
    for rid in ids:
        with con:
            con.execute('BEGIN IMMEDIATE')
            r=con.execute("""SELECT r.*,COALESCE(m.repeat_kind,'once') repeat_kind,COALESCE(m.revision,0) revision
                FROM reminders r LEFT JOIN reminder_rules m ON m.reminder_id=r.id
                WHERE r.id=? AND r.state='pending' AND r.due<=?""",(rid,now)).fetchone()
            if not r:continue
            rev=r['revision']+1;repeat=r['repeat_kind']
            if repeat in ('daily','weekly'):
                days=1 if repeat=='daily' else 7
                old=datetime.fromtimestamp(r['due'],tz)
                current=datetime.fromtimestamp(now,tz)
                steps=max(1,(current.date()-old.date()).days//days)
                nxt=old+timedelta(days=days*steps)
                if nxt.timestamp()<=now:nxt+=timedelta(days=days)
                con.execute('UPDATE reminders SET due=? WHERE id=?',(int(nxt.timestamp()),rid))
                keyboard=[[button('Ingatkan lagi 30 menit','again',rid,rev)],
                          [button('Batalkan pengulangan','cancel',rid,rev),{'text':'Kelola jadwal','callback_data':'rem:list:0'}]]
                suffix='\nJadwal berikutnya: '+stamp(nxt.timestamp(),tz)
            else:
                con.execute("UPDATE reminders SET state='uncertain' WHERE id=?",(rid,))
                keyboard=[[button('Ingatkan lagi 30 menit','snooze',rid,rev)]]
                suffix=''
            con.execute('INSERT OR REPLACE INTO reminder_rules VALUES(?,?,?)',(rid,repeat,rev))
        try:
            tg.say(r['owner'],f"⏰ Pengingat TosBot:\n{r['title']}\nWaktu: {stamp(r['due'],tz)}"+suffix,reply_markup={'inline_keyboard':keyboard})
        except Exception:
            LOG.warning('reminder delivery unconfirmed; no automatic duplicate retry')
            continue
        if repeat=='once':
            with con:
                con.execute("""UPDATE reminders SET state='sent' WHERE id=? AND state='uncertain'
                    AND EXISTS(SELECT 1 FROM reminder_rules WHERE reminder_id=? AND revision=?)""",(rid,rid,rev))
