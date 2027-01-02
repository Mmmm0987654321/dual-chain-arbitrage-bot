import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')


def env_float(key: str, default: float) -> float:
    try: return float(os.environ.get(key, default))
    except ValueError: return default


def env_int(key: str, default: int) -> int:
    try: return int(os.environ.get(key, default))
    except ValueError: return default


@dataclass
class Settings:
    jupiter_api_key: str = os.environ.get('JUPITER_API_KEY', '').strip()
    dashboard_token: str = os.environ.get('DASHBOARD_TOKEN', '').strip()
    start_balance_usd: float = env_float('PAPER_START_BALANCE_USD', 50)
    scan_interval_seconds: int = max(20, env_int('SCAN_INTERVAL_SECONDS', 35))
    min_pool_liquidity_usd: float = max(0, env_float('MIN_POOL_LIQUIDITY_USD', 1500))
    min_pool_volume_h24_usd: float = max(0, env_float('MIN_POOL_VOLUME_H24_USD', 500))
    max_pool_liquidity_usd: float = max(1, env_float('MAX_POOL_LIQUIDITY_USD', 1000000000000))
    min_24h_swaps: int = max(0, env_int('MIN_24H_SWAPS', 20))
    min_spread_pct: float = max(0, env_float('MIN_SPREAD_PCT', 0.05))
    max_trade_fraction: float = min(0.20, max(0.001, env_float('MAX_TRADE_POOL_LIQUIDITY_FRACTION', 0.02)))
    min_net_profit_usd: float = max(0, env_float('MIN_NET_PROFIT_USD', 0.10))
    max_spread_pct: float = max(0.1, env_float('MAX_SPREAD_PCT', 30))
    slippage_buffer_bps: int = max(0, min(500, env_int('PAPER_SLIPPAGE_BUFFER_BPS', 50)))
    network_buffer_usd: float = max(0, env_float('NETWORK_BUFFER_USD', 0.04))
    max_candidates_per_cycle: int = max(0, min(5, env_int('MAX_CANDIDATES_PER_CYCLE', 2)))
    quote_max_age_seconds: float = max(5, env_float('QUOTE_MAX_AGE_SECONDS', 25))
    database_path: str = os.environ.get('DATABASE_PATH', str(ROOT / 'arb.sqlite3'))
    # Paper-only discovery: batch Jupiter Token V2 metadata and scan 25-60 mints per cycle.
    auto_discover_tokens: bool = os.environ.get('AUTO_DISCOVER_TOKENS', 'true').lower() == 'true'
    discovery_category: str = os.environ.get('DISCOVERY_CATEGORY', 'toptraded')
    max_auto_tokens: int = max(0, min(80, env_int('MAX_AUTO_TOKENS', 30)))
    min_organic_score: float = max(0, min(100, env_float('MIN_ORGANIC_SCORE', 35)))
    min_market_cap_usd: float = max(0, env_float('MIN_MARKET_CAP_USD', 1000000))
    max_market_cap_usd: float = max(1, env_float('MAX_MARKET_CAP_USD', 1000000000000))
    max_fdv_usd: float = max(1, env_float('MAX_FDV_USD', 2000000000000))
    max_top_holder_pct: float = max(0, min(100, env_float('MAX_TOP_HOLDERS_PCT', 70)))
    min_pool_age_hours: float = max(0, env_float('MIN_POOL_AGE_HOURS', 24))
    max_profile_age_seconds: int = max(60, env_int('MAX_PROFILE_AGE_SECONDS', 1800))
    fee_buffer_bps_per_leg: int = max(0, min(1000, env_int('SWAP_FEE_BUFFER_BPS_PER_LEG', 30)))
    # Token-2022 transfer fees/hooks are unknown by default; execution eligibility fail-closed.
    trade_sizes: tuple[float, ...] = (5., 10., 15., 20., 30., 40., 45.)
    host: str = os.environ.get('HOST', '127.0.0.1')
    port: int = env_int('PORT', 8000)

    def public(self):
        return {
            'mode': 'PAPER_ONLY', 'has_jupiter_key': bool(self.jupiter_api_key),
            'source': 'DEX Screener (market discovery)',
            'validation': 'Jupiter Swap V2 routePlan exact-pool match only; otherwise UNVERIFIED',
            'auto_discover_tokens': self.auto_discover_tokens,
            'max_auto_tokens': self.max_auto_tokens,
            'discovery_category': self.discovery_category,
            'min_market_cap_usd': self.min_market_cap_usd,
            'max_market_cap_usd': self.max_market_cap_usd,
            'max_fdv_usd': self.max_fdv_usd,
            'min_organic_score': self.min_organic_score,
            'max_top_holder_pct': self.max_top_holder_pct,
            'min_pool_age_hours': self.min_pool_age_hours,
            'fee_buffer_bps_per_leg': self.fee_buffer_bps_per_leg,
            'scan_interval_seconds': self.scan_interval_seconds,
            'min_pool_liquidity_usd': self.min_pool_liquidity_usd,
            'max_pool_liquidity_usd': self.max_pool_liquidity_usd,
            'min_24h_swaps': self.min_24h_swaps,
            'min_spread_pct': self.min_spread_pct,
            'min_pool_volume_h24_usd': self.min_pool_volume_h24_usd,
            'max_trade_fraction': self.max_trade_fraction,
            'min_net_profit_usd': self.min_net_profit_usd,
            'max_spread_pct': self.max_spread_pct,
            'slippage_buffer_bps': self.slippage_buffer_bps,
            'network_buffer_usd': self.network_buffer_usd,
            'trade_sizes': list(self.trade_sizes),
            'token_auth_required': bool(self.dashboard_token),
        }
