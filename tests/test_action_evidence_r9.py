from unittest.mock import Mock
from tosbot_ai.ai import AI,validate_action
from tosbot_ai.config import Settings

def proposed(action='reminder_add'):
    return {'action':action,'data':{'title':'fixture','due':'2026-12-08T09:00:00'}}

def test_future_statement_is_not_instruction():
    text='Rencana bayar invoice PT Contoh besok 1 juta, belum dibayar'
    for action in ('reminder_add','receivables_report','invoice_payment_prepare','finance_add'):
        assert validate_action(text,proposed(action))['action']=='clarify'
    assert validate_action('Berapa sisa tagihan PT Contoh?',proposed('receivables_report'))['action']=='receivables_report'

def test_reminder_evidence():
    for text in ('Ingatkan besok untuk bikin invoice PT Contoh','Buat pengingat hari Senin untuk cek stok','Jangan ingatkan saya besok jam 9','Ojo elingke jam 8','Besok bayar pelanggan jam 9'):
        assert validate_action(text,proposed())['action']=='clarify',text
    for text in ('Ingatkan besok jam 9 bayar listrik','Ingetin pukul 09.30 besok','Ingatkan saya 30 menit lagi','Buat pengingat tiap Jumat jam tiga sore','Ingatkan besok 09:30','Elingke aku jam 8'):
        assert validate_action(text,proposed())['action']=='reminder_add',text

def test_guard_runs_after_model_and_does_not_retry():
    a=AI(Settings.load())
    a._complete=Mock(return_value='{"action":"reminder_add","data":{"title":"fixture","due":"2026-12-08T09:00:00"}}')
    assert a.understand('Ingatkan besok untuk bikin invoice PT Contoh',[],None)['action']=='clarify'
    a._complete.assert_called_once()

def test_guard_after_repair():
    a=AI(Settings.load())
    a._complete=Mock(side_effect=['{"action":"clarify","data":{}}','{"action":"reminder_add","data":{"title":"fixture","due":"2026-12-08T09:00:00"}}'])
    assert a.understand('Rencana bayar invoice PT Contoh besok 1 juta, belum dibayar',[],None)['action']=='clarify'
    assert a._complete.call_count==2
