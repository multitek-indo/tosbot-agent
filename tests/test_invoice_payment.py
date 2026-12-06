from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
from tosbot_ai import invoice_payment as ip
from tosbot_ai.bot import _say_finance_aware,process_update

def test_payment_buttons_and_scope():
    b=Mock();b.token='x'*48
    cb='pay:'+'a'*24+':2:save'
    b.post.return_value={'text':'Preview','keyboard':[[{'text':'Simpan','callback_data':cb}]]}
    s=SimpleNamespace(owner_id=55,tz=ZoneInfo('Asia/Jakarta'),groups_enabled=True,trusted_group_admin=True,allowed_group_ids=(-10099,))
    e=SimpleNamespace(s=s,db=Mock(),business_bridge=b)
    assert ip.domain('Catat pembayaran invoice PT Example')
    assert ip.domain('Sudah dibayar invoice PT Example?')
    reply=ip.prepare(e,{'q':'Example','amount':50000,'date':'2026-12-01'})
    assert b.post.call_args.args[0]=='payment-drafts'
    assert b.post.call_args.args[1]['chat_id']==55
    tg=Mock();_say_finance_aware(tg,55,reply)
    assert tg.say.call_args.kwargs['reply_markup']['inline_keyboard']==reply.keyboard
    b.post.reset_mock()
    def click(actor,chat):
        process_update({'callback_query':{'id':'cb','from':{'id':actor},'data':cb,'message':{'message_id':1,'chat':{'id':chat,'type':'private' if chat>0 else 'supergroup'},'from':{'id':777,'is_bot':True}}}},tg,e,s,db=e.db,bot_user_id=777,business_bridge=b)
    click(99,55);b.post.assert_not_called()
    click(55,55)
    assert b.post.call_args.args[1]['actor_id']==55
    click(99,-10099)
    assert b.post.call_args.args[1]['chat_id']==-10099
    assert b.post.call_args.args[1]['actor_id']==99


def test_ambiguous_callback_does_not_remove_save_button():
    import httpx
    b=Mock();b.token='x'*48;b.post.side_effect=httpx.ReadTimeout('fixture')
    s=SimpleNamespace(owner_id=55,tz=ZoneInfo('Asia/Jakarta'))
    e=SimpleNamespace(s=s,db=Mock());tg=Mock()
    cb='pay:'+'a'*24+':2:save'
    process_update({'callback_query':{'id':'cb','from':{'id':55},'data':cb,'message':{'message_id':1,'chat':{'id':55,'type':'private'},'from':{'id':777,'is_bot':True}}}},tg,e,s,db=e.db,bot_user_id=777,business_bridge=b)
    assert not any(c.args[0]=='editMessageText' for c in tg.call.call_args_list)
    assert 'belum dapat dipastikan' in tg.say.call_args.args[1]
