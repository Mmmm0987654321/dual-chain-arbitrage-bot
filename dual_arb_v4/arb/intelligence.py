"""Read-only Jupiter Tokens V2 discovery and conservative security signals.

`verified` is a label and NOT a statement that a token is financially safe.
We intentionally use fail-closed risk rules for paper-quote eligibility.
"""
from dataclasses import dataclass, asdict
import asyncio
import math
import time
import httpx
from .market import validate_mint

JUP_TOKENS = 'https://api.jup.ag/tokens/v2'
SPL_TOKEN = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
TOKEN_2022 = 'TokenzQdBNbLqP5VEhdkAS6EPF32e9V9f1ZR9AiD3z'


def number(value):
    try:
        v = float(value)
        return v if math.isfinite(v) and v >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class TokenIntel:
    mint: str
    symbol: str
    decimals: int
    verified: bool | None
    organic_score: float | None
    market_cap_usd: float | None
    fdv_usd: float | None
    reported_liquidity_usd: float | None
    holders: int | None
    mint_authority_disabled: bool | None
    freeze_authority_disabled: bool | None
    top_holders_pct: float | None
    suspicious: bool
    token_program: str
    observed_at: float

    def json(self):
        return asdict(self)


def decode_token(raw: dict, expected_mint: str | None = None) -> TokenIntel | None:
    if not isinstance(raw, dict): return None
    mint = raw.get('id')
    if not validate_mint(mint) or (expected_mint and mint != expected_mint): return None
    try: decimals = int(raw.get('decimals'))
    except (TypeError, ValueError): return None
    if not 0 <= decimals <= 18: return None
    symbol = ''.join(ch for ch in str(raw.get('symbol') or '?').upper() if ch.isalnum())[:20]
    audit = raw.get('audit') if isinstance(raw.get('audit'), dict) else {}
    def boolean(name):
        value = audit.get(name)
        return value if isinstance(value, bool) else None
    return TokenIntel(
        mint=mint, symbol=symbol or '?', decimals=decimals,
        verified=raw.get('isVerified') if isinstance(raw.get('isVerified'), bool) else None,
        organic_score=number(raw.get('organicScore')),
        market_cap_usd=number(raw.get('mcap')),
        fdv_usd=number(raw.get('fdv')),
        reported_liquidity_usd=number(raw.get('liquidity')),
        holders=int(raw['holderCount']) if isinstance(raw.get('holderCount'), int) and raw['holderCount']>=0 else None,
        mint_authority_disabled=boolean('mintAuthorityDisabled'),
        freeze_authority_disabled=boolean('freezeAuthorityDisabled'),
        top_holders_pct=number(audit.get('topHoldersPercentage')),
        suspicious=bool(audit.get('isSus', False)),
        token_program=str(raw.get('tokenProgram') or ''),
        observed_at=time.time())


def security_flags(profile: TokenIntel | None, settings) -> list[str]:
    if profile is None: return ['UNKNOWN_TOKEN_SECURITY']
    flags = []
    if profile.verified is not True: flags.append('NOT_VERIFIED')
    if profile.suspicious: flags.append('SUSPICIOUS_TOKEN')
    if profile.mint_authority_disabled is not True: flags.append('MINT_AUTHORITY_UNCONFIRMED')
    if profile.freeze_authority_disabled is not True: flags.append('FREEZE_AUTHORITY_UNCONFIRMED')
    if profile.token_program != SPL_TOKEN: flags.append('UNSUPPORTED_TOKEN_PROGRAM_OR_TAX_UNKNOWN')
    if profile.organic_score is None or profile.organic_score < settings.min_organic_score:
        flags.append('LOW_OR_UNKNOWN_ORGANIC_SCORE')
    if profile.top_holders_pct is None or profile.top_holders_pct > settings.max_top_holder_pct:
        flags.append('HOLDER_CONCENTRATION_UNKNOWN_OR_HIGH')
    if profile.market_cap_usd is None: flags.append('UNKNOWN_MARKET_CAP')
    elif not settings.min_market_cap_usd <= profile.market_cap_usd <= settings.max_market_cap_usd:
        flags.append('MARKET_CAP_OUT_OF_RANGE')
    if profile.fdv_usd is None: flags.append('UNKNOWN_FDV')
    elif profile.fdv_usd > settings.max_fdv_usd: flags.append('FDV_OUT_OF_RANGE')
    if time.time() - profile.observed_at > settings.max_profile_age_seconds:
        flags.append('STALE_TOKEN_SECURITY')
    return flags


class JupiterTokenIntel:
    def __init__(self, client: httpx.AsyncClient, api_key: str = ''):
        self.client = client
        self.headers = {'x-api-key': api_key} if api_key else {}
        self._lock = asyncio.Lock()
        self._last = 0.0
        self._interval = 1.1 if api_key else 2.1

    async def _get(self, path: str, params: dict | None = None):
        async with self._lock:
            wait = self._interval - (time.monotonic() - self._last)
            if wait > 0: await asyncio.sleep(wait)
            self._last = time.monotonic()
            response = await self.client.get(JUP_TOKENS + path, params=params,
                                             headers=self.headers, timeout=18)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list): raise ValueError('Jupiter token API response is not a list')
            return data

    async def discover(self, category: str, limit: int) -> list[TokenIntel]:
        if category not in ('toptraded', 'toptrending', 'toporganicscore'):
            raise ValueError('Invalid token category')
        rows = await self._get(f'/{category}/1h', {'limit': min(100, max(1, limit))})
        return [p for row in rows if (p := decode_token(row)) is not None][:limit]

    async def resolve(self, mints: list[str]) -> dict[str, TokenIntel]:
        out = {}
        for start in range(0, len(mints), 100):
            batch = mints[start:start+100]
            if not batch: continue
            rows = await self._get('/search', {'query': ','.join(batch)})
            requested = set(batch)
            for row in rows:
                p = decode_token(row)
                if p and p.mint in requested: out[p.mint] = p
        return out
