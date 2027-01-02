import asyncio
import csv
import io
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, Depends, HTTPException, Header, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .config import Settings, ROOT
from .engine import Engine
from .market import validate_mint
from .intelligence import security_flags
from .models import Token
from .simulator import simulate_50_50
from .storage import Storage
from .bsc import BscMonitor, clean_address

settings = Settings()
store = Storage(settings.database_path, settings.start_balance_usd)
for k,v in store.load_filter_config().items():
    if k in ('auto_discover_tokens','discovery_category','max_auto_tokens','min_organic_score',
             'min_market_cap_usd','max_market_cap_usd','max_fdv_usd','max_top_holder_pct',
             'min_pool_age_hours','min_pool_liquidity_usd','max_pool_liquidity_usd',
             'min_pool_volume_h24_usd','min_24h_swaps','min_spread_pct','max_spread_pct',
             'fee_buffer_bps_per_leg','max_trade_fraction','min_net_profit_usd'):
        setattr(settings,k,v)
engine = Engine(settings, store)
bsc_monitor = BscMonitor()
for k,v in store.load_filter_config().items():
    if k in ('bsc_min_liq_usd','bsc_min_volume_usd','bsc_min_gap_pct',
             'bsc_max_token_tax','bsc_max_pool_fraction','bsc_network_buffer_usd'):
        setattr(bsc_monitor,k.removeprefix('bsc_'),v)
    elif k == 'bsc_custom_tokens':
        bsc_monitor.custom_tokens={x for a in v if (x:=clean_address(a))}



@asynccontextmanager
async def lifespan(app):
    if settings.host not in ('127.0.0.1','localhost','::1') and not settings.dashboard_token:
        raise RuntimeError('Set DASHBOARD_TOKEN before exposing service outside localhost')
    await engine.start()
    await bsc_monitor.start()
    yield
    await bsc_monitor.stop()
    await engine.stop()
    store.close()


app = FastAPI(title='Dual-Chain Spot Arb Intelligence — Paper Only', version='3.0.0', lifespan=lifespan,
              docs_url=None, redoc_url=None)
web_root = ROOT / 'web'
app.mount('/assets', StaticFiles(directory=web_root), name='assets')


def auth(x_dashboard_token: Annotated[str | None, Header()] = None):
    if settings.dashboard_token and x_dashboard_token != settings.dashboard_token:
        raise HTTPException(status_code=401, detail='Set X-Dashboard-Token header')


@app.middleware('http')
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return response


@app.get('/')
async def index(): return FileResponse(web_root / 'dual.html')

@app.get('/solana')
async def solana_dashboard(): return FileResponse(web_root / 'index.html')


@app.get('/api/health')
def health(): return {'ok': True, 'mode':'PAPER_ONLY', 'scan_in_progress':engine.scan_in_progress}


@app.get('/api/status', dependencies=[Depends(auth)])
def status(): return engine.status()


@app.get('/api/config', dependencies=[Depends(auth)])
def config(): return settings.public()


@app.get('/api/pools', dependencies=[Depends(auth)])
def pools(): return [p.json() for p in sorted(engine.pools, key=lambda p: p.liquidity_usd, reverse=True)[:250]]


@app.get('/api/opportunities', dependencies=[Depends(auth)])
def opportunities(limit: int = Query(100, ge=1, le=200)):
    return [c.json() for c in engine.candidates[:limit]]


@app.get('/api/dex-stats', dependencies=[Depends(auth)])
def dex_stats(): return engine.dex_stats[:35]


@app.get('/api/intelligence', dependencies=[Depends(auth)])
def intelligence():
    return [dict(p.json(), risk_flags=security_flags(p,settings)) for p in engine.token_intel.values()]


class FilterInput(BaseModel):
    auto_discover_tokens: bool | None = None
    discovery_category: str | None = None
    max_auto_tokens: int | None = Field(default=None,ge=0,le=80)
    min_pool_liquidity_usd: float | None = Field(default=None,ge=0,le=1e12)
    max_pool_liquidity_usd: float | None = Field(default=None,gt=0,le=1e12)
    min_pool_volume_h24_usd: float | None = Field(default=None,ge=0,le=1e12)
    min_24h_swaps: int | None = Field(default=None,ge=0,le=100000)
    min_market_cap_usd: float | None = Field(default=None,ge=0,le=1e13)
    max_market_cap_usd: float | None = Field(default=None,gt=0,le=1e13)
    max_fdv_usd: float | None = Field(default=None,gt=0,le=1e13)
    min_organic_score: float | None = Field(default=None,ge=0,le=100)
    max_top_holder_pct: float | None = Field(default=None,ge=0,le=100)
    min_pool_age_hours: float | None = Field(default=None,ge=0,le=100000)
    min_spread_pct: float | None = Field(default=None,ge=0,le=10000)
    max_spread_pct: float | None = Field(default=None,gt=0,le=10000)
    fee_buffer_bps_per_leg: int | None = Field(default=None,ge=0,le=1000)
    max_trade_fraction: float | None = Field(default=None,gt=0,le=0.20)
    min_net_profit_usd: float | None = Field(default=None,ge=0,le=100000)


@app.post('/api/filters', dependencies=[Depends(auth)])
def update_filters(change: FilterInput):
    values=change.model_dump(exclude_none=True)
    if not values: raise HTTPException(400,'No filter values supplied')
    if values.get('discovery_category',settings.discovery_category) not in ('toptraded','toptrending','toporganicscore'):
        raise HTTPException(400,'Unsupported category')
    if values.get('min_market_cap_usd',settings.min_market_cap_usd)>values.get('max_market_cap_usd',settings.max_market_cap_usd):
        raise HTTPException(400,'Minimum market cap exceeds maximum')
    if values.get('min_pool_liquidity_usd',settings.min_pool_liquidity_usd)>values.get('max_pool_liquidity_usd',settings.max_pool_liquidity_usd):
        raise HTTPException(400,'Minimum liquidity exceeds maximum')
    if values.get('min_spread_pct',settings.min_spread_pct)>values.get('max_spread_pct',settings.max_spread_pct):
        raise HTTPException(400,'Minimum spread exceeds maximum')
    for key,value in values.items(): setattr(settings,key,value)
    store.save_filter_config(values)
    # Force a fresh discovery after changes to token category/count.
    engine._last_discovery_time=0
    engine._last_profile_time=0
    return {'ok':True,'filters':values,'note':'Applied on next scan; real trading disabled'}


@app.get('/api/watchlist', dependencies=[Depends(auth)])
def watchlist(): return [t.json() for t in store.tokens()]


class TokenInput(BaseModel):
    mint: str
    symbol: str = Field(min_length=1, max_length=20)
    decimals: int = Field(ge=0, le=18)
    enabled: bool = True


@app.post('/api/watchlist', dependencies=[Depends(auth)])
def watch_add(data: TokenInput):
    if not validate_mint(data.mint): raise HTTPException(400, 'Invalid Solana base58 mint format')
    # Adding a mint does not verify the mint exists on chain.
    symbol = ''.join(c for c in data.symbol.upper() if c.isalnum())[:20]
    if not symbol: raise HTTPException(400, 'Invalid symbol')
    store.add_token(Token(symbol, data.mint, data.decimals, data.enabled))
    return {'ok':True, 'note':'Full mint matched, but metadata/decimals are user-supplied until verified on-chain'}


@app.delete('/api/watchlist/{mint}', dependencies=[Depends(auth)])
def watch_remove(mint: str):
    if not validate_mint(mint): raise HTTPException(400, 'Invalid mint')
    store.remove_token(mint)
    return {'ok':True}


@app.post('/api/control/pause', dependencies=[Depends(auth)])
def pause():
    engine.paused = True
    return {'ok':True, 'paused':True, 'note':'In-flight scan may finish'}


@app.post('/api/control/resume', dependencies=[Depends(auth)])
def resume():
    engine.paused = False
    return {'ok':True, 'paused':False}


@app.post('/api/control/scan', dependencies=[Depends(auth)])
async def rescan():
    if engine.lock.locked(): return {'status':'ALREADY_RUNNING'}
    asyncio.create_task(engine.scan_once())
    return {'status':'SCAN_REQUESTED'}


@app.post('/api/validate/{candidate_key}', dependencies=[Depends(auth)])
async def validate(candidate_key: str):
    item = next((c for c in engine.candidates if c.key == candidate_key), None)
    if not item: raise HTTPException(404, 'Opportunity no longer in current scan')
    if engine.lock.locked(): raise HTTPException(409, 'Scanner running; try after scan completes')
    async with engine.lock:
        return await engine.validate(item, auto_fill=False)


@app.get('/api/history', dependencies=[Depends(auth)])
def history(limit: int = Query(80, ge=1, le=200)):
    return {'fills': store.paper_fills(limit), 'observations':store.recent_observations(limit)}


@app.get('/api/alerts', dependencies=[Depends(auth)])
def alerts(): return store.alerts()


@app.get('/api/export/fills.csv', dependencies=[Depends(auth)])
def export_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['timestamp_utc','symbol','size_usd','simulated_net_usd','buy_pool','sell_pool','candidate_key'])
    for r in store.paper_fills(500):
        writer.writerow([r['ts'], r['symbol'], r['size_usd'], r['simulated_net_usd'],
                         r['buy_pool'], r['sell_pool'], r['candidate_key']])
    return StreamingResponse(iter([output.getvalue()]), media_type='text/csv',
             headers={'Content-Disposition':'attachment; filename="paper_fills.csv"'})


class ModelInput(BaseModel):
    pool_liquidity_usd: float = Field(default=25.51, gt=0, le=1e9)
    token_price_usd: float = Field(default=0.297, gt=0)
    crash_pct: float = Field(default=75, ge=0, lt=100)
    spend_usd: float = Field(default=1000, gt=0, le=1e8)
    target_price_usd: float = Field(default=0.2315, gt=0)
    fee_bps: int = Field(default=30, ge=0, lt=10000)


@app.post('/api/simulate', dependencies=[Depends(auth)])
def simulate(data: ModelInput): return simulate_50_50(**data.model_dump())


# Separate accounts and watchlists: no bridging and no cross-chain token-address matching.
@app.get('/api/dual/status', dependencies=[Depends(auth)])
def dual_status():
    sol=engine.status()
    return {'mode':'PAPER_SCANNER_WITH_SEPARATE_EXECUTOR', 'total_budget_usd':100., 'solana':sol,
            'solana_budget_usd':50., 'bnb':bsc_monitor.status(),
            'live_execution':'NOT_RUNNING_IN_SCANNER',
            'reason':'Separate V4 execution runner source exists; no real trading through this dashboard. Not deployed or audited.'}

@app.get('/api/dual/execution-status', dependencies=[Depends(auth)])
def execution_status():
    # Read-only view of local Node CLI runner. NEVER read keys or expose wallet commands.
    import datetime
    log = ROOT / 'execution' / 'local-state' / 'events.ndjson'
    if not log.exists():
        return {'runner':'NOT_STARTED','last_seen':None,'last_events':[],
                'message':'Execution runner has not been launched; scanner is research-only.'}
    # Cap reads and output; no arbitrary filename or HTTP transaction execution.
    with log.open('rb') as fh:
        fh.seek(0,2); total=fh.tell(); fh.seek(max(0,total-60000))
        lines=fh.read().decode('utf-8','replace').splitlines()[-20:]
    events=[]
    for line in lines:
        try:
            x=json.loads(line)
            if isinstance(x,dict):
                events.append({key:x.get(key) for key in ('timestamp','type','chain','mode','key','reason','signature','hash','explorer') if key in x})
        except (ValueError,TypeError): continue
    heartbeat=next((x for x in reversed(events) if x.get('type')=='HEARTBEAT'),None)
    recent=False
    if heartbeat:
        try:
            t=datetime.datetime.fromisoformat(heartbeat['timestamp'].replace('Z','+00:00'))
            recent=(datetime.datetime.now(datetime.timezone.utc)-t).total_seconds()<180
        except (KeyError,ValueError):pass
    return {'runner':'RECENT_HEARTBEAT' if recent else 'NOT_CONFIRMED_RUNNING',
            'last_seen':heartbeat.get('timestamp') if heartbeat else None,
            'last_events':events,'message':'Read-only runner status. LIVE never controlled by dashboard.'}


@app.get('/api/dual/opportunities', dependencies=[Depends(auth)])
def dual_opportunities():
    sol=[]
    for c in engine.candidates:
        x=c.json();x['chain']='solana';x['gap_pct']=x.get('spread_pct')
        x['quote_status']=x['status'];x['symbol']=x['token_symbol']
        x['best_size_usd']=x['optimal_size_usd'] or x['model_best_size_usd']
        x['estimated_net_usd']=x['estimated_net_usd'] if x['estimated_net_usd'] is not None else x['model_net_usd']
        sol.append(x)
    return {'solana':sol,'bsc':bsc_monitor.candidates}

@app.get('/api/dual/dex-stats', dependencies=[Depends(auth)])
def dual_dex_stats():
    return {'solana':engine.dex_stats,'bsc':bsc_monitor.stats}

@app.get('/api/dual/alerts', dependencies=[Depends(auth)])
def dual_alerts():
    return {'solana':store.alerts(25),'bsc':bsc_monitor.alerts[:25]}

@app.post('/api/dual/control/{chain}/{action}', dependencies=[Depends(auth)])
async def dual_control(chain: str, action: str):
    if chain not in ('bsc','solana') or action not in ('scan','pause','resume'):
        raise HTTPException(400,'Invalid chain/action')
    monitor=bsc_monitor if chain=='bsc' else engine
    if action=='scan':
        if monitor.lock.locked():return {'status':'ALREADY_RUNNING'}
        asyncio.create_task(monitor.scan() if chain=='bsc' else monitor.scan_once())
        return {'status':'SCAN_REQUESTED'}
    monitor.paused = action=='pause'
    return {'status':'OK','paused':monitor.paused}


class BscWatchInput(BaseModel):
    address: str

@app.post('/api/dual/bsc/watch', dependencies=[Depends(auth)])
def add_bsc_watch(item:BscWatchInput):
    addr=clean_address(item.address)
    if not addr:raise HTTPException(400,'Require complete 0x + 40 hex contract address')
    if len(bsc_monitor.custom_tokens)>=20:raise HTTPException(400,'Watchlist full (20)')
    bsc_monitor.custom_tokens.add(addr)
    store.save_filter_config({"bsc_custom_tokens":sorted(bsc_monitor.custom_tokens)})
    bsc_monitor.last_discovery=0
    return {'ok':True,'address':addr,'security':'UNVERIFIED_UNTIL_GOPLUS_CHECK'}

@app.get('/api/dual/bsc/watch', dependencies=[Depends(auth)])
def get_bsc_watch():return {'addresses':sorted(bsc_monitor.custom_tokens)}

@app.get('/api/dual/calculator', dependencies=[Depends(auth)])
def dual_calculator(chain: str=Query('bsc',pattern='^(solana|bsc)$'),
                    spend_usd:float=Query(10,gt=0,le=50),
                    buy_liquidity_usd:float=Query(20000,gt=0,le=1e12),
                    sell_liquidity_usd:float=Query(20000,gt=0,le=1e12),
                    buy_price_usd:float=Query(1,gt=0,le=1e12),
                    sell_price_usd:float=Query(1.03,gt=0,le=1e12),
                    fee_bps: int=Query(30,ge=0,le=2000),
                    buy_tax_pct:float=Query(0,ge=0,le=100),
                    sell_tax_pct:float=Query(0,ge=0,le=100),
                    network_usd:float=Query(0.12,ge=0,le=10)):
    from .bsc import calc_cpmm
    buy={'mint':'token','quote':'usd','price_usd':buy_price_usd,'liquidity_usd':buy_liquidity_usd}
    sell={'mint':'token','quote':'usd','price_usd':sell_price_usd,'liquidity_usd':sell_liquidity_usd}
    if spend_usd>45:raise HTTPException(400,'Maximum $45 / trade, keep gas reserves')
    if buy_tax_pct>=100 or sell_tax_pct>=100:raise HTTPException(400,'Cannot model 100% transfer tax')
    return {'chain':chain,'status':'CPMM_MODEL_ONLY','input_usd':spend_usd,
            'result':calc_cpmm(buy,sell,spend_usd,fee_bps,buy_tax_pct/100,
                         sell_tax_pct/100,network_usd,max_fraction=0.05),
            'warning':'Educational 50:50 curve only; not a fill quote or profit guarantee'}

@app.get('/api/dual/bsc/pools', dependencies=[Depends(auth)])
def dual_bsc_pools():return bsc_monitor.pools[:250]


class BscFilterInput(BaseModel):
    min_liq_usd: float | None = Field(default=None,ge=0,le=1e9)
    min_volume_usd: float | None = Field(default=None,ge=0,le=1e9)
    min_gap_pct: float | None = Field(default=None,ge=0,le=100)
    max_token_tax: float | None = Field(default=None,ge=0,le=0.25)
    max_pool_fraction: float | None = Field(default=None,gt=0,le=0.1)
    network_buffer_usd:float | None = Field(default=None,ge=0,le=10)

@app.get('/api/dual/bsc/filters', dependencies=[Depends(auth)])
def bsc_filters():
    return {k:getattr(bsc_monitor,k) for k in ('min_liq_usd','min_volume_usd','min_gap_pct',
             'max_token_tax','max_pool_fraction','network_buffer_usd','max_trade_usd')}

@app.post('/api/dual/bsc/filters', dependencies=[Depends(auth)])
def update_bsc_filters(data:BscFilterInput):
    changes=data.model_dump(exclude_none=True)
    if not changes:raise HTTPException(400,'No filter changes')
    for k,v in changes.items():setattr(bsc_monitor,k,v)
    store.save_filter_config({'bsc_'+k:v for k,v in changes.items()})
    bsc_monitor.last_security_refresh=0
    return {'ok':True,'filters':changes,'note':'Next scan; trading disabled'}
