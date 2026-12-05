"""Read-only operational briefing and explicit private-owner daily subscription."""
from __future__ import annotations
import logging
import re
from datetime import datetime, timedelta
import httpx

LOG=logging.getLogger(__name__)
KEY='daily_briefing_v1'
SUBSCRIBE=re.compile(r'(?i)^(?:aktifkan|jadwalkan|kirim) (?:ringkasan|laporan) harian (?:setiap hari )?jam (\d{1,2})[.:](\d{2})$')
STOP={'nonaktifkan ringkasan harian','matikan ringkasan harian','hentikan ringkasan harian'}
STATUS={'status ringkasan harian','jadwal ringkasan harian'}
READ={'agenda hari ini','ringkasan bisnis hari ini','ringkasan harian','laporan bisnis hari ini','apa agenda hari ini?'}


def is_briefing_request(text):
    return bool(re.search(r'(?i)\b(?:agenda|ringkasan bisnis|ringkasan harian|laporan bisnis|laporan operasional)\b',text))


def _money(value):
    return ('-' if value<0 else '')+'Rp'+f'{abs(value):,}'.replace(',','.')


def _label(v,n=85):
    return ' '.join(str(v or '—').split())[:n]


def build_briefing(db,owner,bridge,now):
    r=bridge.get('briefing')
    if r['date']!=now.date().isoformat():raise ValueError('briefing date mismatch')
    j=r['jobs'];c=r['cash'];a=r['receivables']
    # Read pending reminders directly, without the legacy list's 15-row cap.
    tomorrow=(now+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    reminders=db.db.execute("SELECT id,title,due FROM reminders WHERE owner=? AND state='pending' AND due<? ORDER BY due,id",(owner,int(tomorrow.timestamp()))).fetchall()
    lines=[f"📋 Ringkasan bisnis — {r['date']} WIB",
        f"Servis aktif: {j['active']} | Jadwal hari ini: {j['today_count']} | Lewat jadwal: {j['late_count']}",
        f"Belum dijadwalkan: {j['unscheduled']} | Tanggal perlu diperiksa: {j['invalid_dates']}"]
    for title,key in [('Hari ini','today'),('Lewat jadwal kunjungan','late')]:
        if j[key]:
            lines.append(title+':')
            for row in j[key]:
                lines.append(f"#{row['id']} {_label(row['customer'],45)} — {_label(row['machine'],45)} ({row['scheduled_date']})")
            if j[key+'_count']>len(j[key]):lines.append('… daftar ringkas; total di atas mencakup semua tiket.')
    for label,key in [('Kas hari ini','today'),('Kas bulan ini','month')]:
        lines.append(f"{label}: masuk {_money(c[key]['income'])}, keluar {_money(c[key]['expense'])}")
    lines.extend([f"Piutang terlacak: {_money(a['outstanding'])}",
                  f"Jatuh tempo hari ini: {_money(a['due_today'])} | Terlambat: {_money(a['overdue'])}",
                  f"Invoice belum diverifikasi: {a['unknown_matching_query']}"])
    if a['review_count'] or a['missing_tracked_count']:
        lines.append('⚠️ Ada invoice dengan sumber berubah/tidak tersedia; tidak dimasukkan ke piutang terverifikasi.')
    if any(not s.get('available') or (s.get('age_seconds') or 0)>300 for s in (c['snapshot'],a['snapshot'])):
        lines.append('⚠️ Snapshot Telegram belum tersedia atau tidak terbaru; kas/piutang mungkin belum lengkap.')
    lines.append(f"Pengingat jatuh hari ini atau sebelumnya (chat ini): {len(reminders)}")
    for row in reminders[:5]:
        due=datetime.fromtimestamp(row['due'],now.tzinfo).strftime('%d/%m %H:%M')
        lines.append(f"#{row['id']} {due} — {_label(row['title'])}")
    if len(reminders)>5:lines.append('… masih ada pengingat lainnya.')
    return '\n'.join(lines)


def read_briefing(db,owner,bridge,now):
    if bridge is None or not bridge.token:return 'Ringkasan bisnis membutuhkan integrasi Dashboard aktif.'
    try:return build_briefing(db,owner,bridge,now)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,ConnectionError,OSError):
        return 'Data ringkasan belum dapat dibaca. Saya tidak akan menebak angka.'


def is_schedule_control(text):
    low=' '.join(text.casefold().strip().split())
    return bool(SUBSCRIBE.fullmatch(low) or low in STOP|STATUS)


def control(db,owner,text):
    """Called only after owner-private ACL. No implicit subscription via AI."""
    low=' '.join(text.casefold().strip().split())
    match=SUBSCRIBE.fullmatch(low)
    key=f'{KEY}:{owner}'
    if not match and low not in STOP|STATUS:return None
    old=db.get_kv(key,{}) or {}
    if low in STOP:
        db.set_kv(key,{**old,'enabled':False})
        return 'Ringkasan harian otomatis dinonaktifkan. Anda tetap dapat meminta ringkasan kapan saja.'
    if low in STATUS:
        if not old.get('enabled'):return 'Ringkasan harian otomatis belum aktif.'
        return f"Ringkasan harian aktif pukul {old['hour']:02d}:{old['minute']:02d} WIB. Status terakhir: {old.get('delivery','belum dikirim')}."
    h,m=map(int,match.groups())
    if not 0<=h<24 or not 0<=m<60:return 'Jam tidak valid. Contoh: aktifkan ringkasan harian jam 07:00.'
    db.set_kv(key,{**old,'enabled':True,'hour':h,'minute':m})
    return f'Ringkasan harian aktif setiap pukul {h:02d}:{m:02d} WIB, hanya di chat pribadi ini. Ketik nonaktifkan ringkasan harian untuk berhenti.'


def tick(db,owner,bridge,tg,now):
    key=f'{KEY}:{owner}'
    s=db.get_kv(key,{}) or {}
    if not s.get('enabled') or bridge is None or not bridge.token:return
    today=now.date().isoformat()
    # Only within 2 hours of the selected time. Do not flood after downtime.
    delay=now.hour*60+now.minute-(s['hour']*60+s['minute'])
    if not 0<=delay<120 or s.get('attempt_day')==today:return
    stamp=int(now.timestamp())
    if stamp-s.get('last_fetch_attempt',0)<300:return
    s['last_fetch_attempt']=stamp;db.set_kv(key,s)
    try:body=build_briefing(db,owner,bridge,now)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,ConnectionError,OSError):
        LOG.warning('daily briefing data unavailable; retry after five minutes');return
    # Persist before sending: if Telegram result is ambiguous or the process
    # crashes, don't retry that day's message and risk duplicates.
    s.update(attempt_day=today,delivery='pengiriman belum terkonfirmasi')
    db.set_kv(key,s)
    try:
        tg.say(owner,body)
    except Exception:
        LOG.warning('daily briefing delivery unconfirmed; no duplicate retry')
        return
    s['delivery']='terkirim '+today
    db.set_kv(key,s)
