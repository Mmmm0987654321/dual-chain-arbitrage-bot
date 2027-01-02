from dataclasses import dataclass, asdict, field
from typing import Any

WSOL = 'So11111111111111111111111111111111111111112'
USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
WIF = 'EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm'


@dataclass(frozen=True)
class Token:
    symbol: str
    mint: str
    decimals: int
    enabled: bool = True

    def json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Pool:
    token_symbol: str
    mint: str
    quote_mint: str
    quote_symbol: str
    dex: str
    address: str
    price_usd: float
    price_native: float
    liquidity_usd: float
    volume_h24: float
    created_ms: int | None
    url: str
    labels: tuple[str, ...] = ()
    market_cap_usd: float | None = None
    fdv_usd: float | None = None
    buys_h24: int | None = None
    sells_h24: int | None = None

    def json(self) -> dict:
        return asdict(self)


@dataclass
class Candidate:
    token_symbol: str
    mint: str
    quote_mint: str
    quote_symbol: str
    buy: Pool
    sell: Pool
    spread_pct: float
    risk_flags: list[str] = field(default_factory=list)
    score: float = 0
    status: str = 'INDICATIVE_ONLY'
    estimated_net_usd: float | None = None
    optimal_size_usd: float | None = None
    route_buy: str | None = None
    route_sell: str | None = None
    market_cap_usd: float | None = None
    fdv_usd: float | None = None
    verified: bool | None = None
    organic_score: float | None = None
    model_best_size_usd: float | None = None
    model_net_usd: float | None = None
    updated_at: str = ''
    reason: str = ''

    @property
    def key(self) -> str:
        return f'{self.mint}:{self.buy.address}:{self.sell.address}'

    def json(self) -> dict[str, Any]:
        return {
            'key': self.key, 'token_symbol': self.token_symbol, 'mint': self.mint,
            'quote_mint': self.quote_mint, 'quote_symbol': self.quote_symbol,
            'buy': self.buy.json(), 'sell': self.sell.json(),
            'spread_pct': round(self.spread_pct, 5), 'risk_flags': self.risk_flags,
            'score': round(self.score, 4), 'status': self.status,
            'estimated_net_usd': self.estimated_net_usd,
            'optimal_size_usd': self.optimal_size_usd,
            'route_buy': self.route_buy, 'route_sell': self.route_sell,
            'market_cap_usd': self.market_cap_usd, 'fdv_usd': self.fdv_usd,
            'verified': self.verified, 'organic_score': self.organic_score,
            'model_best_size_usd': self.model_best_size_usd, 'model_net_usd': self.model_net_usd,
            'updated_at': self.updated_at, 'reason': self.reason,
        }
