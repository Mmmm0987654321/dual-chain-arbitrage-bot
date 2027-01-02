from dataclasses import replace
import asyncio
import httpx
import pytest
from arb.models import WIF, WSOL, Token
from arb.intelligence import decode_token, security_flags, SPL_TOKEN, JupiterTokenIntel
from arb.config import Settings
from arb.market import normalise_pool, find_candidates, eligible
from arb.price_impact import cpmm_model, dex_pair_statistics

P1='49RnewoSCJUHnQXfWTh1AjBdgR76mPZy6aCSg6hTM7BQ'
P2='Eq6UtchXHi3SSUCpMMwXxSTwA3LdC69uxtX9xG958uU1'


def profile(verified=True):
    return {'id':WIF,'symbol':'WIF','decimals':6,'isVerified':verified,
            'organicScore':75,'mcap':5000000,'fdv':8500000,'liquidity':500000,
            'holderCount':30000,'tokenProgram':SPL_TOKEN,
            'audit':{'mintAuthorityDisabled':True,'freezeAuthorityDisabled':True,'topHoldersPercentage':25}}


def row(address,price,dex='raydium',liq=200000,quote=WSOL):
    return {'chainId':'solana','dexId':dex,'pairAddress':address,
            'baseToken':{'address':WIF,'symbol':'WIF'},
            'quoteToken':{'address':quote,'symbol':'SOL'},
            'priceUsd':str(price),'priceNative':str(price/100),
            'liquidity':{'usd':liq},'volume':{'h24':100000},
            'txns':{'h24':{'buys':150,'sells':120}},'marketCap':5000000,
            'pairCreatedAt':1700000000000}


def test_valid_advanced_token_security_flags():
    item=decode_token(profile(),WIF)
    assert item and item.market_cap_usd==5000000
    assert security_flags(item,Settings())==[]


def test_bad_mint_and_suspicious_and_unverified_are_rejected():
    p=profile(False)
    p['audit']['isSus']=True
    item=decode_token(p)
    assert set(['NOT_VERIFIED','SUSPICIOUS_TOKEN']) <= set(security_flags(item,Settings()))
    assert decode_token(p,'JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN') is None


def test_market_cap_and_concentration_limits():
    p=profile();p['mcap']=100;p['audit']['topHoldersPercentage']=93
    flags=security_flags(decode_token(p),Settings())
    assert 'MARKET_CAP_OUT_OF_RANGE' in flags
    assert 'HOLDER_CONCENTRATION_UNKNOWN_OR_HIGH' in flags


def test_token_2022_and_unknown_security_block():
    p=profile();p['tokenProgram']='Token2022Program'
    assert 'UNSUPPORTED_TOKEN_PROGRAM_OR_TAX_UNKNOWN' in security_flags(decode_token(p),Settings())
    assert 'UNKNOWN_TOKEN_SECURITY' in security_flags(None,Settings())


def test_unsupported_quote_rejected_even_if_spread():
    untrusted='FjA8q17hX2qckkDr7pn54BzWrVUYFkCSWPZxDo4LVoVz'
    t=Token('WIF',WIF,6)
    a=normalise_pool(row(P1,.21,quote=untrusted),t)
    b=normalise_pool(row(P2,.25,quote=untrusted),t)
    c=find_candidates([a,b],Settings())[0]
    assert 'QUOTE_ASSET_UNSUPPORTED' in c.risk_flags
    assert not eligible(c,Settings())


def test_cpmm_sizing_blocks_100_on_25_dollar_pool():
    t=Token('WIF',WIF,6)
    a=normalise_pool(row(P1,.20,liq=25.51),t)
    b=normalise_pool(row(P2,.30,liq=200000),t)
    res=cpmm_model(a,b,[10,20,100])
    assert all(r['status']=='LIQUIDITY_LIMIT' for r in res)


def test_cpmm_model_trade_size_and_dex_stats():
    t=Token('WIF',WIF,6)
    a=normalise_pool(row(P1,.20,dex='raydium'),t)
    b=normalise_pool(row(P2,.22,dex='orca'),t)
    model=cpmm_model(a,b,[10,20,50,100])
    assert len(model)==4 and all(x['status']=='CPMM_MODEL_ONLY' for x in model)
    c=find_candidates([a,b],Settings())[0]
    stats=dex_pair_statistics([c])
    assert stats[0]['dex_pair']=='orca / raydium'
    assert stats[0]['seen']==1


@pytest.mark.asyncio
async def test_jupiter_token_metadata_and_discovery_are_mint_verified():
    import json
    async def handler(req):
        if '/toptraded/' in str(req.url):return httpx.Response(200,json=[profile()])
        return httpx.Response(200,json=[profile(),{**profile(),'id':'bad'}])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        api=JupiterTokenIntel(client,'key')
        api._interval=0
        d=await api.discover('toptraded',30)
        assert len(d)==1
        tokens=await api.resolve([WIF])
        assert list(tokens)==[WIF]

def test_quote_side_token_normalised_with_correct_price_and_usd():
    token=Token('WIF', WIF, 6)
    # USDC $1, with priceNative=4.0 WIF per USDC means WIF is $0.25
    from arb.models import USDC
    flipped={'chainId':'solana','dexId':'orca','pairAddress':P1,
         'baseToken':{'address':USDC,'symbol':'USDC'},
         'quoteToken':{'address':WIF,'symbol':'WIF'},
         'priceUsd':'1.0','priceNative':'4.0',
         'liquidity':{'usd':100000},'volume':{'h24':20000},
         'txns':{'h24':{'buys':10,'sells':30}},'pairCreatedAt':1700000000000}
    p=normalise_pool(flipped,token)
    assert p and p.quote_mint==USDC and p.price_usd==0.25
    assert p.price_native==0.25
    assert p.market_cap_usd is None  # base's market cap must not be attributed to WIF
