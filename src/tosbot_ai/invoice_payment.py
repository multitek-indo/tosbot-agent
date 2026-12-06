"""AI extracts intent; only Dashboard owns payment draft state and cash."""
import re
from datetime import datetime
import httpx

DOMAIN=re.compile(r'(?i)\b(?:invoice|faktur|piutang|tagihan)\b')
PAY=re.compile(r'(?i)\b(?:bayar|dibayar|pembayaran|pelunasan|lunas|lunasi|pelunasi|membayar|transfer|ditransfer)\b')
CALLBACK=re.compile(r'pay:([0-9a-f]{24}):(\d{1,3}):(invoice[0-4]|cash[0-4]|new|save|cancel)')

class PaymentMessage(str):
    def __new__(cls,text,keyboard):
        obj=super().__new__(cls,text);obj.keyboard=keyboard;return obj

def domain(text):return bool(DOMAIN.search(text) and PAY.search(text))

def request(bridge,path,data):
    if bridge is None or not bridge.token:return 'Integrasi pembayaran Dashboard belum aktif.'
    try:
        r=bridge.post(path,data)
        return PaymentMessage(r['text'],r['keyboard'])
    except httpx.HTTPStatusError as exc:
        try:
            detail=exc.response.json().get('detail')
            if exc.response.status_code in (400,404,409) and isinstance(detail,str):return detail
        except (ValueError,AttributeError):pass
        return 'Pembayaran belum dapat diproses. Periksa Dashboard; jangan membuat pencatatan baru sebelum memastikan status.'
    except (httpx.HTTPError,ValueError,KeyError,TypeError,ConnectionError,OSError):
        return 'Status pembayaran belum dapat dipastikan. Periksa Dashboard atau tekan tombol lama lagi; jangan mencatat ulang.'

def prepare(engine,d):
    q=d.get('q');amount=d.get('amount');day=d.get('date')
    if not isinstance(q,str) or not q.strip():return 'Invoice atau pelanggan mana yang ingin dicatat pembayarannya?'
    if type(amount) is not int or amount<=0:return 'Sebutkan nominal pembayaran dalam rupiah.'
    if day is None:day=datetime.now(engine.s.tz).date().isoformat()
    note=d.get('note') or ''
    if not isinstance(day,str) or not isinstance(note,str):return 'Tanggal atau catatan pembayaran belum jelas.'
    return request(engine.business_bridge,'payment-drafts',{'chat_id':engine.s.owner_id,'q':q.strip(),'amount':amount,'date':day,'note':note})

def callback(bridge,chat_id,actor,data):
    m=CALLBACK.fullmatch(data)
    if not m:return 'Tombol pembayaran tidak berlaku.'
    return request(bridge,'payment-drafts/action',{'chat_id':chat_id,'actor_id':actor,'token':m[1],'revision':int(m[2]),'action':m[3]})
