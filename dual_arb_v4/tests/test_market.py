from dataclasses import replace
from arb.config import Settings
from arb.market import normalise_pool, find_candidates, eligible, validate_mint, robust_quote_usd
from arb.models import Token, Pool, WIF, WSOL

T = Token('WIF', WIF, 6)
P1='49RnewoSCJUHnQXfWTh1AjBdgR76mPZy6aCSg6hTM7BQ'
P2='Eq6UtchXHi3SSUCpMMwXxSTwA3LdC69uxtX9xG958uU1'

def raw(p=P1, price=0.23, native=0.0023, mint=WIF, quote=WSOL, liquidity=300000):
    return dict(chainId='solana',dexId='raydium',pairAddress=p,baseToken={'address':mint,'symbol':'WIF'},quoteToken={'address':quote,'symbol':'SOL'},priceUsd=str(price),priceNative=str(native),liquidity={'usd':liquidity},volume={'h24':60000},txns={'h24':{'buys':80,'sells':75}},pairCreatedAt=1700000000000)

def test_full_mint_check_rejects_same_symbol_fake():
    x=raw(mint='7jK4JaMdjRwXsNQkufWsgpVCY7m8Ec6A13dWHjYWLT69')
    assert normalise_pool(x,T) is None

def test_incorrect_chain_skipped():
    x=raw();x['chainId']='ethereum'
    assert normalise_pool(x,T) is None

def test_reject_missing_prices():
    assert normalise_pool(raw(price=0),T) is None

def test_positive_base58_format():
    assert validate_mint(WIF) and validate_mint(WSOL)
    assert not validate_mint('O0Il bad')

def test_same_mint_and_quote_candidates():
    a=normalise_pool(raw(price=0.2,native=0.002),T)
    b=normalise_pool(raw(p=P2,price=0.23,native=0.0023),T)
    results=find_candidates([a,b],Settings())
    assert len(results)==1
    assert results[0].buy.address==P1
    assert results[0].sell.address==P2
    assert round(results[0].spread_pct,2)==15

def test_no_candidate_for_unmatched_quote_mint():
    a=normalise_pool(raw(price=0.2,native=0.002),T)
    b=normalise_pool(raw(p=P2,price=0.23,native=0.23,quote='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'),T)
    assert find_candidates([a,b],Settings())==[]

def test_tiny_pool_is_flagged_and_not_eligible():
    a=normalise_pool(raw(price=0.2,native=0.002,liquidity=25.51),T)
    b=normalise_pool(raw(p=P2,price=0.23,native=0.0023),T)
    c=find_candidates([a,b],Settings())[0]
    assert 'LOW_LIQUIDITY' in c.risk_flags and not eligible(c,Settings())

def test_high_spread_flagged():
    a=normalise_pool(raw(price=0.1,native=0.001),T)
    b=normalise_pool(raw(p=P2,price=0.3,native=0.003),T)
    c=find_candidates([a,b],Settings())[0]
    assert 'EXTREME_SPREAD' in c.risk_flags

def test_quote_usd_from_deep_pool():
    a=normalise_pool(raw(price=0.2,native=0.002,liquidity=100),T)
    b=normalise_pool(raw(p=P2,price=0.3,native=0.002,liquidity=900000),T)
    assert robust_quote_usd([a,b],WSOL)==150.0

def test_no_duplicate_candidate_same_address():
    a=normalise_pool(raw(price=0.2,native=0.002),T)
    b=replace(a,price_native=0.003,price_usd=0.3)
    assert find_candidates([a,b],Settings()) == []
