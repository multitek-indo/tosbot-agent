"""Read-only financial reports shared by web and Telegram, with Jakarta dates."""
from __future__ import annotations

import io
import re
import sqlite3
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from . import storage as st

TZ = ZoneInfo('Asia/Jakarta')
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def filters(scope: str = 'all', start_date: str = '', end_date: str = '',
            kind: str = '', category: str = '', source: str = '', q: str = ''):
    """Translate inclusive local calendar dates into half-open UTC epoch bounds."""
    def day(raw):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
            raise ValueError('invalid date')
        return date.fromisoformat(raw)

    try:
        if kind not in ('', 'income', 'expense') or source not in ('', 'dashboard', 'telegram'):
            raise ValueError('invalid filter')
        if len(category) > 120 or len(q) > 200:
            raise ValueError('filter too long')
        now = datetime.now(TZ).date()
        first = day(start_date) if start_date else None
        last = day(end_date) if end_date else None
        if scope != 'all':
            if first or last:
                raise ValueError('conflicting period')
            if scope == 'today':
                first = last = now
            elif scope == 'month' or re.fullmatch(r'\d{4}-\d{2}', scope):
                first = now.replace(day=1) if scope == 'month' else day(scope + '-01')
                after = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
                last = after - timedelta(days=1)
            else:
                raise ValueError('invalid period')
        if first and last and first > last:
            raise ValueError('reversed range')
        def epoch(d):
            return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())
        lower = epoch(first) if first else None
        upper = epoch(last + timedelta(days=1)) if last else None
    except (ValueError, OverflowError, TypeError):
        raise HTTPException(400, 'Periode atau filter keuangan tidak valid. Gunakan YYYY-MM atau tanggal YYYY-MM-DD.')
    return {'scope': scope, 'start_date': first.isoformat() if first else '',
            'end_date': last.isoformat() if last else '', 'lower': lower, 'upper': upper,
            'kind': kind, 'category': category.strip(), 'source': source, 'q': q.strip()}


def read_report(f):
    """No pre-filter row cap. The imported database remains strictly read-only."""
    clauses, args = [], []
    for key, op in [('lower', '>='), ('upper', '<')]:
        if f[key] is not None:
            clauses.append('ts ' + op + ' ?')
            args.append(f[key])
    if f['kind']:
        clauses.append('kind = ?')
        args.append(f['kind'])
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    rows = []
    def append(con, table, source):
        # Table names are fixed by callers; all filter values are parameters.
        current_where=where
        if source=='dashboard':
            current_where+=(' AND ' if current_where else ' WHERE ')+'id NOT IN (SELECT finance_id FROM finance_voids)'
        linked={r[0] for r in con.execute("SELECT finance_id FROM invoice_payments WHERE finance_source='dashboard' AND voided_at IS NULL")} if source=='dashboard' else set()
        for row in con.execute('SELECT id,kind,amount,category,note,ts FROM ' + table + current_where, args):
            r = dict(row)
            if r['kind'] not in ('income', 'expense'):
                continue
            if f['category'] and str(r['category']).casefold() != f['category'].casefold():
                continue
            if f['q'] and f['q'].casefold() not in (str(r['category']) + ' ' + str(r['note'])).casefold():
                continue
            r['source'] = source
            if source=='dashboard':
                r['invoice_linked']=r['id'] in linked
            rows.append(r)
    snapshot = {'available': False, 'age_seconds': None}
    try:
        if f['source'] != 'telegram':
            with st.db() as con:
                append(con, 'finances', 'dashboard')
        con = st.imported()
        if con is not None:
            try:
                if f['source'] != 'dashboard':
                    append(con, 'finance', 'telegram')
                path = st.DATA_DIR / 'import' / 'tosbot_snapshot.sqlite3'
                snapshot = {'available': True, 'age_seconds': max(0, round(time.time() - path.stat().st_mtime))}
            finally:
                con.close()
    except (sqlite3.Error, OSError):
        raise HTTPException(503, 'Database keuangan atau snapshot tidak dapat dibaca. Jangan gunakan angka parsial.')
    rows.sort(key=lambda r: (int(r['ts']), r['source'], int(r['id'])), reverse=True)
    sums = {'income': 0, 'expense': 0}
    groups = defaultdict(lambda: {'income': 0, 'expense': 0, 'count': 0})
    for r in rows:
        sums[r['kind']] += int(r['amount'])
        g = groups[str(r['category'] or 'Tanpa kategori')]
        g[r['kind']] += int(r['amount'])
        g['count'] += 1
    visible = {k: v for k, v in f.items() if k not in ('lower', 'upper')}
    return {**sums, 'difference': sums['income'] - sums['expense'], 'count': len(rows),
            'filters': visible, 'scope': f['scope'], 'snapshot': snapshot,
            'source': 'dashboard-and-telegram',
            'categories': [{'category': k, **v} for k, v in sorted(groups.items())],
            'rows': rows}


def page(report, limit=100, offset=0):
    if not 1 <= limit <= 500 or offset < 0:
        raise HTTPException(400, 'Pagination tidak valid.')
    return {**report, 'rows': report['rows'][offset:offset+limit],
            'limit': limit, 'offset': offset}


def period_label(report):
    f = report['filters']
    return (f"{f['start_date'] or 'awal data'} s.d. {f['end_date'] or 'akhir data'}"
            if f['start_date'] or f['end_date'] else 'Seluruh periode')


def snapshot_label(report):
    s = report['snapshot']
    if report['filters']['source'] == 'dashboard':
        return 'Hanya transaksi Dashboard (filter sumber).'
    if not s['available']:
        return 'PERINGATAN: snapshot Telegram belum tersedia; angka Telegram belum tercakup.'
    age = s['age_seconds']
    warning = ' PERINGATAN: snapshot lebih dari 5 menit.' if age > 300 else ''
    return f'Snapshot Telegram: {age // 60} menit lalu; transaksi terbaru mungkin belum tersinkron.' + warning


def rupiah(n):
    return ('-' if n < 0 else '') + 'Rp' + f'{abs(int(n)):,}'.replace(',', '.')


def row_values(r):
    return [datetime.fromtimestamp(int(r['ts']), TZ).strftime('%d/%m/%Y'),
            'Pemasukan' if r['kind'] == 'income' else 'Pengeluaran',
            r['category'], r['note'], int(r['amount']),
            'Telegram' if r['source'] == 'telegram' else 'Dashboard']


def filter_label(report):
    f = report['filters']
    return '; '.join(f'{k}: {f[v]}' for k, v in
                     [('Jenis', 'kind'), ('Kategori', 'category'), ('Sumber', 'source'), ('Pencarian', 'q')]
                     if f[v]) or 'Semua jenis, kategori, dan sumber'


def pdf_bytes(report, detail=True):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle

    if detail and report['count'] > 5000:
        raise HTTPException(413, 'PDF rincian maksimal 5.000 transaksi. Persempit periode atau pilih Excel/ringkasan.')
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28,
                            topMargin=30, bottomMargin=34, title='Laporan Keuangan TosBot')
    styles = getSampleStyleSheet()
    cell = ParagraphStyle('FinanceCell', parent=styles['Normal'], fontSize=8, leading=11,
                          splitLongWords=True)
    def p(value, style=cell):
        # Transaction descriptions are literal text, not ReportLab markup.
        value = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', ' ', str(value or ''))
        return Paragraph(escape(value).replace('\n', '<br/>'), style)
    def table(data, widths, right=()):
        t = LongTable([[p(v) for v in row] for row in data], colWidths=widths,
                      repeatRows=1, splitByRow=1, splitInRow=1)
        commands = [('BACKGROUND', (0,0), (-1,0), colors.HexColor('#DCECF8')),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F4F8FC')]),
                    ('VALIGN', (0,0), (-1,-1), 'TOP'),
                    ('LINEBELOW', (0,0), (-1,0), 0.7, colors.HexColor('#87A6C3')),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 5)]
        t.setStyle(TableStyle(commands))
        return t
    story = [p('Laporan Keuangan TosBot', styles['Title']),
             p(period_label(report), styles['Heading2']), p(filter_label(report)),
             p(snapshot_label(report)), p('Arus kas tercatat, bukan saldo rekening atau laporan akuntansi resmi.'),
             Spacer(1, 10),
             table([['Pemasukan', 'Pengeluaran', 'Selisih', 'Transaksi'],
                    [rupiah(report['income']), rupiah(report['expense']),
                     rupiah(report['difference']), str(report['count'])]], [190,190,190,140]),
             Spacer(1, 12), p('Ringkasan per kategori', styles['Heading2'])]
    groups = [['Kategori', 'Pemasukan', 'Pengeluaran', 'Transaksi']]
    groups += [[g['category'], rupiah(g['income']), rupiah(g['expense']), str(g['count'])]
               for g in report['categories']]
    story.append(table(groups, [340,160,160,50]))
    if detail:
        story += [Spacer(1, 12), p('Rincian transaksi', styles['Heading2'])]
        data = [['Tanggal','Jenis','Kategori','Keterangan','Nilai','Sumber']]
        for r in report['rows']:
            v = row_values(r); v[4] = rupiah(v[4]); data.append(v)
        story.append(table(data, [75,75,105,300,95,60]))
    if not report['count']:
        story.append(p('Tidak ada transaksi yang cocok dengan filter.'))
    def footer(canvas, document):
        canvas.setFont('Helvetica', 8)
        canvas.drawString(28, 18, 'TosBot | Asia/Jakarta | ' + datetime.now(TZ).strftime('%d/%m/%Y'))
        canvas.drawRightString(landscape(A4)[0]-28, 18, f'Halaman {document.page}')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def xlsx_bytes(report):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    if report['count'] > 50000:
        raise HTTPException(413, 'Excel maksimal 50.000 transaksi per file. Persempit periode.')
    wb = Workbook()
    summary = wb.active
    summary.title = 'Ringkasan'
    for row in [('Laporan Keuangan TosBot', ''), ('Periode', period_label(report)),
                ('Filter', filter_label(report)), ('Sinkronisasi', snapshot_label(report)),
                ('Catatan', 'Arus kas tercatat, bukan saldo rekening.'),
                ('Pemasukan', report['income']), ('Pengeluaran', report['expense']),
                ('Selisih', report['difference']), ('Jumlah transaksi', report['count']),
                ('Kategori', 'Pemasukan', 'Pengeluaran', 'Transaksi')]:
        summary.append(row)
    for g in report['categories']:
        summary.append([g['category'], g['income'], g['expense'], g['count']])
    detail = wb.create_sheet('Transaksi')
    detail.append(['Tanggal','Jenis','Kategori','Keterangan','Nilai (Rp)','Sumber'])
    for r in report['rows']:
        v = row_values(r)
        v[0] = datetime.fromtimestamp(int(r['ts']), TZ).date()
        detail.append(v)
    # Never let a user-entered note/category execute a spreadsheet formula.
    for sheet in (summary, detail):
        for row in sheet.iter_rows():
            for c in row:
                if isinstance(c.value, str):
                    c.data_type = 's'
                c.alignment = Alignment(vertical='top', wrap_text=True)
        sheet.freeze_panes = 'A2'
        for c in sheet[1]:
            c.font = Font(bold=True, color='FFFFFF')
            c.fill = PatternFill('solid', fgColor='17558A')
    for c in summary[10]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='17558A')
    for r in range(6, 9):
        summary.cell(r, 2).number_format = '#,##0;[Red]-#,##0'
    for r in range(11, summary.max_row+1):
        for col in (2,3):
            summary.cell(r,col).number_format = '#,##0;[Red]-#,##0'
    for r in range(2, detail.max_row+1):
        detail.cell(r,1).number_format = 'dd/mm/yyyy'
        detail.cell(r,5).number_format = '#,##0;[Red]-#,##0'
    for sheet, widths in [(summary, [32,72,22,18]), (detail, [15,18,25,65,21,17])]:
        for col, width in zip('ABCDEF', widths):
            sheet.column_dimensions[col].width = width
    detail.auto_filter.ref = detail.dimensions
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
