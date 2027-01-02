"""Read-only Jupiter Swap V2 order checks. Never signs or submits a transaction.

V2 does not guarantee a chosen pool. A quote only counts as pool-backed if its
routePlan has one 100% route whose AMM key equals the requested EXACT pool.
Otherwise the opportunity stays UNVERIFIED; never silently fall back.
"""
import asyncio
import time
from dataclasses import dataclass
import httpx
from .models import Candidate, Token, WSOL, USDC
from .market import robust_quote_usd

JUP_V2 = 'https://api.jup.ag/swap/v2/order'


class QuoteUnavailable(Exception): pass


@dataclass
class Quote:
    in_amount: int
    out_amount: int
    pool_address: str
    label: str
    context_slot: int | None
    response_time: float


class JupiterPoolQuoter:
    def __init__(self, client: httpx.AsyncClient, api_key: str, interval: float = 1.1):
        self.client = client
        self.key = api_key
        self.interval = interval
        self.lock = asyncio.Lock()
        self.last_call = 0.0

    async def quote_exact_pool(self, in_mint: str, out_mint: str, in_amount: int,
                               dex: str, pool_address: str) -> Quote:
        if not self.key: raise QuoteUnavailable('JUPITER_API_KEY is absent')
        # No pool filter here: V2 is a meta-aggregator. Validate its chosen
        # route's EXACT AMM address after receiving the read-only response.
        params = {'inputMint': in_mint, 'outputMint': out_mint,
                  'amount': str(in_amount), 'slippageBps': '50'}
        # Free Jupiter key: 1 request / sec bucket. Shared lock includes the HTTP call.
        async with self.lock:
            delay = self.interval - (time.monotonic() - self.last_call)
            if delay > 0: await asyncio.sleep(delay)
            self.last_call = time.monotonic()
            try:
                resp = await self.client.get(JUP_V2, params=params,
                     headers={'x-api-key': self.key}, timeout=15.0)
                if resp.status_code != 200:
                    raise QuoteUnavailable(f'Jupiter V2 order HTTP {resp.status_code}')
                data = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise QuoteUnavailable(f'Jupiter request failed: {type(exc).__name__}') from exc
        if data.get('inputMint') != in_mint or data.get('outputMint') != out_mint:
            raise QuoteUnavailable('Quote mint mismatch')
        if int(data.get('inAmount') or 0) != in_amount:
            raise QuoteUnavailable('Quote input amount mismatch')
        route = data.get('routePlan') or []
        if len(route) != 1 or int(route[0].get('bps') or 0) != 10000:
            raise QuoteUnavailable('Split/multi-market route is not the selected pool')
        swap_info = route[0].get('swapInfo') or {}
        # Crucial: never certify some other Raydium pool as this pool.
        if swap_info.get('ammKey') != pool_address:
            raise QuoteUnavailable('Jupiter selected DIFFERENT pool than DEX Screener')
        if swap_info.get('inputMint') != in_mint or swap_info.get('outputMint') != out_mint:
            raise QuoteUnavailable('Route uses different tokens')
        amt = int(data.get('outAmount') or 0)
        if amt <= 0: raise QuoteUnavailable('Zero output')
        return Quote(in_amount, amt, pool_address, str(swap_info.get('label') or dex),
                     data.get('contextSlot'), time.monotonic())


async def evaluate_candidate(c: Candidate, token: Token, settings, quoter, all_pools,
                             sizes: tuple[float, ...] | None = None) -> dict:
    """Evaluate complete round trip using two pool-locked JUP quotes per size.

    Both snapshots can become stale; this is quote-backed PAPER only, not an
    atomic transaction or a guaranteed executable PnL.
    """
    if not quoter: raise QuoteUnavailable('No Jupiter API key')
    if c.buy.mint != c.sell.mint or c.buy.quote_mint != c.sell.quote_mint:
        raise QuoteUnavailable('Different mint pair')
    rate = robust_quote_usd(all_pools, c.quote_mint)
    if rate <= 0: raise QuoteUnavailable('Unable to value the quote asset')
    decimals = 9 if c.quote_mint == WSOL else 6 if c.quote_mint == USDC else None
    if decimals is None: raise QuoteUnavailable('Non-SOL/USDC quote asset not supported for paper fills')
    if token.decimals < 0 or token.decimals > 18: raise QuoteUnavailable('Invalid token decimals')
    rows = []
    for usd in sizes or settings.trade_sizes:
        # Cheap liquidity cap to avoid pretending $100 can be filled in a $25 pool.
        if usd > settings.max_trade_fraction * min(c.buy.liquidity_usd, c.sell.liquidity_usd):
            rows.append({'size_usd': usd, 'status': 'SKIP_LIQUIDITY_CAP'})
            continue
        in_raw = int((usd / rate) * (10**decimals))
        if in_raw <= 0: continue
        try:
            start = time.monotonic()
            q_buy = await quoter.quote_exact_pool(c.quote_mint, c.mint, in_raw,
                                                  c.buy.dex, c.buy.address)
            q_sell = await quoter.quote_exact_pool(c.mint, c.quote_mint, q_buy.out_amount,
                                                   c.sell.dex, c.sell.address)
            age = time.monotonic() - start
            if age > settings.quote_max_age_seconds:
                raise QuoteUnavailable('Round-trip quotes stale')
            roundtrip = q_sell.out_amount / 10**decimals * rate
            # DEX fees and instantaneous size price impact are included in route outAmount.
            # Slippage guard is additionally applied to two legs; gas buffered in USD.
            haircut = (1 - settings.slippage_buffer_bps / 10000)**2
            conservative_return = roundtrip * haircut
            net = conservative_return - usd - settings.network_buffer_usd
            rows.append({
                'size_usd': usd, 'status': 'QUOTE_BACKED_PAPER',
                'buy_token_qty': q_buy.out_amount / 10**token.decimals,
                'return_usd_before_buffers': round(roundtrip, 6),
                'estimated_net_usd': round(net, 6),
                'estimated_roi_pct': round(100 * net / usd, 4),
                'quote_age_seconds': round(age, 2),
                'route_buy': q_buy.label, 'route_sell': q_sell.label,
                'quote_source': 'Jupiter Swap V2 /order (read only; routePlan exact-pool verified)',
            })
        except QuoteUnavailable as e:
            rows.append({'size_usd': usd, 'status': 'UNVERIFIED', 'reason': str(e)})
            # If endpoint is unavailable or selecting other pools, don't waste quota.
            if 'HTTP ' in str(e) or 'DIFFERENT pool' in str(e):
                break
    feasible = [r for r in rows if r['status'] == 'QUOTE_BACKED_PAPER']
    best = max(feasible, key=lambda r: r['estimated_net_usd'], default=None)
    return {'checks': rows, 'best': best, 'usd_per_quote': rate}
