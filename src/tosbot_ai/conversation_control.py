"""Bounded dialogue controls shared by private and trusted group.

Only clearly expressed reminder schedules are handled deterministically.
Other language remains with the existing AI NLU. No guessed time, no writes
from greetings or bare confirmations, no global mutable pending chat.
"""
import re
from datetime import datetime,date,timedelta
from . import reminder_manager as reminders

GREETING=re.compile(r'(?i)^(?:halo|hai|hello|hi|pagi|selamat (?:pagi|siang|sore|malam)|sugeng (?:enjing|sonten)|assalamualaikum|test|tes|ping bot)[ !.?]*$')
CANCEL=re.compile(r'(?i)^(?:/batal|/cancel|batal|batalkan|jangan jadi|ora dadi|mboten dados)[ !.]*$')
SAVE=re.compile(r'(?i)^(?:simpan|save)[ !.]*$')
CLOCK=r'(?:(?:jam|pukul|pkl)\s*\.?\s*)?(\d{1,2})(?:[.:](\d{2}))?(?:\s*(pagi|siang|sore|malam|wib))?'
DATE=r'(?:tanggal\s+)?(\d{1,2})\s+(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\s+(\d{4})'
MONTHS='januari februari maret april mei juni juli agustus september oktober november desember'.split()
START=r'(?:tolong\s+)?(?:buat(?:kan)?\s+(?:pengingat|reminder)|ingatkan(?:\s+saya)?|ingetin(?:\s+saya)?)\s+'
TTL=300

def clock(raw):
    raw=raw.strip().casefold()
    m=re.fullmatch(CLOCK,raw)
    if not m:return None
    if not (m[2] or m[3] or re.match(r'^(jam|pukul|pkl)\b',raw)):return None
    h,minute,part=int(m[1]),int(m[2] or 0),m[3]
    if minute>59 or h>23:raise ValueError('Jam tidak valid.')
    if part in ('pagi','siang','sore','malam'):
        if h==0 or h>12:raise ValueError('Jam dan keterangan waktu tidak sesuai. Gunakan format 24 jam.')
        if part=='pagi' and h==12:raise ValueError('Jam 12 pagi ambigu; gunakan 00.00 atau 12.00.')
        if part in ('siang','sore','malam') and h<12:
            if part=='siang' and h>3:raise ValueError('Jam siang ambigu; gunakan format 24 jam.')
            if part=='malam' and h<6:raise ValueError('Jam malam ambigu; gunakan format 24 jam.')
            h+=12
        if part in ('sore','malam') and h==12:raise ValueError('Jam 12 ambigu; gunakan format 24 jam.')
    return h,minute

def date_part(raw,now):
    low=raw.strip().casefold()
    if low=='besok':return now.date()+timedelta(days=1)
    if low=='hari ini':return now.date()
    if low=='lusa':return now.date()+timedelta(days=2)
    m=re.fullmatch(DATE,low)
    if m:return date(int(m[3]),MONTHS.index(m[2])+1,int(m[1]))
    if re.fullmatch(r'(?:tanggal\s+)?\d{4}-\d{2}-\d{2}',low):
        return date.fromisoformat(low.split()[-1])
    return None

def explicit(text,now):
    """Only grammar with explicit date and 'untuk' title; no inferred dates."""
    m=re.fullmatch(START+r'(.+?)\s+untuk\s+(.+)',text.strip(),re.I|re.S)
    if not m:return None
    schedule,title=m[1].strip(),m[2].strip()
    # Avoid treating recurrence, edits or unrelated phrases as the supported grammar.
    if not title or len(title)>250:return None
    dpat=r'(?:'+DATE+r'|(?:tanggal\s+)?\d{4}-\d{2}-\d{2}|besok|hari ini|lusa)'
    # Use a noncapturing date wrapper and named outer groups only.
    match=re.fullmatch(r'(?P<day>'+dpat+r')(?:\s+(?P<time>'+CLOCK+r'))?',schedule,re.I)
    if not match:return None
    day=date_part(match['day'],now)
    if day is None:return None
    tm=clock(match['time']) if match['time'] else None
    if match['time'] and tm is None:raise ValueError('Sebutkan jam secara jelas, misalnya jam 09.00.')
    return {'date':day.isoformat(),'title':title,'time':tm}

def _key(engine):
    actor,topic=getattr(engine,'_dialog_scope',(engine.s.owner_id,0))
    return 'r13_reminder_pending_'+str(actor)+'_'+str(topic or 0)

def clear(engine):
    engine._set_state(_key(engine),None)

def short_control(text):
    return bool(GREETING.fullmatch(text) or CANCEL.fullmatch(text) or SAVE.fullmatch(text)
                or re.fullmatch(CLOCK,text.strip(),re.I))

def reminder_turn(engine,text):
    now=datetime.now(engine.s.tz)
    key=_key(engine)
    pending=engine._get_state(key)
    if not isinstance(pending,dict) or pending.get('expires',0)<now.timestamp():
        pending=None
    try:
        data=explicit(text,now)
        if data is None:
            if not pending and engine.db.get_draft(engine.s.owner_id):return None
            tm=clock(text)
            if tm is None:
                # New topic invalidates a previous incomplete schedule, not saved reminders.
                if pending:clear(engine)
                return None
            if not pending:return 'Jam tersebut untuk pengingat apa? Sebutkan kegiatan dan tanggal. Tidak ada pengingat baru.'
            data={'date':pending['date'],'title':pending['title'],'time':tm}
        if data['time'] is None:
            if date.fromisoformat(data['date'])<now.date():
                clear(engine);return 'Tanggal pengingat sudah lewat. Pilih tanggal dan jam ke depan.'
            engine._set_state(key,{'date':data['date'],'title':data['title'],'expires':now.timestamp()+TTL})
            return 'Jam berapa untuk '+data['title']+'? Balas misalnya 09.00. Belum tersimpan.'
        clear(engine)
        hour,minute=data['time']
        due=datetime.combine(date.fromisoformat(data['date']),datetime.min.time(),engine.s.tz).replace(hour=hour,minute=minute)
        return reminders.add(engine,{'title':data['title'],'due':due.isoformat(),'repeat':'once'})
    except (ValueError,OverflowError):
        clear(engine)
        return 'Tanggal atau jam tidak valid/ambigu. Gunakan tanggal lengkap dan jam 24 jam, misalnya jam 09.00. Tidak ada pengingat baru.'

def exact_time(text,d,tz):
    """Protect numeric clock supplied by user even in AI-parsed reminder requests.

    If exactly one explicit clock occurs, replace the model's hour/minute,
    preserving its date unless a clear calendar date is present. Ambiguous
    multiple clocks or unsupported time qualifiers are rejected, not guessed.
    """
    matches=list(re.finditer(r'(?i)\b(?:jam|pukul|pkl)\s*\.?\s*\d{1,2}(?:[.:]\d{2})?(?:\s*(?:pagi|siang|sore|malam|wib)\b)?',text))
    matches=[m for m in matches if not re.search(r'\d\s*
    if len(matches)!=1:raise ValueError('Sebutkan satu jam pengingat yang jelas.')
    tm=clock(matches[0].group())
    if tm is None or not isinstance(d.get('due'),str):return d
    due=datetime.fromisoformat(d['due'].replace('Z','+00:00'))
    if due.tzinfo:due=due.astimezone(tz)
    else:due=due.replace(tzinfo=tz)
    # Explicit calendar date must not be shifted by the LLM.
    calendar=list(re.finditer(r'(?i)\b'+DATE+r'\b',text))
    if len(calendar)>1:raise ValueError('Sebutkan satu tanggal pengingat.')
    if calendar:
        day=date_part(calendar[0].group(),datetime.now(tz))
        due=datetime.combine(day,due.timetz())
    else:
        relative=re.search(r'(?i)\b(besok|hari ini|lusa)\b',text)
        if relative:due=datetime.combine(date_part(relative[0],datetime.now(tz)),due.timetz())
    return {**d,'due':due.replace(hour=tm[0],minute=tm[1],second=0,microsecond=0).isoformat()}
,text[:m.start()])]
    if not matches:return d
    if len(matches)!=1:raise ValueError('Sebutkan satu jam pengingat yang jelas.')
    tm=clock(matches[0].group())
    if tm is None or not isinstance(d.get('due'),str):return d
    due=datetime.fromisoformat(d['due'].replace('Z','+00:00'))
    if due.tzinfo:due=due.astimezone(tz)
    else:due=due.replace(tzinfo=tz)
    # Explicit calendar date must not be shifted by the LLM.
    calendar=list(re.finditer(r'(?i)\b'+DATE+r'\b',text))
    if len(calendar)>1:raise ValueError('Sebutkan satu tanggal pengingat.')
    if calendar:
        day=date_part(calendar[0].group(),datetime.now(tz))
        due=datetime.combine(day,due.timetz())
    return {**d,'due':due.replace(hour=tm[0],minute=tm[1],second=0,microsecond=0).isoformat()}
