"""BNB Chain spot DEX scanner. No signing, approvals, bridging or order submission.

DEX Screener observations are NOT executable prices. Optional on-chain CPMM
reserve checks improve the quote model for V2-style pools but do not prove a
profitable executable round trip: fee tiers, tokens taxes, MEV and time drift.
"""
from __future__ import annotations
import asyncio
import math
import os
import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
import httpx

DEX_API = 'https://api.dexscreener.com'
GT_API = 'https://api.geckoterminal.com/api/v2'
GOPLUS_API = 'https://api.gopluslabs.io/api/v1/token_security/56'
WBNB = '0xbb4cdb9cbd36b01bd1cbaebf2de08d9173bc095c'
USDT = '0x55d398326f99059ff775485246999027b3197955'
USDC = '0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d'
CAKE = '0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82'
QUOTE_MINTS = {WBNB, USDT, USDC}
HEX_ADDRESS = re.compile(r'^0x[0-9a-fA-F]{40}$')


def clean_address(value: str) -> str | None:
    return str(value).lower() if HEX_ADDRESS.fullmatch(str(value)) else None


def number(value: Any) -> float | None:
    try:
        v = float(value)
        return v if math.isfinite(v) and v >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_tax(value: Any) -> float | None:
    """GoPlus buy_tax/sell_tax use 0-1 fractions, NOT percentage units."""
    if value is None or value == '': return None
    x = number(value)
    return x if x is not None and x <= 1 else None


def token_security(raw: dict | None, *, max_tax: float = 0.02) -> dict:
    if not isinstance(raw, dict):
        return {'passed': False, 'flags': ['SECURITY_UNKNOWN'], 'buy_tax': None,
                'sell_tax': None, 'tax_units': 'fraction', 'source': 'GoPlus BSC'}
    bad_fields = ['is_honeypot', 'cannot_buy', 'cannot_sell_all', 'slippage_modifiable',
                  'transfer_pausable', 'is_blacklisted', 'trading_cooldown',
                  'hidden_owner', 'owner_change_balance', 'anti_whale_modifiable']
    flags = []
    for key in bad_fields:
        if raw.get(key) == '1': flags.append(key.upper())
    buy_tax, sell_tax = parse_tax(raw.get('buy_tax')), parse_tax(raw.get('sell_tax'))
    if buy_tax is None or sell_tax is None: flags.append('TAX_UNKNOWN')
    elif buy_tax > max_tax or sell_tax > max_tax: flags.append('TAX_TOO_HIGH')
    if raw.get('is_honeypot') is None: flags.append('HONEYPOT_CHECK_UNKNOWN')
    if raw.get('is_open_source') != '1': flags.append('SOURCE_NOT_VERIFIED')
    return {'passed': not flags, 'flags': flags, 'buy_tax': buy_tax,
            'sell_tax': sell_tax, 'tax_units':'fraction', 'source':'GoPlus BSC'}


def parse_pool(row: dict, mint: str) -> dict | None:
    if row.get('chainId') != 'bsc': return None
    base, quote = row.get('baseToken') or {}, row.get('quoteToken') or {}
    b, q = clean_address(base.get('address')), clean_address(quote.get('address'))
    if not b or not q or b == q or mint not in (b, q): return None
    inverted = q == mint
    other = b if inverted else q
    if other not in QUOTE_MINTS: return None
    price_native, price_usd = number(row.get('priceNative')), number(row.get('priceUsd'))
    if not price_native or not price_usd: return None
    if inverted:
        price_usd, price_native = price_usd / price_native, 1 / price_native
    liq = number((row.get('liquidity') or {}).get('usd'))
    if not liq or not (addr := clean_address(row.get('pairAddress'))): return None
    created = row.get('pairCreatedAt')
    return {'symbol':str(quote.get('symbol') if inverted else base.get('symbol') or '?')[:25],
            'mint':mint, 'quote':other, 'quote_symbol':str(base.get('symbol') if inverted else quote.get('symbol') or '?')[:20],
            'dex':str(row.get('dexId') or 'unknown')[:30], 'address':addr,
            'price_usd':price_usd, 'price_native':price_native,
            'quote_usd':price_usd / price_native,
            'liquidity_usd':liq, 'volume_h24':number((row.get('volume') or {}).get('h24')) or 0.,
            'market_cap_usd':number(row.get('marketCap')),
            'fdv_usd':number(row.get('fdv')),
            'buys_h24':int(((row.get('txns') or {}).get('h24') or {}).get('buys') or 0),
            'sells_h24':int(((row.get('txns') or {}).get('h24') or {}).get('sells') or 0),
            'created_ms':int(created) if isinstance(created, (int,float)) else None,
            'url':f'https://dexscreener.com/bsc/{addr}', 'labels':row.get('labels') or []}


def candidates_from_pools(pools: list[dict], min_gap: float = 0.1) -> list[dict]:
    groups=defaultdict(list)
    for p in pools: groups[(p['mint'], p['quote'])].append(p)
    out=[]
    for _,group in groups.items():
        group.sort(key=lambda p:p['price_native'])
        for ix,buy in enumerate(group):
            for sell in group[ix+1:]:
                if buy['address']==sell['address']: continue
                gap=(sell['price_native']/buy['price_native']-1)*100
                if gap<min_gap: continue
                out.append({'key':f"{buy['mint']}:{buy['address']}:{sell['address']}",
                            'chain':'bsc', 'symbol':buy['symbol'], 'mint':buy['mint'],
                            'quote_mint':buy['quote'], 'buy':buy, 'sell':sell,
                            'gap_pct':round(gap,5), 'quote_status':'INDICATIVE_ONLY',
                            'security':{'passed':False, 'flags':['SECURITY_PENDING']},
                            'best_size_usd':None, 'estimated_net_usd':None,
                            'models':[], 'updated_at':utc_now()})
    out.sort(key=lambda c:c['gap_pct']*math.log10(1+min(c['buy']['liquidity_usd'],c['sell']['liquidity_usd'])),reverse=True)
    return out[:150]


def calc_cpmm(buy: dict, sell: dict, usd: float, fee_bps: int, buy_tax: float,
              sell_tax: float, gas_usd: float, max_fraction: float = 0.05) -> dict:
    """Illustrative constant-product only. No V3, DLMM, routing or guarantee."""
    liq=min(buy['liquidity_usd'],sell['liquidity_usd'])
    if usd<=0 or usd>max_fraction*liq:
        return {'size_usd':usd, 'status':'LIQUIDITY_CAP', 'net_usd':None}
    if buy['mint']!=sell['mint'] or buy['quote']!=sell['quote']:
        return {'size_usd':usd,'status':'TOKEN_PAIR_MISMATCH','net_usd':None}
    if min(buy['price_usd'],sell['price_usd'])<=0 or not 0<=buy_tax<1 or not 0<=sell_tax<1:
        return {'size_usd':usd,'status':'INVALID_DATA','net_usd':None}
    f=1-fee_bps/10000
    bq, sq=buy['liquidity_usd']/2,sell['liquidity_usd']/2
    br, sr=bq/buy['price_usd'],sq/sell['price_usd']
    token_out=br*(usd*f)/(bq+usd*f)*(1-buy_tax)
    tokens_sold=token_out*(1-sell_tax)*f
    out=sq*tokens_sold/(sr+tokens_sold)
    net=out-usd-gas_usd
    return {'size_usd':usd,'status':'CPMM_MODEL_ONLY','tokens_out':round(token_out,8),
            'received_usd':round(out,6),'net_usd':round(net,6),
            'roi_pct':round(net/usd*100,4)}


def quote_v2_reserves(buy:dict,sell:dict,reserve_buy:dict,reserve_sell:dict,
                       usd:float, fee_bps:int, buy_tax:float,sell_tax:float,
                       gas_usd:float,max_fraction:float=0.05) -> dict:
    """On-chain reserve math only; assumes fee tier specified by operator.

    token/quote reserve values must be human-unit normalized by on-chain ERC20 decimals.
    """
    if usd>max_fraction*min(buy['liquidity_usd'],sell['liquidity_usd']):
        return {'size_usd':usd,'status':'LIQUIDITY_CAP','net_usd':None}
    if buy['mint']!=sell['mint'] or buy['quote']!=sell['quote']:
        return {'size_usd':usd,'status':'TOKEN_PAIR_MISMATCH','net_usd':None}
    quote_usd=(buy['quote_usd']+sell['quote_usd'])/2
    if quote_usd<=0: return {'size_usd':usd,'status':'INVALID_DATA','net_usd':None}
    bq,bt=reserve_buy['quote'],reserve_buy['token']
    sq,st=reserve_sell['quote'],reserve_sell['token']
    if min(bq,bt,sq,st)<=0: return {'size_usd':usd,'status':'EMPTY_RESERVES','net_usd':None}
    f=1-fee_bps/10000
    input_q=usd/quote_usd*f
    token_out=bt*input_q/(bq+input_q)*(1-buy_tax)
    token_in=token_out*(1-sell_tax)*f
    quote_out=sq*token_in/(st+token_in)
    out_usd=quote_out*quote_usd
    net=out_usd-usd-gas_usd
    return {'size_usd':usd,'status':'ONCHAIN_V2_RESERVE_MODEL','tokens_out':round(token_out,8),
            'received_usd':round(out_usd,6),'net_usd':round(net,6),
            'roi_pct':round(net/usd*100,4)}


class BscMonitor:
    def __init__(self):
        self.client: httpx.AsyncClient | None=None
        self.task: asyncio.Task | None=None
        self.lock=asyncio.Lock()
        self.paused=False
        self.interval=max(25,int(os.getenv('BSC_SCAN_SECONDS','35')))
        self.balance_usd=50.0
        self.max_trade_usd=45.0
        self.min_liq_usd=1500.0
        self.min_volume_usd=500.0
        self.max_pool_fraction=0.03
        self.min_gap_pct=0.1
        self.max_token_tax=0.02
        self.pool_fee_bps=30
        self.network_buffer_usd=0.12
        self.sizes=(5.,10.,15.,20.,30.,40.,45.)
        self.max_tokens=20
        self.rpc_url=os.getenv('BSC_RPC_URL','').strip()
        self.discovery_tokens=[CAKE]
        self.custom_tokens=set()
        self.profiles={}
        self.scan_count=0
        self.last_scan_at=None
        self.last_error=None
        self.last_discovery=0.0
        self.last_security_refresh=0.0
        self.pools=[]
        self.candidates=[]
        self.stats=[]
        self.alerts=[]
        self.paper_trades=[]
        self.seen=set()

    async def start(self):
        self.client=httpx.AsyncClient(timeout=15,headers={'user-agent':'DualSpotResearch/3.0'})
        self.task=asyncio.create_task(self._run())

    async def stop(self):
        if self.task:
            self.task.cancel()
            try: await self.task
            except asyncio.CancelledError: pass
        if self.client: await self.client.aclose()

    async def _run(self):
        while True:
            if not self.paused:
                try: await self.scan()
                except Exception as exc:
                    self.last_error=f'{type(exc).__name__}: {str(exc)[:160]}'
                    self._alert(self.last_error)
            await asyncio.sleep(self.interval)

    def _alert(self,txt):
        self.alerts.insert(0,{'ts':utc_now(),'message':txt[:350]})
        self.alerts=self.alerts[:100]

    async def discover(self):
        """GeckoTerminal BSC trending + manually tracked addresses, no boosted-only list."""
        discovered=[]
        try:
            res=await self.client.get(f'{GT_API}/networks/bsc/trending_pools',timeout=18)
            res.raise_for_status()
            payload=res.json()
            for row in payload.get('data',[]):
                ref=(((row.get('relationships') or {}).get('base_token') or {}).get('data') or {}).get('id','')
                val=clean_address(ref[4:] if ref.lower().startswith('bsc_') else ref)
                if val and val not in QUOTE_MINTS: discovered.append(val)
        except Exception as exc: self._alert(f'BNB trending discovery unavailable: {type(exc).__name__}')
        # Deduplicated. Discovery does NOT mark tokens legitimate.
        self.discovery_tokens=list(dict.fromkeys([CAKE,*self.custom_tokens,*discovered]))[:self.max_tokens]
        self.last_discovery=time.monotonic()

    async def security(self, address: str) -> dict:
        try:
            res=await self.client.get(GOPLUS_API,params={'contract_addresses':address},timeout=12)
            res.raise_for_status()
            data=res.json()
            raw=(data.get('result') or {}).get(address.lower())
            return token_security(raw,max_tax=self.max_token_tax)
        except Exception:
            return token_security(None,max_tax=self.max_token_tax)

    async def fetch_pools(self,address:str) -> list[dict]:
        res=await self.client.get(f'{DEX_API}/token-pairs/v1/bsc/{address}',timeout=15)
        res.raise_for_status()
        rows=res.json()
        if not isinstance(rows,list):return []
        return [p for row in rows if isinstance(row,dict) and (p:=parse_pool(row,address))]

    async def _call(self,pool:str,method:str) -> str:
        if not self.rpc_url: raise ValueError('BSC_RPC_URL missing: exact reserve checks disabled')
        body={'jsonrpc':'2.0','id':1,'method':'eth_call',
              'params':[{'to':pool,'data':method},'latest']}
        resp=await self.client.post(self.rpc_url,json=body,timeout=12)
        resp.raise_for_status()
        result=resp.json()
        if result.get('error'): raise ValueError('BSC RPC rejected pair/reserve call')
        value=result.get('result','')
        if not isinstance(value,str) or not value.startswith('0x'):
            raise ValueError('Invalid BSC RPC response')
        return value

    async def v2_reserves(self,pool:dict) -> dict:
        """UniV2-like pair only, validate exact on-chain token addresses."""
        a=pool['address']
        r0,r1,res=await asyncio.gather(self._call(a,'0x0dfe1681'),
                                       self._call(a,'0xd21220a7'),
                                       self._call(a,'0x0902f1ac'))
        t0,t1=clean_address('0x'+r0[-40:]),clean_address('0x'+r1[-40:])
        if {t0,t1}!={pool['mint'],pool['quote']}:
            raise ValueError('On-chain token addresses do not match observed pair')
        words=[res[2+i:2+i+64] for i in (0,64)]
        if len(res)<2+64*3: raise ValueError('Malformed reserves')
        raw0,raw1=(int(x,16) for x in words)
        decimals=[]
        for token in (t0,t1):
            raw=await self._call(token,'0x313ce567')
            d=int(raw,16)
            if not 0<=d<=36: raise ValueError('Invalid on-chain decimals')
            decimals.append(d)
        amounts={t0:raw0/10**decimals[0],t1:raw1/10**decimals[1]}
        return {'token':amounts[pool['mint']],'quote':amounts[pool['quote']]}

    def flags(self,p:dict) -> list[str]:
        out=[]
        if p['liquidity_usd']<self.min_liq_usd:out.append('LOW_LIQUIDITY')
        if p['volume_h24']<self.min_volume_usd:out.append('LOW_VOLUME')
        if not p['created_ms'] or time.time()*1000-p['created_ms']<24*3600*1000:out.append('NEW_OR_UNDATED_POOL')
        if p['buys_h24']+p['sells_h24']<20:out.append('LOW_ACTIVITY')
        return out

    async def scan(self):
        if self.lock.locked():return {'status':'ALREADY_RUNNING'}
        async with self.lock:
            self.last_error=None
            now=time.monotonic()
            if not self.discovery_tokens or now-self.last_discovery>900:
                await self.discover()
            sem=asyncio.Semaphore(3)
            async def fetch(token):
                async with sem:
                    try:return await self.fetch_pools(token)
                    except Exception as exc:
                        self._alert(f'BNB {token[:10]} pools unavailable: {type(exc).__name__}')
                        return []
            self.pools=[p for group in await asyncio.gather(*(fetch(t) for t in self.discovery_tokens)) for p in group]
            raw=candidates_from_pools(self.pools,self.min_gap_pct)
            # Risk data cached for up to 20 minutes; unknown data blocks action.
            if now-self.last_security_refresh>1200 or not self.profiles:
                checked=list(dict.fromkeys(c['mint'] for c in raw[:30]))[:15]
                fetched=await asyncio.gather(*(self.security(m) for m in checked))
                self.profiles={mint:profile for mint,profile in zip(checked,fetched)}
                self.last_security_refresh=time.monotonic()
            self.candidates=[]
            for c in raw:
                p=c['buy'];q=c['sell']
                risk=self.profiles.get(c['mint'],token_security(None,max_tax=self.max_token_tax))
                flags=list(dict.fromkeys([*self.flags(p),*self.flags(q),*risk['flags']]))
                if c['gap_pct']>35: flags.append('EXTREME_GAP')
                if min(p['liquidity_usd'],q['liquidity_usd'])<self.min_liq_usd: flags.append('INSUFFICIENT_LIQUIDITY')
                c['security']=risk
                c['risk_flags']=flags
                bt=risk.get('buy_tax')
                st=risk.get('sell_tax')
                if bt is not None and st is not None:
                    c['models']=[calc_cpmm(p,q,size,self.pool_fee_bps,bt,st,self.network_buffer_usd,
                                           self.max_pool_fraction) for size in self.sizes]
                    feasible=[r for r in c['models'] if r['net_usd'] is not None]
                    if feasible:
                        best=max(feasible,key=lambda r:r['net_usd'])
                        c['best_size_usd']=best['size_usd']
                        c['estimated_net_usd']=best['net_usd']
                        c['quote_status']='CPMM_MODEL_ONLY'
                if flags: c['quote_status']='RISK_REVIEW_REQUIRED'
                self.candidates.append(c)
            # Optional on-chain V2 reserve checks for limited high-quality candidates.
            # Never call these executable quotes: swap tier and contract-specific taxes can vary.
            if self.rpc_url:
                verified=[c for c in self.candidates if not c['risk_flags'] and c['best_size_usd'] is not None]
                for c in verified[:4]:
                    try:
                        rb,rs=await asyncio.gather(self.v2_reserves(c['buy']),self.v2_reserves(c['sell']))
                        tax=c['security']
                        checks=[quote_v2_reserves(c['buy'],c['sell'],rb,rs,amount,
                                 self.pool_fee_bps,tax['buy_tax'],tax['sell_tax'],
                                 self.network_buffer_usd,self.max_pool_fraction) for amount in self.sizes]
                        ok=[x for x in checks if x['net_usd'] is not None]
                        c['models']=checks
                        if ok:
                            best=max(ok,key=lambda r:r['net_usd'])
                            c['best_size_usd']=best['size_usd']
                            c['estimated_net_usd']=best['net_usd']
                            c['quote_status']='ONCHAIN_V2_RESERVE_MODEL'
                    except Exception as exc:
                        c['quote_status']='V2_RESERVE_UNAVAILABLE'
                        c['reserve_error']=str(exc)[:160]
            self.scan_count+=1
            self.last_scan_at=utc_now()
            self.stats=self.dex_stats()
            return {'status':'DONE','pools':len(self.pools),'candidates':len(self.candidates)}

    def dex_stats(self):
        counts=defaultdict(lambda:{'count':0,'max_gap_pct':0.,'best_modeled_net_usd':None})
        for c in self.candidates:
            key=' ↔ '.join(sorted((c['buy']['dex'],c['sell']['dex'])))
            rec=counts[key];rec['count']+=1;rec['max_gap_pct']=max(rec['max_gap_pct'],c['gap_pct'])
            net=c['estimated_net_usd']
            if net is not None:rec['best_modeled_net_usd']=max(rec['best_modeled_net_usd'] if rec['best_modeled_net_usd'] is not None else -1e20,net)
        return [dict(pair=k,**v) for k,v in sorted(counts.items(),key=lambda kv:kv[1]['count'],reverse=True)[:30]]

    def status(self):
        return {'chain':'bsc','mode':'PAPER_ONLY','live_trading_enabled':False,
                'budget_usd':self.balance_usd,'max_trade_usd':self.max_trade_usd,
                'scans':self.scan_count,'paused':self.paused,
                'last_scan_at':self.last_scan_at,'last_error':self.last_error,
                'has_bsc_rpc':bool(self.rpc_url),'tokens_discovered':len(self.discovery_tokens),
                'pools_seen':len(self.pools),'opportunities':len(self.candidates),
                'scan_interval_seconds':self.interval,'security_source':'GoPlus',
                'price_source':'DEX Screener','discovery_source':'GeckoTerminal'}
