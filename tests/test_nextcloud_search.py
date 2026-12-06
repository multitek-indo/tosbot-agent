from types import SimpleNamespace
from unittest.mock import Mock
import json
import httpx
import pytest
from tosbot_ai import nextcloud_search as n
from tosbot_ai.bot import process_update

C=n.Config('https://cloud.example.com','search-user','Shared','fixture-password')
XML=b'''<d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">
<d:response><d:href>/remote.php/dav/files/search-user/Shared/Invoice%20Contoh.pdf</d:href>
<d:propstat><d:prop><oc:fileid>123</oc:fileid><d:resourcetype/><oc:size>2048</oc:size><d:getlastmodified>Fri, 04 Dec 2026 10:00:00 GMT</d:getlastmodified></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>
<d:response><d:href>/remote.php/dav/files/search-user/Private/Invoice%20Contoh.pdf</d:href><d:propstat><d:prop><oc:fileid>124</oc:fileid><d:resourcetype/></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>
<d:response><d:href>/remote.php/dav/files/other/Shared/Invoice%20Contoh.pdf</d:href><d:propstat><d:prop><oc:fileid>125</oc:fileid><d:resourcetype/></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>
</d:multistatus>'''

def test_live_request_contract_and_scope():
    def respond(req):
        assert req.method=='SEARCH' and req.url.path=='/remote.php/dav/'
        assert req.headers['authorization'].startswith('Basic ')
        assert b'/files/search-user/Shared' in req.content
        assert b'%invoice%' in req.content and b'%contoh%' in req.content
        return httpx.Response(207,content=XML)
    rows,limited=n.search(C,'Invoice Contoh','file',httpx.MockTransport(respond))
    assert len(rows)==1 and not limited
    r=rows[0]
    assert r['url']=='https://cloud.example.com/index.php/f/123'
    assert r['path']=='Shared/Invoice Contoh.pdf'
    assert r['modified']=='04/12/2026 17:00 WIB'
    assert n.render(rows,limited)[1][0][0]['url']==r['url']

def test_error_and_xml_validation():
    for code in (401,403,302,500):
        with pytest.raises(n.SearchError):n.search(C,'invoice','file',httpx.MockTransport(lambda req:httpx.Response(code)))
    with pytest.raises(n.SearchError):n.parse(C,b'<!DOCTYPE x [<!ENTITY x "x">]><x/>',['invoice'],'file')
    assert n.parse(C,XML,['missing'],'file')[0]==[]
    assert n.parse(C,XML,['invoice'],'folder')[0]==[]
    with pytest.raises(n.SearchError):n.keywords('tolong file')

def test_config(tmp_path):
    c=tmp_path/'c.json';p=tmp_path/'password';p.write_text('fixture-password')
    assert n.load(c,p) is None
    d={'enabled':True,'base_url':'https://cloud.example.com','username':'search-user','folder':'Shared'}
    c.write_text(json.dumps(d));assert n.load(c,p)==C
    for bad in ({'base_url':'http://cloud.example.com'},{'base_url':'https://name:pass@cloud.example.com'},{'folder':'Shared/../Private'}):
        c.write_text(json.dumps(d|bad))
        with pytest.raises(n.SearchError):n.load(c,p)

def test_natural_routing_no_ai_or_database(monkeypatch):
    assert n.classify('Cari file invoice PT Contoh')==('file','invoice PT Contoh')
    assert n.classify('Cari folder manual di Nextcloud')==('folder','manual')
    assert n.classify('File invoice ada di mana?')==('file','invoice')
    assert n.classify('Carikan invoice di Nextcloud')==('any','invoice')
    for q in ('Tampilkan dokumen','Tampilkan semua dokumen','Buat invoice PT Contoh','Cari file /etc/passwd','Cari file log di VPS','Catat pembayaran invoice PT Contoh'):
        assert n.classify(q) is None
    monkeypatch.setattr(n,'load',lambda:C)
    search=Mock(return_value=n.parse(C,XML,['invoice'],'file'));monkeypatch.setattr(n,'search',search)
    s=SimpleNamespace(owner_id=55,groups_enabled=False)
    tg=Mock();engine=Mock()
    def update(chat,user,kind):
        return {'message':{'text':'Cari file invoice','chat':{'id':chat,'type':kind},'from':{'id':user}}}
    process_update(update(55,99,'private'),tg,engine,s)
    process_update(update(-100,55,'supergroup'),tg,engine,s)
    search.assert_not_called();tg.say.assert_not_called()
    process_update(update(55,55,'private'),tg,engine,s)
    search.assert_called_once();engine.handle.assert_not_called()
    assert tg.say.call_args.kwargs['reply_markup']['inline_keyboard'][0][0]['url'].endswith('/123')


def test_trusted_group_same_search_and_addressing(monkeypatch):
    monkeypatch.setattr(n,'load',lambda:C)
    search=Mock(return_value=n.parse(C,XML,['invoice'],'file'))
    monkeypatch.setattr(n,'search',search)
    s=SimpleNamespace(owner_id=55,groups_enabled=True,trusted_group_admin=True,allowed_group_ids=(-10099,))
    tg=Mock();engine=Mock();assistant=Mock();bridge=Mock()
    def send(text,chat=-10099,user=77,**extra):
        msg={'text':text,'chat':{'id':chat,'type':'supergroup'},'from':{'id':user},
             'message_id':9,'message_thread_id':12,**extra}
        process_update({'message':msg},tg,engine,s,group_assistant=assistant,
                       bot_username='fixturebot',bot_user_id=999,business_bridge=bridge)
    send('Cari file invoice')
    send('@fixturebot Cari file invoice',chat=-10088)
    send('@fixturebot Cari file invoice',sender_chat={'id':-10099})
    send('@fixturebot Cari file invoice',**{'from':{'id':77,'is_bot':True}})
    search.assert_not_called();tg.say.assert_not_called()
    send('@fixturebot Cari file invoice')
    search.assert_called_once_with(C,'invoice','file')
    assert tg.say.call_args.args[0]==-10099
    assert tg.say.call_args.kwargs['message_thread_id']==12
    assert tg.say.call_args.kwargs['reply_to_message_id']==9
    assert tg.say.call_args.kwargs['reply_markup']['inline_keyboard'][0][0]['url'].endswith('/123')
    send('/carifile@fixturebot invoice')
    assert search.call_count==2
    reply={'from':{'id':999,'is_bot':True},'chat':{'id':-10099},'message_thread_id':12}
    send('Cari file invoice',reply_to_message=reply)
    assert search.call_count==3
    send('Cari file invoice',reply_to_message={**reply,'message_thread_id':99})
    assert search.call_count==3
    send('/carifile@otherbot invoice',reply_to_message=reply)
    assert search.call_count==3
    s.trusted_group_admin=False
    send('@fixturebot Cari file invoice')
    s.trusted_group_admin=True;s.allowed_group_ids=()
    send('@fixturebot Cari file invoice')
    s.groups_enabled=False;s.allowed_group_ids=(-10099,)
    send('@fixturebot Cari file invoice')
    assert search.call_count==3
    assert tg.say.call_count==3
    bridge.answer.assert_not_called();assistant.handle.assert_not_called();engine.handle.assert_not_called()
