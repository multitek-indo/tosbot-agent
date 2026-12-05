from unittest.mock import Mock
from tosbot_ai.business_bridge import BusinessBridge


def test_receivables_bridge_uses_backend_and_does_not_guess():
    b=BusinessBridge(token='x'*48)
    b.get=Mock(return_value={'outstanding':600000,'paid':400000,'overdue':600000,'count':1,'tracked_count':1,'untracked_count':0,'unknown_matching_query':2,'rows':[{'number':'INV/001','customer':'PT Example','remaining':600000,'due_date':'2020-01-01'}],'snapshot':{'available':True,'age_seconds':60}})
    assert b.answer('berapa invoice PT Example yang belum lunas?') is None
    reply=b.receivables({'q':'PT Example','status':'outstanding'})
    assert 'Rp600.000' in reply and 'INV/001' in reply and 'Belum diverifikasi: 2' in reply
    b.get.assert_called_once_with('receivables',{'q':'PT Example','status':'outstanding','limit':15})
    assert 'tidak valid' in b.receivables({'status':'wrong'})
