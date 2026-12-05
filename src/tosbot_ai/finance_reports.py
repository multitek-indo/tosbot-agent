"""Validate AI-selected finance report arguments; never ask the model for totals."""
from __future__ import annotations
import re
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx


def finance_pdf_followup(text):
    # Only unambiguous conversion of a named previous finance report;
    # bare "buat PDF" retains the existing document confirmation workflow.
    return bool(re.search(r'(?i)\b(?:laporan|ringkasan|rincian)\s+keuangan\s+(?:yang\s+)?(?:tadi|terakhir|sebelumnya)\b',text)
                and re.search(r'(?i)\bpdf\b',text)
                and not re.search(r'(?i)\b(?:jangan|bukan|tidak|batal|ganti|ubah|kecuali|hari|bulan|tahun|minggu)\b|\d',text))


def report_params(d):
    period=d.get('period') or 'this_month'
    if not isinstance(period,str):
        raise ValueError('period')
    if period not in ('all','today','this_month') and not re.fullmatch(r'\d{4}-\d{2}',period):
        raise ValueError('period')
    if re.fullmatch(r'\d{4}-\d{2}',period):
        date.fromisoformat(period+'-01')
    params={'scope':'month' if period=='this_month' else period}
    for key in ('start_date','end_date','kind','category','source','q'):
        v=d.get(key)
        if v is None or v=='':
            continue
        if not isinstance(v,str) or len(v)>200:
            raise ValueError(key)
        if key in ('start_date','end_date'):
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',v):
                raise ValueError(key)
            date.fromisoformat(v)
        if key=='kind' and v not in ('income','expense'):
            raise ValueError(key)
        if key=='source' and v not in ('dashboard','telegram'):
            raise ValueError(key)
        params[key]=v
    if ('start_date' in params or 'end_date' in params) and period!='all':
        raise ValueError('conflicting dates')
    if params.get('start_date','') > params.get('end_date','9999-12-31'):
        raise ValueError('reversed dates')
    fmt=d.get('format') or 'text'
    detail=d.get('detail',False)
    if fmt not in ('text','pdf') or not isinstance(detail,bool):
        raise ValueError('format')
    return params,fmt,detail


def freeze_report(d, now):
    """Retain the absolute period selected at execution, not a moving relative label."""
    params,fmt,detail=report_params(d)
    result={k:v for k,v in params.items() if k!='scope'}
    scope=params['scope']
    if scope=='month':
        result['period']=now.strftime('%Y-%m')
    elif scope=='today':
        result.update(period='all',start_date=now.date().isoformat(),end_date=now.date().isoformat())
    else:
        result['period']=scope
    return {**result,'format':fmt,'detail':detail}


def run_report(bridge, d, out_dir):
    try:
        params,fmt,detail=report_params(d)
    except (ValueError,TypeError):
        return 'Periode atau filter laporan tidak valid. Sebutkan bulan/tahun atau rentang tanggal yang dimaksud.',None
    try:
        if fmt=='pdf':
            data=bridge.finance_pdf({**params,'detail':str(detail).lower()})
            folder=Path(out_dir)/'.finance-reports'
            folder.mkdir(mode=0o700,parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(prefix='laporan-keuangan-',suffix='.pdf',dir=folder,delete=False) as fp:
                fp.write(data)
                path=Path(fp.name)
            return '📄 Laporan keuangan sesuai filter Anda. Periksa periode dan status sinkronisasi di dalam PDF.',path
        r=bridge.get('finance',{**params,'limit':20})
        f=r['filters']
        label=(f"{f['start_date'] or 'awal data'} s.d. {f['end_date'] or 'akhir data'}"
               if f['start_date'] or f['end_date'] else 'seluruh periode')
        money=bridge.rupiah
        lines=[f'📊 Keuangan {label}',f"Pemasukan: {money(r['income'])}",
               f"Pengeluaran: {money(r['expense'])}",f"Selisih: {money(r['difference'])}",
               f"Jumlah transaksi: {r['count']}"]
        applied=', '.join(f'{k}: {f[k]}' for k in ('kind','category','source','q') if f.get(k))
        if applied:
            lines.append('Filter: '+applied)
        if detail:
            lines.append('\nRincian transaksi:')
            for x in r['rows']:
                dt=datetime.fromtimestamp(int(x['ts']),ZoneInfo('Asia/Jakarta')).strftime('%d/%m/%Y')
                kind='Masuk' if x['kind']=='income' else 'Keluar'
                lines.append(f"{dt} | {kind} | {money(x['amount'])} | {x['category']} | {str(x['note'])[:250]} | {x['source']}")
            if not r['count']:
                lines.append('Tidak ada transaksi yang cocok.')
            if r['count']>len(r['rows']):
                lines.append(f"Menampilkan {len(r['rows'])} dari {r['count']} transaksi. Minta PDF rincian untuk seluruh hasil filter.")
        snapshot=r['snapshot']
        if f.get('source')=='dashboard':
            lines.append('\nHanya transaksi Dashboard (filter sumber).')
        elif not snapshot.get('available'):
            lines.append('\n⚠️ Snapshot Telegram belum tersedia; angka Telegram belum tercakup.')
        else:
            age=int(snapshot.get('age_seconds') or 0)
            lines.append(f'\nSnapshot Telegram {age//60} menit lalu; transaksi terbaru mungkin belum tersinkron.')
            if age>300:
                lines.append('⚠️ Snapshot lebih dari 5 menit.')
        lines.append('Arus kas tercatat, bukan saldo rekening.')
        return '\n'.join(lines),None
    except httpx.HTTPStatusError as err:
        if err.response.status_code==413:
            return 'Laporan terlalu besar untuk satu PDF. Persempit periode atau minta ringkasan.',None
        if err.response.status_code==400:
            return 'Filter laporan tidak valid. Sebutkan kembali periode atau kategori yang dimaksud.',None
        return '⚠️ Laporan Dashboard belum dapat dibaca. Periksa integrasi; saya tidak akan menebak angka.',None
    except (httpx.HTTPError,ConnectionError,ValueError,KeyError,TypeError,OSError):
        return '⚠️ Laporan Dashboard belum dapat dibaca. Periksa integrasi; saya tidak akan menebak angka.',None
