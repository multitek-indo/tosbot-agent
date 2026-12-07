from __future__ import annotations
import logging
import re
import time
from datetime import datetime,timedelta
from pathlib import Path
from uuid import uuid4
from .ai import AI, validate_action
from .finance_reports import run_report, report_params, finance_pdf_followup, freeze_report
from .finance_confirmation import prepare_finance, handle_finance_control
from .daily_briefing import READ, is_briefing_request, read_briefing
from . import reminder_manager as reminders
from . import conversation_control as dialogue
from . import invoice_payment as invoice_pay
from .config import Settings
from .documents import currency,make_pdf,total,valid_item
from .server import disk,memory,service_status,restart_service,status,validate_service
from .storage import Store
from .document_memory import normalize_create, reuse_request, name_key, snapshot, reuse_data
from .conversation import ConversationGraph, _safe_memory
from .directory_agent import DirectoryAgent, parse_directory_command, safe_path, CONFIRMATIONS, DIR_ROOT, HOME_ROOT
from .network_agent import parse_ping, ping_private
from .document_intent import (is_new_document_request, single_quantity,
    customer_address, requested_item_note, single_price_reply,
    improve_document_nlu, scrub_address_from_items, fallback_simple_document,
    invoice_header_only, invoice_header_patch)
# TOSBOT-DOCUMENT-INTENT-HOTFIX-20261119

log=logging.getLogger(__name__)

HELP='''👋 Halo, saya TosBot. Bisa bantu mengelola VPS dan administrasi usaha.

🖥️ "Cek kapasitas disk sekarang", "RAM VPS piro?", "Status server", "Cek dir script", "Cek status nginx".
🧰 "Restart nginx" (hanya unit dalam allowlist, perlu konfirmasi khusus).
💰 "Catat pengeluaran bensin 50 ribu" (periksa rancangan, tekan Simpan atau Batal), "Laporan keuangan bulan ini", "Kirim PDF ringkasan keuangan Desember 2026".
⏰ "Ingatkan besok jam 9 bayar listrik", "Daftar pengingat".
📄 "Buat invoice untuk PT ABC", "Buat penawaran untuk PT ABC", lanjutkan percakapan sampai pratinjau dan setuju PDF.

Perintah cepat: /status, /disk, /ram, /keuangan, /pengingat, /batal, /myid, /help.
🗂️ "cd home", "ls", "cek dir script", "buat folder test di /home/tosbot" (konfirmasi).
🌐 "ping ke 192.168.0.1 sebanyak 4 kali".
Terminal tersedia dengan /terminal; eksekusi root memerlukan TOTP dan persetujuan terpisah.'''

class Engine:
    def __init__(self,s:Settings,store:Store):
        self.s=s;self.db=store;self.ai=AI(s)
        self.business_bridge=None
        self.directory_agent=DirectoryAgent()
        self.flow = None
        try:
            checkpoint_file = self.s.db_path.with_name('tosbot-conversation.sqlite3')
            self.flow = ConversationGraph(self.ai, self.s.owner_id, checkpoint_file)
            self._select_context_thread()
            log.info('LangGraph conversation checkpoint enabled')
        except ImportError:
            log.warning('LangGraph not installed. Install requirements.txt; legacy memory remains active.')
        except Exception:
            # Service remains available for emergency /disk and /ram diagnosis.
            log.exception('LangGraph checkpoint initialization failed; using legacy history')

    def _state_key(self, key):
        return key if self.s.owner_id >= 0 else f'group_{self.s.owner_id}_{key}'

    def _get_state(self, key, default=None):
        return self.db.get_kv(self._state_key(key), default)

    def _set_state(self, key, value):
        return self.db.set_kv(self._state_key(key), value)

    def _select_context_thread(self):
        epoch=self._get_state('context_epoch')
        if self.flow and isinstance(epoch,str) and re.fullmatch(r'[0-9a-f]{32}',epoch):
            self.flow.config={'configurable':{'thread_id':str(self.s.owner_id)+':'+epoch}}

    def _reset_context(self):
        # A new persistent checkpoint namespace prevents old LangGraph history
        # from being reloaded after restart. Completed records are untouched.
        self._set_state('context_epoch',uuid4().hex)
        self._set_state(self._history_key(),[])
        for key in ('pending_admin','pending_directory','pending_mkdir'):
            self._set_state(key,None)
        dialogue.clear(self)
        self._rc5d_chat_history=[]
        self._select_context_thread()

    def _history_key(self):
        return 'history'

    def _history(self):
        if self.flow:
            try:
                turns = self.flow.recent()
                if turns: return turns
            except Exception: log.warning('LangGraph memory read failed')
        return self._get_state(self._history_key(),[])
    def _remember(self,user:str,response:str):
        history=self._history()
        history.extend([{'role':'user','content':_safe_memory(user,650)}, {'role':'assistant','content':_safe_memory(response,900)}])
        self._set_state(self._history_key(),history[-30:])
        if self.flow:
            try: self.flow.remember(user, response)
            except Exception: log.warning('LangGraph memory update failed; legacy history retained')

    def _local_date(self,dt:datetime)->str:
        return dt.astimezone(self.s.tz).strftime('%d/%m/%Y %H:%M WIB')

    def _document_preview(self,d:dict)->str:
        if not d: return 'Belum ada rancangan dokumen.'
        required=[]
        if not str(d.get('customer') or '').strip():
            required.append('customer')
        if not d.get('items') and not d.get('pending_item'):
            required.append('item')
        pending=d.get('pending_item') or {}
        if pending:
            for field in ('name','qty','price'):
                if pending.get(field) in (None, ''): required.append('item_'+field)
        dtype='PENAWARAN' if d['type']=='offer' else 'INVOICE'
        lines=[f'📄 Rancangan {dtype}',f'Pelanggan: {d.get("customer") or "[belum diisi]"}',
               f'PIC/penerima: {d.get("attention") or "[belum disebutkan]"}',
               ('Nomor invoice: ' if d['type']=='invoice' else 'Nomor: ')+(d.get('number') or '[otomatis setelah final]')]
        if d['type']=='invoice':
            lines.append('PO Customer: '+str(d.get('po_number') or '[belum diisi]'))
            lines.append('Tgl PO: '+str(d.get('po_date') or '[belum diisi]'))
        if d.get('customer_address'):
            lines.append('Alamat pelanggan: '+str(d['customer_address']))
        for idx,x in enumerate(d.get('items',[]),1):
            lines.append(f'{idx}. {x["name"]} — {x["qty"]} {x["unit"]} × {currency(x["price"])} = {currency(x["qty"]*x["price"])}')
            if x.get('note'): lines.append('   Keterangan barang: '+x['note'])
        if pending:
            lines.append('Item sedang dilengkapi: '+str(pending.get('name') or '[nama belum ada]')+
                         f' | Jumlah: {pending.get("qty") or "?"} | Harga/unit: '+
                         (currency(pending['price']) if isinstance(pending.get('price'),int) else '?'))
        lines.append('Diskon: '+currency(int(d.get('discount') or 0)))
        lines.append('TOTAL: '+currency(total(d)))
        if d.get('terms'):lines.append('Ketentuan:\n'+str(d['terms']))
        if d['type']=='invoice':
            lines.append('Pembayaran: '+str(d.get('payment_type') or 'belum diatur'))
        if required:
            d['status']='collecting'
            if 'customer' in required:
                question='Untuk perusahaan atau customer siapa dokumen ini dibuat?'
            elif 'item_name' in required:
                question='Nama barang atau jasanya apa?'
            elif 'item_qty' in required:
                question='Berapa unit/jumlah untuk item '+str(pending.get('name') or 'tersebut')+'?'
            elif 'item_price' in required:
                question='Harga per unitnya berapa rupiah?'
            else:
                question='Barang/jasa apa yang akan ditulis, berapa unit, dan berapa harga satuannya?'
            lines.append('\n'+question+' Boleh dijawab dengan bahasa biasa.')
        else:
            d['status']='awaiting_confirm'
            lines.append('\nJika ada PIC, ketentuan, atau PO yang ingin ditambah, sebutkan saja.')
            lines.append('Jika sudah tepat, balas "sudah sesuai, buat PDF". Koreksi kolom tertentu juga bisa.')
        self.db.save_draft(self.s.owner_id,d)
        return '\n'.join(lines)

    @staticmethod
    def _merge_partial_item(d: dict, incoming: dict) -> bool:
        if not isinstance(incoming,dict): return False
        allowed=('name','qty','unit','price','note')
        incoming={k:v for k,v in incoming.items() if k in allowed and v not in ('',None)}
        if not incoming: return False
        current={**(d.get('pending_item') or {}),**incoming}
        normalized=valid_item(current)
        if normalized:
            d.setdefault('items',[]).append(normalized)
            d.pop('pending_item',None)
        else:
            d['pending_item']=current
        return True

    def _default_offer_terms(self,d: dict) -> None:
        if d.get('type')!='offer' or d.get('terms'):return
        if not any('service' in (x.get('name') or '').lower() or 'servis' in (x.get('name') or '').lower()
                   or 'perbaikan' in (x.get('name') or '').lower() for x in d.get('items',[])):
            return
        selfbank=f'{self.s.bank} No.Rek {self.s.account} An. {self.s.account_name}'
        d['terms']=(
            'a. Garansi 1 bulan setelah barang diterima oleh customer\n'
            'b. Pembayaran melalui transfer '+selfbank+'\n'
            'c. Pembayaran dilakukan sejumlah unit mesin yang dinyatakan berhasil diperbaiki'
        )
        d['terms_source']='template_service_default'

    def _create_draft(self,data:dict)->str:
        dtype=str(data.get('doc_type') or '').lower()
        if dtype in ('quotation','quote','penawaran'):dtype='offer'
        if dtype not in ('offer','invoice'):
            return 'Mau membuat invoice atau surat penawaran?'
        d={'type':dtype,'customer':str(data.get('customer') or '').strip()[:150],
           'attention':str(data.get('attention') or '').strip()[:120],
            'customer_address':str(data.get('customer_address') or '').strip()[:500],
           'items':[],'discount':0,'terms':'','number':'',
           'po_number':'','payment_type':'CASH PAYMENT','status':'collecting'}
        for x in (data.get('items') or [])[:40]:
            if not isinstance(x,dict): continue
            if valid_item(x) and not d.get('pending_item'):
                d['items'].append(valid_item(x))
            else:
                self._merge_partial_item(d,x)
        for key in ('terms','number','po_number','po_date','payment_type'):
            if data.get(key): d[key]=str(data[key])[:1600 if key=='terms' else 80]
        if data.get('discount') is not None:
            try: d['discount']=max(0,min(int(data['discount']),sum(x['qty']*x['price'] for x in d['items'])))
            except (TypeError,ValueError):pass
        self._default_offer_terms(d)
        self.db.save_draft(self.s.owner_id,d)
        return self._document_preview(d)

    def _patch_draft(self,patch:dict)->str:
        d=self.db.get_draft(self.s.owner_id)
        if not d:return 'Belum ada draft. Mulai dengan "buat invoice PT ABC" atau "buat penawaran PT ABC".'
        if not isinstance(patch,dict):return 'Bagian mana yang ingin diubah?'
        applied=[]
        for field in ('customer','attention','customer_address','number','po_number','po_date','payment_type'):
            if field in patch and isinstance(patch[field],str):
                d[field]=patch[field].strip()[:500 if field=='customer_address' else 150];applied.append(field)
        if 'discount' in patch:
            try:
                amount=int(patch['discount'])
                if 0<=amount<=sum(x['qty']*x['price'] for x in d['items']):
                    d['discount']=amount;applied.append('discount')
            except (TypeError,ValueError):pass
        if 'terms' in patch and isinstance(patch['terms'],str):
            d['terms']=patch['terms'].strip()[:1600];applied.append('terms')
        if 'terms_add' in patch and isinstance(patch['terms_add'],str):
            d['terms']=(d['terms']+'\n'+patch['terms_add'].strip()).strip()[:1600];applied.append('terms_add')
        if 'items' in patch and isinstance(patch['items'],list):
            if patch.get('item_mode')=='replace':
                d['items']=[];d.pop('pending_item',None)
            for item in patch['items'][:40]:
                if self._merge_partial_item(d,item):applied.append('items')
            d['items']=d['items'][:40]
        if 'item_changes' in patch and isinstance(patch['item_changes'],dict):
            try:idx=int(patch.get('target_index') or 1)-1
            except (ValueError,TypeError):idx=-1
            if not 0<=idx<len(d['items']):
                # Some models represent a reply to an unfinished item as item_changes.
                # Apply only when the single pending item is unambiguous.
                if d.get('pending_item') and idx in (-1,0,len(d['items'])):
                    if self._merge_partial_item(d,patch['item_changes']):
                        applied.append('item yang sedang dilengkapi')
                else:
                    return 'Item yang mau diubah tidak ditemukan. Sebutkan nomor item pada pratinjau.'
            else:
                old=d['items'][idx]
                changed={**old,**{k:v for k,v in patch['item_changes'].items() if k in ('name','qty','unit','price','note')}}
                new=valid_item(changed)
                if not new:return 'Perubahan item tidak valid. Pastikan jumlah dan harga berupa angka.'
                d['items'][idx]=new;applied.append(f'item {idx+1}')
        if not applied:return 'Bagian mana yang ingin dikoreksi? Misalnya "PIC Bu Nurul", "jumlah item 1 jadi 2", atau "keterangan biaya sparepart belum termasuk".'
        if d.get('customer_address'):
            scrub_address_from_items(d.get('items'), d['customer_address'])
            if d.get('pending_item'):
                scrub_address_from_items([d['pending_item']], d['customer_address'])
        self._default_offer_terms(d)
        # Never silently confirm after an edit.
        d['status']='collecting'
        self.db.save_draft(self.s.owner_id,d)
        return '✅ Diperbarui: '+', '.join(applied)+'.\n\n'+self._document_preview(d)

    def _finalize(self)->tuple[str,Path|None]:
        d=self.db.get_draft(self.s.owner_id)
        if not d:return 'Tidak ada draft dokumen aktif.',None
        if d.get('status')!='awaiting_confirm':return 'Dokumen belum lengkap. Lengkapi detail lalu periksa pratinjau.',None
        if not d.get('items') or not d.get('customer') or d.get('pending_item'):
            return 'Dokumen masih belum lengkap.',None
        now=datetime.now(self.s.tz)
        number=d.get('number') or self.db.next_number(d['type'],now.year)
        if len(number)>80 or not re.fullmatch(r'[A-Za-z0-9/_.-]+',number):
            return 'Nomor dokumen hanya boleh huruf, angka, garis miring, titik, atau tanda hubung.',None
        safe_id=uuid4().hex[:10]
        path=self.s.out_dir/f'{d["type"]}-{now.strftime("%Y%m%d")}-{safe_id}.pdf'
        try:
            make_pdf(d,number,path,self.s,now)
            self.db.reserve_number(self.s.owner_id,d['type'],d['customer'],path,total(d),number,memory=snapshot(d))
        except Exception as exc:
            try:path.unlink(missing_ok=True)
            except OSError:pass
            log.exception('document save failed')
            return 'Gagal membuat PDF. Cek apakah nomor dokumen sudah dipakai atau folder penyimpanan tersedia.',None
        self.db.audit(self.s.owner_id,'document_created',f'{d["type"]} {number}')
        return f'✅ PDF {d["type"]} {number} selesai. Total {currency(total(d))}.',path

    def _finance_add(self,d:dict)->str:
        kind=str(d.get('kind') or '').lower()
        amount=d.get('amount')
        if kind not in ('income','expense'):
            return 'Ini pemasukan atau pengeluaran?'
        if type(amount) is not int and not (isinstance(amount,str) and re.fullmatch(r'[0-9]{1,13}',amount)):
            return 'Nominalnya harus bilangan rupiah bulat. Contoh: 150000 atau 150 ribu.'
        amount=int(amount)
        if not 0<amount<=10**12:return 'Nominal harus lebih besar dari nol dan masuk akal.'
        category=str(d.get('category') or 'lainnya').strip()[:70]
        note=str(d.get('note') or category).strip()[:400]
        when=datetime.now(self.s.tz)
        if d.get('date'):
            try:
                parsed=datetime.strptime(str(d['date']),'%Y-%m-%d')
                when=parsed.replace(hour=12,tzinfo=self.s.tz)
            except ValueError:return 'Tanggal tidak valid. Gunakan YYYY-MM-DD.'
        id=self.db.add_finance(self.s.owner_id,kind,amount,category,note,int(when.timestamp()))
        self.db.audit(self.s.owner_id,'finance_add',f'id={id} {kind} {amount}')
        return f'✅ Tercatat #{id}: {"pemasukan" if kind=="income" else "pengeluaran"} {currency(amount)}\nKategori: {category}\nCatatan: {note}'

    def _finance_report(self,d:dict)->str:
        now=datetime.now(self.s.tz)
        period=str(d.get('period') or 'this_month')
        if period=='all':
            begin=0;end=2**31-1;label='Sepanjang waktu'
        else:
            try:
                if re.fullmatch(r'\d{4}-\d{2}',period):year,month=map(int,period.split('-'))
                else:year,month=now.year,now.month
                start=datetime(year,month,1,tzinfo=self.s.tz)
                after=datetime(year+(month==12),1 if month==12 else month+1,1,tzinfo=self.s.tz)
            except ValueError:return 'Format bulan tidak valid. Contoh 2026-11.'
            begin=int(start.timestamp());end=int(after.timestamp());label=start.strftime('%m/%Y')
        result=self.db.finance_report(self.s.owner_id,begin,end)
        inc,ni=result.get('income',(0,0));out,no=result.get('expense',(0,0))
        return (f'📊 Laporan keuangan {label}\nPemasukan ({ni}): {currency(inc)}\n'
                f'Pengeluaran ({no}): {currency(out)}\nSelisih arus kas tercatat: {currency(inc-out) if inc>=out else "-"+currency(out-inc)}\n'
                'Catatan: ini hanya transaksi yang dicatat di TosBot, bukan saldo rekening.')

    def _reminder_add(self,d:dict)->str:
        return reminders.add(self,d)

    def _reminder_list(self)->str:
        return reminders.list_active(self.db,self.s.owner_id,self.s.tz)

    @staticmethod
    def _fix_recipient(text: str, parsed: dict, draft: dict | None) -> dict:
        """PIC is a recipient, not an item remark. Never infer an unspecified PIC."""
        if not draft and parsed.get('action') not in ('document_create', 'document_update'):
            return parsed
        # Quantity guard: model IDs and monetary numerals are NOT proof of quantity.
        # A plain numeric answer is accepted only while waiting for a missing qty.
        explicit_quantity=bool(re.search(
            r'(?i)\b\d+\s*(?:unit|pcs|buah|biji|item|mesin)\b|'
            r'\b(?:qty|jumlah|sebanyak|kuantitas)\s*(?:=|:)?\s*\d+\b|'
            r'\b(?:satu|dua|tiga|empat|lima|siji|loro|telu|kalih|setunggal)\s*(?:unit|pcs|buah|mesin)?\b', text))
        if draft and (draft.get('pending_item') or {}).get('qty') in (None,''):
            if re.fullmatch(r'\s*\d{1,4}\s*',text): explicit_quantity=True
        action=parsed.get('action')
        if action in ('document_create','document_update') and not explicit_quantity:
            data=parsed.get('data') or {}
            items=data.get('items') if action=='document_create' else (data.get('patch') or {}).get('items')
            for item in (items or []):
                if isinstance(item,dict): item.pop('qty',None)
        match=re.search(r'(?i)\b(?:pic|attention|attn|u\.?p\.?)\s*(?:\:|adalah|nya)?\s*'
                        r'((?:bapak|pak|ibu|bu|mas|mbak|mr|mrs)\.?\s+[\w.-]+(?:\s+[\w.-]+)?)',text)
        if not match:return parsed
        pic=' '.join(match.group(1).split())[:120]
        action=parsed.get('action')
        if action=='document_create':
            parsed.setdefault('data',{})['attention']=pic
            items=parsed['data'].get('items') or []
        else:
            if action not in ('document_update', 'document_create'):
                parsed={'action':'document_update','data':{'patch':{}},'confidence':1.0}
            patch=parsed.setdefault('data',{}).setdefault('patch',{})
            patch['attention']=pic
            items=patch.get('items') or []
        # Never use PIC phrase as item KETERANGAN.
        for item in items:
            if isinstance(item,dict) and re.fullmatch(r'(?i)\s*(?:pic|attention|attn)\s*[:=]?\s*'+
                                                       re.escape(pic)+r'\s*',str(item.get('note') or '')):
                item['note']=''
        return parsed

    def _quick(self,text:str)->str|None:
        raw=text.strip().lower()
        if raw in ('/start','/help','/bantuan'):return HELP
        if raw in ('/status','/server'):return status()
        if raw in ('/disk','/storage'):return disk()
        if raw in ('/ram','/memori'):return memory()
        if raw in ('/keuangan','/finance'):return self._finance_report({})
        if raw in ('/pengingat','/reminders'):return self._reminder_list()
        if dialogue.CANCEL.fullmatch(raw):
            self.db.delete_draft(self.s.owner_id)
            self._reset_context()
            return 'Draft aktif dan konteks percakapan dibatalkan. Data yang sudah tersimpan tidak diubah. Tombol transaksi/pembayaran yang masih aktif harus dibatalkan melalui tombol Batal.'
        return None

    def _maybe_cd(self, text: str) -> str | None:
        low=text.lower().strip().rstrip('!').strip()
        if low in ('pwd','/pwd','direktori sekarang','lagi di folder mana'):
            return '📍 Direktori aktif TosBot: '+str(self._get_state('current_dir') or HOME_ROOT)
        match=re.match(r'^cd(?:\s+(.+))?$', low)
        if not match:
            return None
        arg=(match.group(1) or '').strip()
        if not arg:
            return 'Gunakan `cd home`, `cd script`, atau `cd /home/tosbot/script/ai-agent`.'
        current=self._get_state('current_dir') or HOME_ROOT
        path=safe_path(arg,current)
        if not path:
            return ('⛔ Direktori di luar izin. `cd` di TosBot hanya mengubah konteks '
                    'dalam /home/tosbot, bukan menjalankan shell root.')
        result=self.directory_agent.run('list',path)
        if not result.startswith('📂 '):
            return result
        self._set_state('current_dir',path)
        return f'📍 Direktori aktif sekarang: {path}\nKetik `ls` untuk melihat isinya.'

    @staticmethod
    def _mkdir_parse(text: str) -> tuple[str|None,str|None] | None:
        t=str(text or '').strip()
        low=t.lower()
        if not (re.search(r'\bmkdir\b',low) or re.search(r'\b(?:buat|buatkan|bikin|gawekno|gawe)\s+(?:(?:sebuah|folder baru|direktori baru)\s+)?(?:folder|direktori|dir)\b',low)):
            return None
        if low.startswith('mkdir '):
            raw=t.split(maxsplit=1)[1].strip().strip('`"\'')
            return (raw, None) if raw.startswith('/') else (None,raw)
        explicit=re.search(r'(/(?:home|root|etc|var)(?:/[A-Za-z0-9_.-]+)*/?)',t)
        location=explicit.group(1).rstrip('/') if explicit else None
        by_name=re.search(r'\b(?:dengan nama|bernama|nama)\s+["`\']?([A-Za-z0-9][A-Za-z0-9_.-]{0,79})',t,re.I)
        name=by_name.group(1) if by_name else None
        if not name:
            m=re.search(r'\b(?:folder|direktori|dir)\s+([A-Za-z0-9][A-Za-z0-9_.-]{0,79})\b',t,re.I)
            if m and m.group(1).lower() not in {'di','dalam','pada','baru','dengan','bernama','yang'}:
                name=m.group(1)
        if not location:
            near=re.search(r'\b(?:di|dalam|pada)\s+(?:direktori|folder|dir)?\s*(home|script|skrip|ai-agent)\b',t,re.I)
            if near:
                location=near.group(1).lower()
        return location,name

    def _request_mkdir(self, parent: str, name: str) -> str:
        current=self._get_state('current_dir') or HOME_ROOT
        parent=safe_path(parent,current)
        if parent not in (HOME_ROOT, HOME_ROOT+'/script'):
            return ('⛔ Pembuatan folder hanya tersedia langsung di /home/tosbot '
                    'atau /home/tosbot/script. Tidak ada folder yang dibuat.')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',str(name or '')):
            return 'Nama folder tidak valid. Gunakan huruf, angka, tanda hubung atau underscore.'
        target=parent+'/'+name
        self._set_state('pending_mkdir',{'path':target,'created_at':int(time.time()),'state':'confirm'})
        return (f'📁 Akan membuat folder: {target}\n'
                'Konfirmasi dengan "ya buatkan" dalam 120 detik, atau balas "batal". '
                'Belum ada perubahan pada VPS.')

    def _maybe_mkdir(self,text:str) -> str|None:
        low=text.lower().strip().strip(' .!')
        pending=self._get_state('pending_mkdir')
        if pending and time.time()-pending.get('created_at',0)>120:
            self._set_state('pending_mkdir',None)
            pending=None
            if low in CONFIRMATIONS:
                return 'Konfirmasi pembuatan folder sudah kedaluwarsa. Kirim ulang perintah membuat folder.'
        if pending and low in ('batal','batal buat folder','ora dadi','mboten dados','cancel'):
            self._set_state('pending_mkdir',None)
            return 'Pembuatan folder dibatalkan. Tidak ada perubahan.'
        if pending and low in CONFIRMATIONS:
            if pending.get('state')=='confirm':
                self._set_state('pending_mkdir',None)
                result=self.directory_agent.mkdir(pending['path'])
                self.db.audit(self.s.owner_id,'mkdir',pending['path'])
                return result
            return 'Lokasi atau nama folder belum lengkap. Sebutkan path yang jelas.'
        parsed=self._mkdir_parse(text)
        if parsed:
            location,name=parsed
            if location and location.startswith('/') and not name and location.count('/')>=2:
                # Full target supplied, including a disallowed full path: validate below.
                parent, name=location.rsplit('/',1)
                location=parent
            if not name:
                self._set_state('pending_mkdir',{'state':'name','parent':location,'created_at':int(time.time())})
                return 'Nama folder yang ingin dibuat apa?'
            if not location:
                location=self._get_state('current_dir') or HOME_ROOT
            if location in ('/home','/root','/etc','/var'):
                self._set_state('pending_mkdir',{'state':'location','name':name,'created_at':int(time.time())})
                return (f'Folder bernama {name} belum dibuat. Untuk keamanan saya tidak dapat membuatnya '
                        f'langsung di {location}. Pilih `/home/tosbot` atau `/home/tosbot/script`.')
            return self._request_mkdir(location,name)
        if pending and pending.get('state')=='location':
            selected=safe_path(low, self._get_state('current_dir') or HOME_ROOT)
            if selected:
                self._set_state('pending_mkdir',None)
                return self._request_mkdir(selected,pending['name'])
        if pending and pending.get('state')=='name':
            if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',low):
                self._set_state('pending_mkdir',None)
                return self._request_mkdir(pending.get('parent') or (self._get_state('current_dir') or HOME_ROOT),low)
        return None

    def _maybe_directory(self, text: str) -> str | None:
        low=text.lower().strip().strip(' .!')
        pending=self._get_state('pending_directory')
        cwd=self._get_state('current_dir') or HOME_ROOT
        if pending and low in ('/batal','batal','ora dadi','mboten dados'):
            self._set_state('pending_directory',None)
            return 'Pemeriksaan direktori dibatalkan.'
        if pending and time.time()-pending.get('created_at',0)>300:
            self._set_state('pending_directory',None)
            pending=None
        if pending and low in CONFIRMATIONS:
            self._set_state('pending_directory',None)
            return self.directory_agent.run(pending['operation'],pending.get('path') or cwd)
        if pending:
            # An arbitrary short word (halo, test, a customer name) is not a path.
            explicit=low.startswith(('/','./')) or low in ('home','script','skrip','ai-agent','agent','tosbot','.')
            selected=safe_path(low,cwd) if explicit else None
            self._set_state('pending_directory',None)
            if selected:return self.directory_agent.run(pending['operation'],selected)
        command=parse_directory_command(text,cwd)
        if command:
            operation,path=command
            if path and safe_path(path):
                self._set_state('pending_directory',None)
                return self.directory_agent.run(operation,path)
            if re.search(r'\b(?:/root|root|/etc|/var)\b',low) or '/home/' in low:
                return ('⛔ Path di luar izin. Saya bisa melihat /home/tosbot '
                        'dan subfoldernya, bukan /root atau direktori sistem.')
            self._set_state('pending_directory',{'operation':operation,'path':None,'created_at':int(time.time())})
            return 'Direktori mana yang ingin dilihat? Contoh: home, script, atau ai-agent.'
        return None

    def _reuse_document(self,request:dict,draft:dict|None)->str:
        if request.get('error'): return request['error']
        if draft: return 'Masih ada draft aktif. Selesaikan atau batalkan dengan /batal sebelum menyalin dokumen lama.'
        rows=self.db.recall_documents(self.s.owner_id,request['kind'])
        if request['recipient']:
            key=name_key(request['recipient'])
            rows=[(n,d) for n,d in rows if key and key in (name_key(d['customer']),name_key(d.get('attention','')))]
            if len({name_key(d['customer']) for _,d in rows})>1:
                return 'Nama PIC ditemukan pada beberapa pelanggan. Sebutkan nama perusahaan lengkap.'
        if not rows: return 'Belum ada dokumen final yang cocok dalam memori chat ini. Buat dokumen baru dengan rincian lengkap.'
        number,record=rows[0]
        data=reuse_data(record,request)
        if data is None: return 'Dokumen lama memiliki beberapa item atau data tidak valid. Salin tanpa perubahan jumlah/harga, lalu sebutkan nomor item.'
        return ('📋 Data dari '+number+'. Periksa ulang harga, jumlah, alamat dan pembayaran. PO, diskon, ketentuan dan nomor lama tidak disalin.\n\n'+self._create_draft(data))

    def handle(self,text:str)->tuple[str,Path|None]:
        text=text.strip()
        if not text:return 'Kirim pesan teks, ya.',None
        if len(text)>4000:return 'Pesan terlalu panjang (maksimal 4000 karakter).',None
        if dialogue.CANCEL.fullmatch(text):return self._quick(text),None
        if dialogue.GREETING.fullmatch(text):
            self._reset_context()
            return 'Halo! TosBot siap membantu. Mau mencari file Nextcloud, mengatur pengingat, atau pekerjaan lainnya?',None
        if dialogue.SAVE.fullmatch(text):
            return 'Jika pengingat sudah menampilkan “Pengingat tersimpan” atau “Jadwal diubah”, jadwal sudah aktif; tidak perlu simpan lagi. Untuk transaksi gunakan tombol Simpan, untuk PDF gunakan “sudah sesuai, buat PDF”.',None
        local_reminder=dialogue.reminder_turn(self,text)
        if local_reminder is not None:return local_reminder,None
        finance_control=handle_finance_control(self,text)
        if finance_control is not None:return finance_control,None
        if text.casefold() in reminders.LIST:return self._reminder_list(),None
        if invoice_pay.domain(text) and not reminders.is_reminder_request(text):
            # Interpret payment-related language without exposing an active document draft.
            try:plan=self.ai.understand(text,[],None)
            except RuntimeError:return 'AI belum dapat membaca permintaan pembayaran. Coba lagi.',None
            plan=validate_action(text,plan)
            action=plan.get('action');data=plan.get('data') or {}
            if action=='invoice_payment_prepare':
                if re.search(r'(?i)\b(?:jangan|tidak usah|tidak perlu|belum mau)\s+(?:tolong\s+)?(?:catat|simpan|bayar|lunasi)',text):
                    return 'Tidak ada pembayaran yang dibuat.',None
                return invoice_pay.prepare(self,data),None
            if action=='receivables_report':
                if self.business_bridge is None or not self.business_bridge.token:return 'Integrasi Dashboard belum aktif.',None
                return self.business_bridge.receivables(data),None
            if action=='clarify':return str(data.get('question') or plan.get('ambiguity') or plan.get('reply') or 'Sebutkan invoice, nominal, dan tanggal pembayaran.'),None
            return 'Apakah Anda ingin mencatat pembayaran invoice atau melihat status piutang? Tidak ada uang yang dicatat.',None
        if text.casefold() in READ:
            return read_briefing(self.db,self.s.owner_id,self.business_bridge,datetime.now(self.s.tz)),None
        # A PDF conversion of an explicitly referenced financial report must
        # not finalize an unrelated active invoice or ask the model to guess filters.
        if finance_pdf_followup(text):
            last=self._get_state('last_finance_report')
            if not last or time.time()-last.get('saved',0)>3600:
                return 'Sebutkan periode dan filter laporan keuangan yang ingin dibuat PDF.',None
            if self.business_bridge is None or not self.business_bridge.token:
                return 'PDF laporan keuangan membutuhkan integrasi Dashboard aktif.',None
            return run_report(self.business_bridge,{**last['data'],'format':'pdf'},self.s.out_dir)
        quick=self._quick(text)
        if quick is not None:return quick,None
        # Reminder descriptions may mention shell actions, documents or payments.
        # They are not requests to execute those actions now.
        reminder_context=reminders.is_reminder_request(text)
        # Finite tools run locally; no model can fabricate tool success.
        create_reply=None if reminder_context else self._maybe_mkdir(text)
        if create_reply is not None:
            self._remember(text,create_reply)
            return create_reply,None
        cwd_reply=None if reminder_context else self._maybe_cd(text)
        if cwd_reply is not None:
            self._remember(text,cwd_reply)
            return cwd_reply,None
        parsed_ping=None if reminder_context else parse_ping(text)
        if parsed_ping is not None:
            address,count=parsed_ping
            answer=ping_private(address,count)
            self.db.audit(self.s.owner_id,'server_ping',address or 'missing-address')
            self._remember(text,answer)
            return answer,None
        # Historical text alone never authorizes another tool call.
        # File listing/counting is read-only and uses an actual backend tool.
        # Parse common instructions before the LLM, preventing repetitive questions.
        filesystem_reply=None if reminder_context else self._maybe_directory(text)
        if filesystem_reply is not None:
            self._remember(text,filesystem_reply)
            return filesystem_reply,None
        draft=self.db.get_draft(self.s.owner_id)
        low=text.lower().strip().strip('.')
        pending=self._get_state('pending_admin')
        if pending:
            if time.time()-pending.get('created_at',0)>90:
                self._set_state('pending_admin',None)
                pending=None
            elif low in ('batalkan restart','batal restart','/batalrestart'):
                self._set_state('pending_admin',None)
                return 'Permintaan restart dibatalkan.',None
            elif low==f'konfirmasi restart {pending.get("service","").lower()}':
                self._set_state('pending_admin',None)
                self.db.audit(self.s.owner_id,'service_restart',pending['service'])
                return restart_service(self.s,pending['service']),None
        if low in ('sudah sesuai','sudah sesuai buat pdf','sudah sesuai, buat pdf',
                            'setuju buat pdf','buat pdf','generate pdf','iya buat pdf',
                            'oke buat pdf','nggih leres buat pdf','konfirmasi dokumen'):
            return self._finalize()
        if draft and low in ('batal dokumen','batalkan invoice','batalkan penawaran'):
            self.db.delete_draft(self.s.owner_id)
            return 'Draft dokumen dibatalkan.',None
        if not draft and low in CONFIRMATIONS:
            return 'Tidak ada konfirmasi aktif. Sebutkan permintaan yang ingin dilakukan.',None
        # An explicit 'buatkan penawaran ...' always starts a FRESH document.
        # Do not feed an old LangGraph checkpoint into that independent request.
        reuse = None if reminder_context else reuse_request(text)
        if reuse is not None:
            answer=self._reuse_document(reuse,draft)
            self._remember(text,answer)
            return answer,None
        if not reminder_context:text=normalize_create(text)
        fresh_doc = not reminder_context and is_new_document_request(text)
        # Explicit finance requests must reach the existing AI NLU, even during invoice drafts.
        finance_context=bool(re.search(r'\b(?:keuangan|pemasukan|pengeluaran|arus kas|laporan kas|saldo|piutang|tagihan|jatuh tempo|pelunasan|pembayaran invoice|invoice.*(?:lunas|dibayar|bayar))\b',low))
        finance_context=finance_context or is_briefing_request(text) or reminders.is_reminder_request(text)
        if draft and not fresh_doc and not finance_context:
            header_fields = {}
            if draft.get('type') == 'invoice':
                header = invoice_header_only(text, draft)
                if header:
                    return self._patch_draft(header), None
                header_fields = invoice_header_patch(text, draft)
            address = customer_address(text)
            if address and not re.search(r'(?i)\b(?:rincian|biaya\s+(?:service|servis)|harga\s+\d+|harga\s+rp)\b', text):
                return self._patch_draft({'customer_address': address, **header_fields}), None
            pending_item = draft.get('pending_item') or {}
            qty = single_quantity(text, allow_bare=bool(pending_item))
            if qty is not None:
                if pending_item and pending_item.get('qty') in (None, ''):
                    return self._patch_draft({'items': [{'qty': qty}]}), None
                if not pending_item and len(draft.get('items') or []) == 1:
                    return self._patch_draft({'target_index':1,'item_changes':{'qty':qty}}), None
                return 'Sebutkan nomor item yang jumlahnya ingin diubah.', None
            price = single_price_reply(text)
            if price is not None:
                if pending_item and pending_item.get('price') in (None, ''):
                    changes={'price':price}
                    mentioned_qty=re.search(r'(?i)\b(\d{1,5})\s*(?:unit|unut|pcs|buah)\b',text)
                    if pending_item.get('qty') in (None, '') and mentioned_qty:
                        changes['qty']=int(mentioned_qty.group(1))
                    return self._patch_draft({'items':[changes]}), None
                if not pending_item and len(draft.get('items') or []) == 1 and re.search(r'(?i)\bharga\b',text):
                    return self._patch_draft({'target_index':1,'item_changes':{'price':price}}), None
            # 'keterangan selesai service' edits an existing item, not an extra item.
            note = requested_item_note(text)
            if note and not re.search(r'(?i)\b(?:harga|rincian|buatkan|buat\s+penawaran)\b', text):
                if len(draft.get('items') or []) == 1 and not draft.get('pending_item'):
                    return self._patch_draft({'target_index':1,'item_changes':{'note':note}, **header_fields}), None
                if draft.get('pending_item'):
                    return self._patch_draft({'items':[{'note':note}], **header_fields}), None
        history=self._history()
        try:
            if reminder_context:
                parsed=self.ai.understand(text,[],None)
                if parsed.get('action') not in ('reminder_add','reminder_list','clarify'):
                    return 'Apakah Anda ingin membuat atau mengelola pengingat? Tidak ada dokumen atau transaksi yang diubah.',None
                if parsed.get('action')=='reminder_add' and re.search(r'(?i)\b(?:jangan|tidak usah|tidak perlu)\s+(?:tolong\s+)?ingatkan\b',text):
                    return 'Tidak ada pengingat baru. Ketik daftar pengingat jika ingin membatalkan yang sudah ada.',None
            elif fresh_doc:
                safe_fallback = fallback_simple_document(text)
                try:
                    parsed=self.ai.understand(text,[],None)
                except RuntimeError:
                    if not safe_fallback:
                        raise
                    parsed=safe_fallback
                # For ONE clearly specified item, deterministic values protect
                # totals when the LLM accidentally duplicates or alters it.
                if safe_fallback:
                    payload=parsed.get('data') if isinstance(parsed,dict) else {}
                    payload=payload if isinstance(payload,dict) else {}
                    extracted=payload.get('items')
                    expected=safe_fallback['data']['items'][0]
                    if (parsed.get('action') != 'document_create' or not isinstance(extracted,list) or len(extracted)!=1 or
                            not isinstance(extracted[0],dict) or
                            extracted[0].get('qty') != expected['qty'] or
                            extracted[0].get('price') != expected['price'] or
                            not extracted[0].get('name') or
                            str(payload.get('customer') or '').casefold() !=
                                safe_fallback['data']['customer'].casefold()):
                        parsed=safe_fallback
            elif self.flow:
                parsed=self.flow.interpret(text,draft,history)
            else:
                parsed=self.ai.understand(text,history,draft)
            if parsed.get('action') not in ('finance_add','finance_report','receivables_report','briefing_report','reminder_add','reminder_list'):
                parsed=self._fix_recipient(text,parsed,None if fresh_doc else draft)
                parsed=improve_document_nlu(text,parsed,None if fresh_doc else draft)
            if fresh_doc and parsed.get('action') != 'document_create':
                return ('Permintaan penawaran baru dipahami, tetapi rincian belum berhasil diekstrak. '
                        'Coba ulangi dengan nama customer, barang, jumlah, dan harga.'), None
        except RuntimeError as err:
            # Read-only metrics still available even if external AI is down.
            if re.search(r'\b(disk|storage|penyimpanan|kapasitas hardisk)\b',low):return disk(),None
            if re.search(r'\b(ram|memori|memory)\b',low):return memory(),None
            return str(err),None
        # A model must not replace an ongoing draft unless user explicitly
        # asked to create a new one. Convert mistaken creates into safe updates.
        if draft and not fresh_doc and parsed.get('action') == 'document_create':
            fields = parsed.get('data') or {}
            patch = {k:v for k,v in fields.items() if k in (
                'customer','attention','customer_address','items','discount','terms',
                'number','po_number','po_date','payment_type') and v is not None}
            if patch:
                parsed={'action':'document_update','data':{'patch':patch}}
                parsed=improve_document_nlu(text,parsed,draft)
        parsed=validate_action(text,parsed)
        action=parsed.get('action');d=parsed.get('data',{})
        self.db.audit(self.s.owner_id,action)
        attachment=None
        if action=='server_status':answer=status()
        elif action=='server_disk':answer=disk()
        elif action=='server_memory':answer=memory()
        elif action in ('server_directory_list','server_directory_count','server_directory_tree'):
            op={'server_directory_list':'list','server_directory_count':'count','server_directory_tree':'tree'}[action]
            path=safe_path(d.get('path'),self._get_state('current_dir') or HOME_ROOT)
            if path: answer=self.directory_agent.run(op,path)
            else:
                self._set_state('pending_directory',{'operation':op,'path':None,'created_at':int(time.time())})
                answer='Direktori mana yang ingin dilihat? Anda bisa memilih home, script, atau ai-agent.'
        elif action=='server_ping':answer=ping_private(str(d.get('address') or d.get('ip') or ''), d.get('count',4))
        elif action=='server_directory_cd':
            answer=self._maybe_cd('cd '+str(d.get('path') or '')) or 'Sebutkan folder tujuan.'
        elif action=='server_directory_mkdir':
            pathname=str(d.get('path') or '').strip()
            answer=self._maybe_mkdir('mkdir '+pathname) or 'Sebutkan lokasi lengkap folder yang ingin dibuat.'
        elif action=='server_service_status':answer=service_status(self.s,str(d.get('service') or ''))
        elif action=='server_service_restart':
            name=validate_service(self.s,str(d.get('service') or ''))
            if not name:answer='Restart ditolak: unit belum diizinkan admin. Tambahkan melalui ADMIN_ALLOWED_SERVICES dan allowlist root.'
            else:
                self._set_state('pending_admin',{'service':name,'created_at':int(time.time())})
                answer=(f'⚠️ Restart {name} dapat mengganggu layanan.\n'
                        f'Jika yakin, balas persis: KONFIRMASI RESTART {name}\n'
                        'Berlaku selama 90 detik. Untuk batal, balas "batal restart".')
        elif action=='briefing_report':
            answer=read_briefing(self.db,self.s.owner_id,self.business_bridge,datetime.now(self.s.tz))
        elif action=='receivables_report':
            if self.business_bridge is None or not self.business_bridge.token:
                answer='Laporan piutang membutuhkan integrasi Dashboard aktif.'
            else:answer=self.business_bridge.receivables(d)
        elif action=='finance_add':
            if re.search(r'(?i)\b(?:invoice|faktur|piutang)\b',text):
                answer='Untuk pembayaran invoice, gunakan menu Penawaran & invoice di Dashboard agar pemasukan dan piutang tidak tercatat dua kali.'
            else:answer=prepare_finance(self,d)
        elif action=='finance_report':
            if self.business_bridge is not None and self.business_bridge.token:
                try:d=freeze_report(d,datetime.now(self.s.tz))
                except (ValueError,TypeError):return 'Periode atau filter laporan tidak valid.',None
                answer,attachment=run_report(self.business_bridge,d,self.s.out_dir)
                if attachment is not None or answer.startswith('📊 Keuangan '):
                    self._set_state('last_finance_report',{'data':dict(d),'saved':int(time.time())})
            else:
                try:
                    params,fmt,detail=report_params(d)
                except (ValueError,TypeError):
                    answer='Periode atau filter laporan tidak valid.'
                else:
                    if fmt=='pdf' or detail or set(params)-{'scope'} or params['scope']=='today':
                        answer='Laporan terfilter/rincian/PDF membutuhkan integrasi Dashboard yang aktif.'
                    else:
                        answer=self._finance_report(d)
        elif action=='reminder_add':
            try:answer=self._reminder_add(dialogue.exact_time(text,d,self.s.tz))
            except (ValueError,OverflowError,TypeError):answer='Tanggal atau jam pengingat tidak jelas. Tidak ada pengingat baru.'
        elif action=='reminder_list':answer=self._reminder_list()
        elif action=='document_create':answer=self._create_draft(d)
        elif action=='document_update':answer=self._patch_draft(d.get('patch',{}))
        elif action=='document_preview':
            draft=self.db.get_draft(self.s.owner_id)
            answer=self._document_preview(draft) if draft else 'Tidak ada draft dokumen.'
        elif action=='document_confirm':
            if low in ('sudah sesuai','sudah sesuai buat pdf','sudah sesuai, buat pdf',
                       'setuju buat pdf','buat pdf','generate pdf','iya buat pdf',
                       'oke buat pdf','nggih leres buat pdf','konfirmasi dokumen'):
                answer,attachment=self._finalize()
            else:
                answer='Untuk membuat PDF, balas secara eksplisit: sudah sesuai, buat PDF.'
        elif action=='document_cancel':
            if low in ('batal','batalkan','/batal','/cancel','batal dokumen',
                       'batalkan invoice','batalkan penawaran','jangan jadi','ora dadi'):
                self.db.delete_draft(self.s.owner_id);answer='Draft dokumen dibatalkan.'
            else:answer='Perintah pembatalan tidak jelas. Draft tidak diubah.'
        elif action=='help':answer=HELP
        elif action=='chat':
            try:answer=self.ai.converse(text,history,draft)
            except RuntimeError:answer='Maaf, AI sedang tidak tersedia. Coba lagi atau gunakan /help.'
        else:answer=str(parsed.get('ambiguity') or 'Bisa jelaskan maksudnya sedikit lebih spesifik?')[:500]
        self._remember(text,answer)
        return answer,attachment
