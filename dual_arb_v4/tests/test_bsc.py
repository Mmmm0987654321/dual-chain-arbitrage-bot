import math
import pytest
from arb.bsc import (WBNB,USDT,CAKE,parse_pool,candidates_from_pools,
                     calc_cpmm,quote_v2_reserves,parse_tax,token_security,
                     clean_address,BscMonitor)

A='0x'+'1'*40
B='0x'+'2'*40
C='0x'+'3'*40

def row(token=CAKE, pair=A, dex='pancakeswap', price='0.3', quote=USDT,
        liq=20000, native='0.3'):
    return {'chainId':'bsc','baseToken':{'address':token,'symbol':'CAKE'},
            'quoteToken':{'address':quote,'symbol':'USDT'},
            'pairAddress':pair,'dexId':dex,'priceUsd':price,'priceNative':native,
            'liquidity':{'usd':liq},'volume':{'h24':25000},
            'marketCap':10e7,'fdv':13e7,'pairCreatedAt':1600000000000,
            'txns':{'h24':{'buys':50,'sells':50}}}


def test_bsc_normalisation():
    p=parse_pool(row(),CAKE)
    assert p and p['price_usd']==pytest.approx(0.3)
    assert p['mint']==CAKE and p['quote']==USDT
    assert p['address']==A


def test_token_quote_side_inversion():
    r=row(token=USDT,quote=CAKE,price='1.5',native='5')
    p=parse_pool(r,CAKE)
    assert p['price_usd']==pytest.approx(0.3)
    assert p['price_native']==pytest.approx(.2)
    assert p['quote']==USDT


def test_other_chain_and_wrong_contract_rejected():
    r=row()
    assert parse_pool({**r,'chainId':'solana'},CAKE) is None
    assert parse_pool(r,B) is None
    assert parse_pool({**r,'pairAddress':'invalid'},CAKE) is None
    assert clean_address('0x123') is None


def test_candidates_require_same_mint_and_quote():
    p=parse_pool(row(pair=A,dex='pancakeswap',price='1',native='1'),CAKE)
    q=parse_pool(row(pair=B,dex='biswap',price='1.2',native='1.2'),CAKE)
    assert len(candidates_from_pools([p,q]))==1
    assert candidates_from_pools([p,{**q,'mint':B}])==[]
    assert candidates_from_pools([p,{**q,'quote':WBNB}])==[]


def test_tax_fraction_units_and_missing_blocked():
    assert parse_tax('0.05')==0.05
    assert parse_tax('5') is None
    assert parse_tax('') is None
    assert not token_security(None)['passed']
    assert not token_security({'is_honeypot':'1','buy_tax':'0','sell_tax':'0','is_open_source':'1'})['passed']
    assert not token_security({'is_honeypot':'0','buy_tax':'0.03','sell_tax':'0.00','is_open_source':'1'})['passed']


def test_trusted_goplus_zero_tax():
    r=token_security({'is_honeypot':'0','buy_tax':'0.00','sell_tax':'0.01','is_open_source':'1'})
    assert r['passed']
    assert r['sell_tax']==.01


def test_cpmm_slippage_and_tax():
    p={'mint':CAKE,'quote':USDT,'price_usd':1.,'liquidity_usd':50000}
    q={'mint':CAKE,'quote':USDT,'price_usd':1.08,'liquidity_usd':50000}
    a=calc_cpmm(p,q,20,30,0,0,.12,.03)
    b=calc_cpmm(p,q,20,30,.02,.02,.12,.03)
    assert a['net_usd']>b['net_usd']
    assert a['status']=='CPMM_MODEL_ONLY'
    assert calc_cpmm(p,q,5000,30,0,0,.12,.03)['status']=='LIQUIDITY_CAP'
    assert calc_cpmm(p,{**q,'quote':WBNB},20,30,0,0,.12)['status']=='TOKEN_PAIR_MISMATCH'


def test_onchain_reserve_quote_model():
    p={'mint':CAKE,'quote':USDT,'price_usd':1.,'quote_usd':1,'liquidity_usd':50000}
    q={'mint':CAKE,'quote':USDT,'price_usd':1.10,'quote_usd':1,'liquidity_usd':50000}
    r=quote_v2_reserves(p,q,{'token':25000,'quote':25000},
                       {'token':22727.272727,'quote':25000},20,30,0,0,.12)
    assert r['net_usd']>0
    assert r['status']=='ONCHAIN_V2_RESERVE_MODEL'


def test_budget_defaults():
    m=BscMonitor()
    assert m.balance_usd==50
    assert max(m.sizes)<=45
    assert m.max_trade_usd==45
    assert not m.rpc_url or m.rpc_url.startswith('http')

@pytest.mark.asyncio
async def test_v2_reserve_address_matching(monkeypatch):
    monitor=BscMonitor()
    async def fake(to,method):
        if method=='0x0dfe1681':return '0x'+'0'*24+CAKE[2:]
        if method=='0xd21220a7':return '0x'+'0'*24+USDT[2:]
        if method=='0x0902f1ac':return '0x'+''.join(hex(x)[2:].rjust(64,'0') for x in (250000000000000000000,250000000000000000000,0))
        if method=='0x313ce567':return '0x12'
        raise ValueError(method)
    monkeypatch.setattr(monitor,'_call',fake)
    data=await monitor.v2_reserves({'address':A,'mint':CAKE,'quote':USDT})
    assert data['token']==pytest.approx(250)
    assert data['quote']==pytest.approx(250)
    with pytest.raises(ValueError):await monitor.v2_reserves({'address':A,'mint':CAKE,'quote':WBNB})
