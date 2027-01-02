import pytest
import httpx
from arb.quotes import JupiterPoolQuoter, QuoteUnavailable, evaluate_candidate
from arb.models import Token, WIF, WSOL
from arb.config import Settings
from arb.market import normalise_pool, find_candidates

P1='49RnewoSCJUHnQXfWTh1AjBdgR76mPZy6aCSg6hTM7BQ'
P2='Eq6UtchXHi3SSUCpMMwXxSTwA3LdC69uxtX9xG958uU1'
T=Token('WIF',WIF,6)

def pool(addr,price):
    return normalise_pool({'chainId':'solana','dexId':'raydium' if addr==P1 else 'fluxbeam',
    'pairAddress':addr,'baseToken':{'address':WIF,'symbol':'WIF'},
    'quoteToken':{'address':WSOL,'symbol':'SOL'},'priceUsd':str(price),
    'priceNative':str(price/100), 'liquidity':{'usd':200000},
    'volume':{'h24':200000},'pairCreatedAt':1700000000000},T)

@pytest.mark.asyncio
async def test_quote_validates_exact_pool_address():
    async def handler(req):
        params=dict(req.url.params)
        return httpx.Response(200,json={'inputMint':params['inputMint'],
            'outputMint':params['outputMint'],'inAmount':params['amount'],
            'outAmount':'2000000', 'routePlan':[{'bps':10000,'swapInfo':{
            'ammKey':P1, 'inputMint':params['inputMint'],'outputMint':params['outputMint'],'label':'Raydium'}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as cl:
        q=JupiterPoolQuoter(cl,'test',interval=0)
        x=await q.quote_exact_pool(WSOL,WIF,1000000,'raydium',P1)
        assert x.pool_address==P1 and x.out_amount==2000000
        with pytest.raises(QuoteUnavailable,match='DIFFERENT pool'):
            await q.quote_exact_pool(WSOL,WIF,1000000,'raydium',P2)

@pytest.mark.asyncio
async def test_quote_rejects_missing_key():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as cl:
        q=JupiterPoolQuoter(cl,'',interval=0)
        with pytest.raises(QuoteUnavailable,match='absent'):
            await q.quote_exact_pool(WSOL,WIF,1000000,'raydium',P1)

@pytest.mark.asyncio
async def test_size_cap_blocks_tiny_pool_without_quote_calls():
    one=pool(P1, .20);two=pool(P2,.23)
    from dataclasses import replace
    one=replace(one, liquidity_usd=25.51)
    c=find_candidates([one,two], Settings())[0]
    class FailQuoter:
        async def quote_exact_pool(self,*args,**kw):
            assert False, 'Should NOT request quote for too-large trade'
    result=await evaluate_candidate(c,T,Settings(),FailQuoter(),[one,two],(10.,20.,100.))
    assert all(x['status']=='SKIP_LIQUIDITY_CAP' for x in result['checks'])
    assert result['best'] is None

@pytest.mark.asyncio
async def test_candidate_quote_round_trip_returns_net_profit_with_buffers():
    one=pool(P1,.20);two=pool(P2,.23)
    c=find_candidates([one,two], Settings())[0]
    class Quoter:
        async def quote_exact_pool(self,in_mint,out_mint,in_amount,dex,pool_address):
            from arb.quotes import Quote
            # For SOL->WIF pretend 10% better buy, WIF->SOL return 20% gain overall.
            if in_mint==WSOL: out_amount=int(in_amount * 100)
            else: out_amount=int(in_amount / 100 * 1.2)
            return Quote(in_amount,out_amount,pool_address,dex,1,0)
    result=await evaluate_candidate(c,T,Settings(),Quoter(),[one,two],(10.,))
    assert result['best'] is not None
    assert result['best']['estimated_net_usd']>1

@pytest.mark.asyncio
async def test_quote_http_fail_is_unverified():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(410))) as cl:
        q=JupiterPoolQuoter(cl,'test',interval=0)
        with pytest.raises(QuoteUnavailable,match='HTTP 410'):
            await q.quote_exact_pool(WSOL,WIF,1000000,'raydium',P1)
