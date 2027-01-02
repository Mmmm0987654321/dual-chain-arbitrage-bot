import asyncio
import math
import time
from collections import defaultdict
from datetime import datetime, timezone
import httpx
from .models import Token, Pool, Candidate, WSOL, USDC

DEX_API = 'https://api.dexscreener.com'


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def finite_pos(value) -> float:
    try:
        n = float(value)
        return n if math.isfinite(n) and n > 0 else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def validate_mint(address: str) -> bool:
    # Solana public keys use Base58. Full cryptographic curve check is not needed for lookup.
    alphabet = set('123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz')
    return isinstance(address, str) and 32 <= len(address) <= 44 and all(c in alphabet for c in address)


def normalise_pool(row: dict, token: Token) -> Pool | None:
    """Match the complete token mint on EITHER side; invert when it is quote.

    DEX Screener's priceUsd is the base asset USD price. priceNative is
    quote units per base, so invert both correctly if the watched mint is quote.
    """
    if row.get('chainId') != 'solana': return None
    base = row.get('baseToken') or {}
    quote = row.get('quoteToken') or {}
    base_mint, quote_mint = base.get('address'), quote.get('address')
    inverted = quote_mint == token.mint and base_mint != token.mint
    if base_mint != token.mint and not inverted: return None
    qmint = base_mint if inverted else quote_mint
    if not validate_mint(qmint) or qmint == token.mint: return None
    observed_usd = finite_pos(row.get('priceUsd'))
    observed_native = finite_pos(row.get('priceNative'))
    if not observed_usd or not observed_native: return None
    price_usd = observed_usd / observed_native if inverted else observed_usd
    price_native = 1 / observed_native if inverted else observed_native
    liq = finite_pos((row.get('liquidity') or {}).get('usd'))
    vol = finite_pos((row.get('volume') or {}).get('h24'))
    dex = str(row.get('dexId') or '').strip().lower()
    addr = str(row.get('pairAddress') or '')
    if not liq or not validate_mint(addr) or not dex: return None
    created = row.get('pairCreatedAt')
    created = int(created) if isinstance(created, (int, float)) and created > 0 else None
    url = str(row.get('url') or '')
    if not url.startswith('https://dexscreener.com/solana/'):
        url = 'https://dexscreener.com/solana/' + addr
    txns = (row.get('txns') or {}).get('h24') or {}
    return Pool(token.symbol, token.mint, qmint,
                str(base.get('symbol') if inverted else quote.get('symbol') or '?'),
                dex, addr, price_usd, price_native, liq, vol, created, url,
                tuple(str(s) for s in (row.get('labels') or [])),
                None if inverted else finite_pos(row.get('marketCap')) or None,
                None if inverted else finite_pos(row.get('fdv')) or None,
                int(txns.get('buys') or 0), int(txns.get('sells') or 0))


class DexScreener:
    def __init__(self, client: httpx.AsyncClient): self.client = client

    async def get_pools(self, token: Token) -> list[Pool]:
        url = f'{DEX_API}/token-pairs/v1/solana/{token.mint}'
        for attempt in range(3):
            try:
                response = await self.client.get(url, timeout=15)
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < 2:
                        await asyncio.sleep(1.0 * 2**attempt)
                        continue
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, list):
                    raise ValueError('DEX Screener response must be array')
                unique = {}
                for row in data:
                    if not isinstance(row, dict): continue
                    pool = normalise_pool(row, token)
                    if pool: unique[pool.address] = pool
                return list(unique.values())
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt == 2: raise
                await asyncio.sleep(2**attempt)
        return []


def pool_flags(pool: Pool, settings, now_ms: int) -> list[str]:
    flags = []
    if pool.liquidity_usd < settings.min_pool_liquidity_usd: flags.append('LOW_LIQUIDITY')
    if pool.volume_h24 < settings.min_pool_volume_h24_usd: flags.append('LOW_VOLUME')
    if pool.liquidity_usd > settings.max_pool_liquidity_usd: flags.append('POOL_LIQUIDITY_OUT_OF_RANGE')
    if pool.buys_h24 is None or pool.sells_h24 is None or pool.buys_h24+pool.sells_h24 < settings.min_24h_swaps:
        flags.append('LOW_SWAP_COUNT')
    if pool.created_ms is None:
        flags.append('POOL_AGE_UNKNOWN')
    elif now_ms - pool.created_ms < settings.min_pool_age_hours*3600*1000:
        flags.append('NEW_POOL')
    return flags


def find_candidates(pools: list[Pool], settings, now_ms: int | None = None) -> list[Candidate]:
    now_ms = now_ms or int(time.time() * 1000)
    by_pair: dict[tuple[str, str], list[Pool]] = defaultdict(list)
    for pool in pools:
        # Compare only pairs with EXACT matching base and quote mint.
        by_pair[(pool.mint, pool.quote_mint)].append(pool)
    result: list[Candidate] = []
    for (_, _), group in by_pair.items():
        group.sort(key=lambda p: p.price_native)
        for i, buy in enumerate(group):
            for sell in group[i+1:]:
                if buy.address == sell.address: continue
                spread = (sell.price_native / buy.price_native - 1) * 100
                if not settings.min_spread_pct <= spread <= 1e7: continue
                flags = list(dict.fromkeys(pool_flags(buy, settings, now_ms) + pool_flags(sell, settings, now_ms)))
                if buy.quote_mint not in (WSOL, USDC): flags.append('QUOTE_ASSET_UNSUPPORTED')
                if spread > settings.max_spread_pct: flags.append('EXTREME_SPREAD')
                if buy.dex == sell.dex: flags.append('SAME_DEX_DIFFERENT_POOL')
                risk_weight = 1 / (1 + 0.75 * len(flags))
                minliq = min(buy.liquidity_usd, sell.liquidity_usd)
                score = min(spread, 100) * math.log10(max(minliq, 1) + 1) * risk_weight
                result.append(Candidate(token_symbol=buy.token_symbol, mint=buy.mint,
                    quote_mint=buy.quote_mint, quote_symbol=buy.quote_symbol,
                    buy=buy, sell=sell, spread_pct=spread, risk_flags=flags,
                    score=score, updated_at=utc_now(),
                    reason='Screen-price gap only. Not a fill quote; swap fees and price impact unknown.'))
    result.sort(key=lambda x: x.score, reverse=True)
    return result[:200]


def eligible(candidate: Candidate, settings) -> bool:
    blocked = {'LOW_LIQUIDITY', 'LOW_VOLUME', 'NEW_POOL', 'POOL_AGE_UNKNOWN',
               'EXTREME_SPREAD', 'UNKNOWN_TOKEN_SECURITY', 'NOT_VERIFIED',
               'SUSPICIOUS_TOKEN', 'MINT_AUTHORITY_UNCONFIRMED',
               'FREEZE_AUTHORITY_UNCONFIRMED', 'UNSUPPORTED_TOKEN_PROGRAM_OR_TAX_UNKNOWN',
               'LOW_OR_UNKNOWN_ORGANIC_SCORE', 'HOLDER_CONCENTRATION_UNKNOWN_OR_HIGH',
               'UNKNOWN_MARKET_CAP', 'MARKET_CAP_OUT_OF_RANGE', 'UNKNOWN_FDV',
               'FDV_OUT_OF_RANGE', 'STALE_TOKEN_SECURITY',
               'POOL_LIQUIDITY_OUT_OF_RANGE','LOW_SWAP_COUNT','QUOTE_ASSET_UNSUPPORTED'}
    return not any(f in blocked for f in candidate.risk_flags)


def get_quote_usd_rate(pool: Pool) -> float:
    """USD value of quote asset inferred from a BASE-priced token pair."""
    return pool.price_usd / pool.price_native if pool.price_native > 0 else 0


def robust_quote_usd(pools: list[Pool], quote_mint: str) -> float:
    """Use highest-liquidity matching pair, not the suspicious low-liquidity pool."""
    same = [p for p in pools if p.quote_mint == quote_mint]
    same.sort(key=lambda x: x.liquidity_usd, reverse=True)
    if not same: return 0
    return get_quote_usd_rate(same[0])
