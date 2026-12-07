"""Read-only Nextcloud metadata search, isolated from AI and business writes."""
from __future__ import annotations
import json, logging, re, time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import httpx

CONFIG=Path('/etc/tosbot-ai/nextcloud-search.json')
PASSWORD=Path('/etc/tosbot-ai/nextcloud-search.password')
LOG=logging.getLogger(__name__)
DAV='{DAV:}'
OC='{http://owncloud.org/ns}'
NS={'d':'DAV:','oc':'http://owncloud.org/ns'}
LIMIT=16
DISPLAY=5
MAX_RESPONSE=1024*1024
HELP='Cari file di Nextcloud: contoh “Cari file invoice PT Contoh”, “Cari folder manual”, atau /carifile invoice. Kata pencarian harus ada pada nama file/folder; belum mencari isi dokumen.'

class SearchError(Exception):
    """A user-facing error without credentials, URLs or response body."""

@dataclass(frozen=True)
class Config:
    base:str
    user:str
    scope:str
    password:str

def classify(text):
    t=text.strip()
    if re.fullmatch(r'(?i)(?:cek|lihat|periksa)\s+status\s+nextcloud(?:\s+office)?[.!?]*',t):return 'status',''
    if re.fullmatch(r'(?i)status\s+nextcloud(?:\s+office)?[.!?]*',t):return 'status',''
    if t.casefold()=='/routecheck':return 'routecheck',''
    command=re.fullmatch(r'(?is)/(carifile|carifolder|nextcloudstatus)(?:@\w+)?(?:\s+(.*))?',t)
    if command:
        return {'carifile':'file','carifolder':'folder','nextcloudstatus':'status'}[command[1].lower()],(command[2] or '').strip()
    # Keep explicit local filesystem requests and other business commands intact.
    if re.fullmatch(r'(?i)(?:tolong\s+)?tampilkan\s+(?:semua\s+)?(?:dokumen|file|berkas|folder)[.!?]*',t):return None
    if re.search(r'(?i)\b(?:di|dalam|pada)\s+(?:vps|server|lokal)\b',t):return None
    m=re.fullmatch(r'(?is)(?:tolong\s+|mas\s+|pak\s+)?(?:cari(?:kan)?|temukan|tampilkan)\s+(file|berkas|dokumen|folder)\b\s*(.*)',t)
    if m:kind='folder' if m[1].lower()=='folder' else 'file';q=m[2]
    else:
        m=re.fullmatch(r'(?is)(?:tolong\s+)?cari(?:kan)?\s+(.+?)\s+(?:di|dalam)\s+nextcloud[?!.]*',t)
        if m:kind='any';q=m[1]
        else:
            m=re.fullmatch(r'(?is)(file|berkas|dokumen|folder)\s+(.+?)\s+(?:ada\s+)?di\s+mana[?!.]*',t)
            if not m:return None
            kind='folder' if m[1].lower()=='folder' else 'file';q=m[2]
    q=re.sub(r'(?i)\s+(?:di|dalam)\s+nextcloud(?:\s+office)?[?!.]*$','',q).strip()
    if q.startswith(('/', './','../','~')):return None
    return kind,q

def load(config_path=None,password_path=None):
    config_path=config_path or CONFIG
    password_path=password_path or PASSWORD
    if not config_path.exists():return None
    try:
        d=json.loads(config_path.read_text(encoding='utf-8'))
        if d.get('enabled') is not True:return None
        base=d['base_url'].rstrip('/')
        u=urlsplit(base)
        if u.scheme!='https' or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
            raise ValueError('origin')
        # No path traversal or cross-user scope.
        user=d['username']
        if not isinstance(user,str) or not re.fullmatch(r'[A-Za-z0-9_.@+-]{1,128}',user) or user in ('.','..'):raise ValueError('user')
        scope=d.get('folder','').strip('/')
        if scope and any(not p or p in ('.','..') or any(ord(c)<32 for c in p) or '\\' in p for p in scope.split('/')):
            raise ValueError('folder')
        password=password_path.read_text(encoding='utf-8').strip()
        if not password or len(password)>512 or any(ord(c)<32 for c in password):raise ValueError('password')
        return Config(base,user,scope,password)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        raise SearchError('Konfigurasi pencarian Nextcloud belum valid. Hubungi engineer.') from None

def keywords(q):
    if len(q)>240:raise SearchError('Kata pencarian maksimal 240 karakter.')
    stop={'yang','untuk','saya','tolong','dong','ya','nama','bernama','dengan','file','dokumen','berkas','folder','nextcloud'}
    # Keep numbers and filename punctuation only as safe literal word tokens.
    # Split punctuation: INV-001 matches names with either spaces or hyphens.
    ts=list(dict.fromkeys(w.casefold() for w in re.findall(r'[^\W_]+',q) if w.casefold() not in stop))
    if not ts:raise SearchError(HELP)
    if len(ts)>8 or any(len(t)>64 for t in ts):raise SearchError('Gunakan maksimal 8 kata kunci nama file/folder yang spesifik.')
    return ts

def search_body(c,terms,kind):
    root=ET.Element(DAV+'searchrequest')
    basic=ET.SubElement(root,DAV+'basicsearch')
    props=ET.SubElement(ET.SubElement(basic,DAV+'select'),DAV+'prop')
    for tag in (OC+'fileid',DAV+'displayname',DAV+'getlastmodified',DAV+'resourcetype',OC+'size'):
        ET.SubElement(props,tag)
    scope=ET.SubElement(ET.SubElement(basic,DAV+'from'),DAV+'scope')
    ET.SubElement(scope,DAV+'href').text='/files/'+quote(c.user,safe='')+('/'+quote(c.scope,safe='/') if c.scope else '')
    ET.SubElement(scope,DAV+'depth').text='infinity'
    where=ET.SubElement(basic,DAV+'where')
    filters=len(terms)+(kind in ('file','folder'))
    parent=ET.SubElement(where,DAV+'and') if filters>1 else where
    for t in terms:
        node=ET.SubElement(parent,DAV+'like')
        ET.SubElement(ET.SubElement(node,DAV+'prop'),DAV+'displayname')
        ET.SubElement(node,DAV+'literal').text='%'+t+'%'
    if kind=='file':ET.SubElement(ET.SubElement(parent,DAV+'not'),DAV+'is-collection')
    if kind=='folder':ET.SubElement(parent,DAV+'is-collection')
    order=ET.SubElement(ET.SubElement(basic,DAV+'orderby'),DAV+'order')
    ET.SubElement(ET.SubElement(order,DAV+'prop'),DAV+'getlastmodified')
    ET.SubElement(order,DAV+'descending')
    ET.SubElement(ET.SubElement(basic,DAV+'limit'),DAV+'nresults').text=str(LIMIT)
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)

def clean(value,limit):
    # Telegram receives plain text, not model instructions or HTML.
    return ''.join(ch if ch.isprintable() and ord(ch) not in range(0x202a,0x202f) and ord(ch) not in range(0x2066,0x206a) else ' ' for ch in value)[:limit]

def parse(c,raw,terms,kind):
    try:
        xml=raw.decode('utf-8')
        if '\0' in xml or re.search(r'(?i)<!\s*(?:DOCTYPE|ENTITY)',xml):raise ValueError('unsafe XML')
        root=ET.fromstring(xml)
        if root.tag!=DAV+'multistatus':raise ValueError('not DAV')
    except (UnicodeError,ValueError,ET.ParseError):
        raise SearchError('Respons pencarian Nextcloud tidak valid.') from None
    results=[];seen=set();responses=root.findall(DAV+'response')
    prefix='/remote.php/dav/files/'+c.user+'/'
    for row in responses:
        href=row.findtext(DAV+'href') or ''
        try:
            h=urlsplit(href)
            if h.scheme or h.netloc:
                if (h.scheme,h.netloc)!=(urlsplit(c.base).scheme,urlsplit(c.base).netloc):continue
            path=unquote(h.path,errors='strict')
        except (ValueError,UnicodeError):continue
        if not path.startswith(prefix):continue
        relative=path[len(prefix):].rstrip('/')
        if not relative or any(p in ('','.','..') for p in relative.split('/')):continue
        if c.scope and not relative.startswith(c.scope+'/'):continue
        props={}
        for ps in row.findall(DAV+'propstat'):
            if not re.search(r'\s200(?:\s|$)',ps.findtext(DAV+'status') or ''):continue
            pr=ps.find(DAV+'prop')
            if pr is not None:props.update({x.tag:x for x in pr})
        def value(tag):
            el=props.get(tag)
            return (el.text or '') if el is not None else ''
        name=relative.rsplit('/',1)[-1]
        fid=value(OC+'fileid')
        if not re.fullmatch(r'[1-9]\d{0,19}',fid) or fid in seen:continue
        # Unknown resource type cannot safely satisfy a file/folder filter.
        typ=props.get(DAV+'resourcetype')
        if typ is None:continue
        folder=typ.find(DAV+'collection') is not None
        if (kind=='file' and folder) or (kind=='folder' and not folder):continue
        if not all(t in name.casefold() for t in terms):continue
        date='-'
        try:date=parsedate_to_datetime(value(DAV+'getlastmodified')).astimezone(ZoneInfo('Asia/Jakarta')).strftime('%d/%m/%Y %H:%M WIB')
        except (ValueError,TypeError,OverflowError):pass
        size=value(OC+'size')
        try:size=int(size)
        except (ValueError,TypeError):size=None
        seen.add(fid)
        results.append({'name':clean(name,160),'path':clean(relative,260),'folder':folder,
                        'modified':date,'size':size,'url':c.base+'/index.php/f/'+fid})
    return results[:DISPLAY],len(responses)>=LIMIT or len(results)>DISPLAY

def search(c,q,kind='file',transport=None):
    if kind not in ('file','folder','any'):raise SearchError('Jenis pencarian tidak valid.')
    terms=keywords(q)
    body=search_body(c,terms,kind)
    try:
        start=time.monotonic()
        with httpx.Client(auth=(c.user,c.password),timeout=httpx.Timeout(12,connect=5),
                          follow_redirects=False,trust_env=False,transport=transport) as client:
            with client.stream('SEARCH',c.base+'/remote.php/dav/',content=body,headers={'Content-Type':'text/xml; charset=utf-8','Accept':'application/xml'}) as r:
                if r.status_code in (401,403):raise SearchError('Akses Nextcloud ditolak. Periksa app password dan izin folder.')
                if r.status_code in (404,405,501):raise SearchError('Endpoint WebDAV SEARCH tidak tersedia atau folder scope tidak ditemukan.')
                if r.status_code!=207:raise SearchError('Nextcloud gagal merespons pencarian (HTTP '+str(r.status_code)+').')
                raw=bytearray()
                for chunk in r.iter_bytes(chunk_size=8192):
                    raw.extend(chunk)
                    if len(raw)>MAX_RESPONSE or time.monotonic()-start>20:raise SearchError('Respons pencarian terlalu besar/lama. Gunakan kata kunci lebih spesifik.')
                return parse(c,bytes(raw),terms,kind)
    except httpx.HTTPError:
        raise SearchError('Koneksi Nextcloud gagal. Periksa DNS, TLS, tunnel, atau jaringan VPS.') from None

def render(rows,limited):
    if not rows:
        return 'Tidak ditemukan kandidat dengan kata kunci tersebut dalam hasil Nextcloud yang diizinkan.'+(' Batas kandidat tercapai; persempit kata kunci.' if limited else '')+'\nCoba bagian nama file yang berbeda. Pencarian ini bukan pencarian isi dokumen.'
    lines=['Hasil pencarian Nextcloud (nama file/folder):']
    buttons=[]
    for i,r in enumerate(rows,1):
        lines.append(f"{i}. {'Folder' if r['folder'] else 'File'}: {r['name']}\nLokasi: /{r['path']}\nModifikasi: {r['modified']}")
        if not r['folder'] and isinstance(r['size'],int) and r['size']>=0:
            lines[-1]+=f"\nUkuran: {r['size']/1024:.1f} KB"
        buttons.append([{'text':f"Buka {i} — "+r['name'][:40],'url':r['url']}])
    lines.append('Tautan memerlukan login dan izin Nextcloud. '+('Hasil dibatasi; persempit kata kunci jika perlu.' if limited else 'Hasil tidak menjamin seluruh dokumen relevan ditemukan.'))
    return '\n\n'.join(lines),buttons

def route(update,tg,s):
    msg=update.get('message') or {}
    parsed=classify(str(msg.get('text') or ''))
    if parsed is None:return False
    user=msg.get('from') or {};chat=msg.get('chat') or {}
    if (chat.get('type')!='private' or chat.get('id')!=s.owner_id or user.get('id')!=s.owner_id
        or user.get('is_bot') or msg.get('sender_chat')):return True
    return _respond(tg,s.owner_id,parsed)

def route_group(update,tg,s,clean):
    """Caller has checked addressing; reuse the explicit trusted-group ACL."""
    parsed=classify(clean)
    if parsed is None:return False
    msg=update.get('message') or {}
    chat=msg.get('chat') or {};user=msg.get('from') or {}
    chat_id=chat.get('id')
    if (chat.get('type') not in ('group','supergroup') or not isinstance(chat_id,int)
        or not getattr(s,'groups_enabled',False) or not getattr(s,'trusted_group_admin',False)
        or chat_id not in getattr(s,'allowed_group_ids',())
        or not isinstance(user.get('id'),int) or user.get('is_bot') or msg.get('sender_chat')):
        return True
    # The shared group router strips our verified @username. A remaining
    # command suffix belongs to a different bot and must not run this tool.
    if re.match(r'^/\w+@\w+',clean):return True
    return _respond(tg,chat_id,parsed,reply_to_message_id=msg.get('message_id'),
                    message_thread_id=msg.get('message_thread_id'))

def _respond(tg,chat_id,parsed,**kwargs):
    kind,q=parsed
    def say(body,**extra):tg.say(chat_id,body,**kwargs,**extra)
    try:
        if kind=='routecheck':
            say('TosBot R13 · Nextcloud router aktif · kanal '+('trusted group' if chat_id<0 else 'private owner')+'. Gunakan /nextcloudstatus untuk menguji koneksi.');return True
        c=load()
        if c is None:say('Pencarian Nextcloud belum diaktifkan. Hubungi engineer.');return True
        if kind=='status':
            # A real read-only search confirms endpoint/auth, not every folder.
            search(c,'tosbot-healthcheck-nonexistent-marker','any')
            say('Nextcloud SEARCH merespons. Akun/folder yang dikonfigurasi dapat dicari.');return True
        rows,limited=search(c,q,kind)
        result=render(rows,limited)
        if isinstance(result,str):say(result)
        else:
            body,buttons=result
            say(body,reply_markup={'inline_keyboard':buttons})
    except SearchError as exc:say(str(exc))
    except Exception:
        LOG.warning('Nextcloud search failed (details redacted)')
        say('Pencarian Nextcloud mengalami kendala. Hubungi engineer.')
    return True

def main():
    # CLI health probe: never print names, paths, passwords, or response bodies.
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('--check',action='store_true',required=True)
    ap.add_argument('--query',default='tosbot-healthcheck-nonexistent-marker')
    args=ap.parse_args()
    try:
        c=load()
        if c is None:raise SearchError('Pencarian Nextcloud belum aktif.')
        rows,limited=search(c,args.query,'any')
        print('NEXTCLOUD SEARCH: PASS; displayed candidates:',len(rows),'limited:',limited)
    except SearchError as exc:raise SystemExit(str(exc)) from None

if __name__=='__main__':main()
