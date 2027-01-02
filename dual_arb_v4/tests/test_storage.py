from arb.storage import Storage
from arb.models import Token, WIF


def test_paper_fills_and_balance(tmp_path):
    s=Storage(str(tmp_path/'test.db'), 100)
    assert any(t.mint==WIF for t in s.tokens())
    assert s.record_fill('key','WIF', 20,.5,'pool1','pool2',{'demo':True})
    assert s.balance()['simulated_balance_usd']==100.5
    assert not s.record_fill('key2','WIF', 120, 1,'pool1','pool2',{})
    assert len(s.paper_fills())==1
    s.close()


def test_add_and_remove_custom_watch(tmp_path):
    s=Storage(str(tmp_path/'db.sqlite'),10)
    tok=Token('CUSTOM','123456789ABCDEFGHJKLMNPQRSTUVWXYZ1234567',9)
    s.add_token(tok)
    assert any(x.symbol=='CUSTOM' for x in s.tokens())
    s.remove_token(tok.mint)
    assert all(x.symbol!='CUSTOM' for x in s.tokens())
    s.close()
