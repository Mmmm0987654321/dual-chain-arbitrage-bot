import asyncio
import logging
from datetime import datetime, timezone
import httpx
from .config import Settings
from .market import DexScreener, find_candidates, eligible, utc_now
from .models import Candidate
from .quotes import JupiterPoolQuoter, QuoteUnavailable, evaluate_candidate
from .storage import Storage
from .intelligence import JupiterTokenIntel, security_flags
from .price_impact import cpmm_model, dex_pair_statistics
from .models import Token

log = logging.getLogger(__name__)


class Engine:
    def __init__(self, settings: Settings, storage: Storage):
        self.settings, self.storage = settings, storage
        self.client: httpx.AsyncClient | None = None
        self.provider: DexScreener | None = None
        self.quoter: JupiterPoolQuoter | None = None
        self.token_api: JupiterTokenIntel | None = None
        self.token_intel = {}
        self.discovered_tokens = []
        self.dex_stats = []
        self.discovery_error = None
        self._last_discovery_time = 0
        self._last_profile_time = 0
        self.paused = False
        self.lock = asyncio.Lock()
        self.loop_task: asyncio.Task | None = None
        self.candidates: list[Candidate] = []
        self.pools = []
        self.scan_count = 0
        self.scan_started_at: str | None = None
        self.last_scan_at: str | None = None
        self.last_error: str | None = None
        self.last_quote_result: dict | None = None
        self.last_quote_error: str | None = None
        self.last_quote_candidate_key: str | None = None
        self.last_auto_fills: dict[str, float] = {}
        self.started_at = utc_now()
        self.scan_in_progress = False

    async def start(self):
        self.client = httpx.AsyncClient(timeout=15,
            headers={'user-agent': 'ArbIntelligencePaper/1.0 contact: local-research'},
            follow_redirects=False)
        self.provider = DexScreener(self.client)
        self.token_api = JupiterTokenIntel(self.client, self.settings.jupiter_api_key)
        self.quoter = JupiterPoolQuoter(self.client, self.settings.jupiter_api_key) if self.settings.jupiter_api_key else None
        self.loop_task = asyncio.create_task(self.run_forever(), name='market-scanner')

    async def stop(self):
        if self.loop_task:
            self.loop_task.cancel()
            try: await self.loop_task
            except asyncio.CancelledError: pass
        if self.client: await self.client.aclose()

    async def run_forever(self):
        while True:
            if not self.paused:
                try: await self.scan_once()
                except Exception as exc:
                    self.last_error = f'{type(exc).__name__}: {exc}'
                    log.exception('Scanner loop failed')
                    self.storage.alert('error', self.last_error)
            await asyncio.sleep(self.settings.scan_interval_seconds)

    async def scan_once(self) -> dict:
        if self.lock.locked(): return {'status':'ALREADY_RUNNING'}
        async with self.lock:
            self.scan_in_progress = True
            self.scan_started_at = utc_now()
            self.last_error = None
            try:
                tokens = [t for t in self.storage.tokens() if t.enabled]
                # Discovery uses the live Jupiter top-traded universe, not a hardcoded single mint.
                import time
                if self.settings.auto_discover_tokens and (time.monotonic()-self._last_discovery_time > 600 or not self.discovered_tokens):
                    try:
                        self.discovered_tokens = await self.token_api.discover(
                            self.settings.discovery_category,self.settings.max_auto_tokens)
                        self._last_discovery_time=time.monotonic()
                        self.discovery_error=None
                    except Exception as exc:
                        self.discovery_error=f'{type(exc).__name__}: {exc}'
                        self.storage.alert('warning','Jupiter discovery unavailable: '+self.discovery_error)
                known={t.mint:t for t in tokens}
                for p in self.discovered_tokens:
                    if p.verified is True and p.mint not in known:
                        known[p.mint]=Token(p.symbol,p.mint,p.decimals)
                tokens=list(known.values())
                # Resolve metadata for all selected mints in a SINGLE batched request;
                # fail closed (never mark token safe) on API failures.
                if time.monotonic()-self._last_profile_time > 600 or not self.token_intel:
                    try:
                        resolved=await self.token_api.resolve([t.mint for t in tokens])
                        self.token_intel = {p.mint:p for p in self.discovered_tokens}
                        self.token_intel.update(resolved)
                        self._last_profile_time=time.monotonic()
                    except Exception as exc:
                        self.discovery_error=f'Token security metadata unavailable: {type(exc).__name__}: {exc}'
                        self.token_intel={}
                # Only use Jupiter-verified decimals, not manually entered decimals.
                tokens=[Token(self.token_intel[t.mint].symbol,t.mint,self.token_intel[t.mint].decimals)
                        if t.mint in self.token_intel else t for t in tokens]
                if not tokens:
                    self.pools = []
                    self.candidates = []
                    self.last_scan_at = utc_now()
                    return {'status':'NO_TOKENS'}
                sem = asyncio.Semaphore(3)
                async def fetch(token):
                    async with sem:
                        try: return await self.provider.get_pools(token)
                        except Exception as exc:
                            self.storage.alert('error', f'{token.symbol}: {type(exc).__name__}: {exc}')
                            return []
                groups = await asyncio.gather(*[fetch(t) for t in tokens])
                self.pools = [pool for group in groups for pool in group]
                if not self.pools:
                    self.last_error = 'No market data returned. Network, API, or token issue.'
                self.candidates = find_candidates(self.pools, self.settings)
                for c in self.candidates:
                    p = self.token_intel.get(c.mint)
                    c.verified = p.verified if p else None
                    c.organic_score = p.organic_score if p else None
                    c.market_cap_usd = p.market_cap_usd if p else (c.buy.market_cap_usd or c.sell.market_cap_usd)
                    c.fdv_usd = p.fdv_usd if p else (c.buy.fdv_usd or c.sell.fdv_usd)
                    c.risk_flags.extend(x for x in security_flags(p,self.settings) if x not in c.risk_flags)
                    modeling = cpmm_model(c.buy,c.sell,self.settings.trade_sizes,
                                           self.settings.fee_buffer_bps_per_leg,
                                           self.settings.network_buffer_usd,
                                           self.settings.max_trade_fraction)
                    possible = [x for x in modeling if x['status']=='CPMM_MODEL_ONLY']
                    best = max(possible,key=lambda r:r['estimated_net_usd'],default=None)
                    if best:
                        c.model_best_size_usd=best['size_usd']
                        c.model_net_usd=best['estimated_net_usd']
                    c.reason='Indicative screen spread; CPMM amount is a MODEL, not an actual CLMM/DLMM swap quote.'
                self.dex_stats=dex_pair_statistics(self.candidates)
                self.scan_count += 1
                self.last_scan_at = utc_now()
                for c in self.candidates[:30]:
                    self.storage.record_observation(c.json())
                if self.quoter:
                    # Require pool-level quote checks before any simulated paper fill.
                    active = [c for c in self.candidates if eligible(c, self.settings)]
                    for c in active[:self.settings.max_candidates_per_cycle]:
                        await self.validate(c, auto_fill=True)
                return {'status': 'OK', 'pools': len(self.pools),
                        'candidates': len(self.candidates), 'last_scan_at': self.last_scan_at}
            finally:
                self.scan_in_progress = False

    async def validate(self, c: Candidate, auto_fill: bool = False):
        if not eligible(c, self.settings):
            c.status = 'BLOCKED_BY_RISK_FILTER'
            c.reason = ', '.join(c.risk_flags)
            return {'candidate_key': c.key, 'status': c.status, 'reason': c.reason}
        if not self.quoter:
            c.status = 'NO_QUOTE_PROVIDER'
            c.reason = 'Set JUPITER_API_KEY; screen spread is not a trade quote.'
            return {'candidate_key': c.key, 'status': c.status, 'reason': c.reason}
        # Auto-discovered tokens need the same freshly checked Jupiter metadata
        # as manually watched tokens; never rely on an unverified decimal count.
        profile = self.token_intel.get(c.mint)
        if not profile or profile.verified is not True:
            raise ValueError('Token metadata missing or unverified')
        token = Token(profile.symbol, profile.mint, profile.decimals)
        self.last_quote_candidate_key = c.key
        try:
            result = await evaluate_candidate(c, token, self.settings, self.quoter, self.pools)
            self.last_quote_result = result
            best = result.get('best')
            if best:
                c.status = 'QUOTE_BACKED_PAPER'
                c.estimated_net_usd = best['estimated_net_usd']
                c.optimal_size_usd = best['size_usd']
                c.route_buy = best['route_buy']
                c.route_sell = best['route_sell']
                c.reason = ('Jupiter V2 routePlan exact-pool checked sequential quotes; NOT atomic or guaranteed. '
                            'Slippage and network buffers included.')
                if auto_fill and best['estimated_net_usd'] >= self.settings.min_net_profit_usd:
                    import time
                    since = time.monotonic() - self.last_auto_fills.get(c.key, -1e9)
                    if since >= 300:
                        ok = self.storage.record_fill(c.key, c.token_symbol, best['size_usd'],
                            best['estimated_net_usd'], c.buy.address, c.sell.address, best)
                        if ok:
                            self.last_auto_fills[c.key] = time.monotonic()
                            self.storage.alert('paper',
                                f'PAPER ONLY {c.token_symbol}: estimated ${best["estimated_net_usd"]:.4f} '
                                f'on ${best["size_usd"]:.0f} round trip')
            else:
                c.status = 'UNVERIFIED'
                c.reason = 'No exact-pool executable-size quote confirmed.'
            return {'candidate_key': c.key, 'status': c.status, **result}
        except (QuoteUnavailable, ValueError) as exc:
            c.status = 'UNVERIFIED'
            c.reason = str(exc)
            self.last_quote_error = str(exc)
            return {'candidate_key': c.key, 'status': c.status, 'reason': c.reason}

    def status(self) -> dict:
        return {
            'mode': 'PAPER_ONLY', 'paused': self.paused,
            'scan_in_progress': self.scan_in_progress,
            'scan_count': self.scan_count, 'started_at': self.started_at,
            'scan_started_at': self.scan_started_at, 'last_scan_at': self.last_scan_at,
            'last_error': self.last_error, 'last_quote_error': self.last_quote_error,
            'has_jupiter_key': bool(self.quoter),
            'pools': len(self.pools), 'candidates': len(self.candidates),
            'eligible_candidates': sum(eligible(c, self.settings) for c in self.candidates),
            'quote_backed_candidates': sum(c.status == 'QUOTE_BACKED_PAPER' for c in self.candidates),
            'discovery_error': self.discovery_error,
            'token_count': len(set(p.mint for p in self.pools)),
            'discovered_count': len(self.discovered_tokens),
            'dex_pairs_ranked': len(self.dex_stats),
            'account': self.storage.balance(),
        }
