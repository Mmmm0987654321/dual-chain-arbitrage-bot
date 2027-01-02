"""Educational constant-product toy AMM; NOT a concentrated liquidity estimate."""
import math


def simulate_50_50(*, pool_liquidity_usd: float, token_price_usd: float,
                   crash_pct: float, spend_usd: float, target_price_usd: float,
                   fee_bps: int = 30) -> dict:
    if not 0 < pool_liquidity_usd <= 1e9: raise ValueError('Pool liquidity out of range')
    if not 0 < token_price_usd <= 1e9 or not 0 < target_price_usd <= 1e9:
        raise ValueError('Price out of range')
    if not 0 <= crash_pct < 100: raise ValueError('Crash % must be less than 100')
    if not 0 < spend_usd <= 1e8: raise ValueError('Spend out of range')
    if not 0 <= fee_bps < 10000: raise ValueError('Invalid fee')
    # A 50/50 constant-product pool has two asset reserves worth L/2 each.
    y0 = pool_liquidity_usd / 2  # USD-equivalent quote reserve
    x0 = y0 / token_price_usd   # token reserve
    k = x0 * y0
    factor = math.sqrt(1 - crash_pct / 100)
    x1 = x0 / factor
    y1 = y0 * factor
    # Selling tokens to create price crash requires x1 - x0 tokens;
    # pool pays y0 - y1 quote currency, less real fee effects.
    tokens_sold_to_crash = x1 - x0
    crash_proceeds_usd = y0 - y1
    effective_in = spend_usd * (1 - fee_bps/10000)
    y2 = y1 + effective_in
    x2 = k / y2
    tokens_bought = x1 - x2
    final_pool_price = y2 / x2
    gross_sale = tokens_bought * target_price_usd
    # Deep pool's slippage and exit fees omitted intentionally.
    return {
        'model': '50/50 CONSTANT PRODUCT ILLUSTRATION (NOT A REAL POOL QUOTE)',
        'pool_initial_usd': round(pool_liquidity_usd, 6),
        'pool_price_before_usd': round(token_price_usd, 8),
        'pool_price_after_crash_usd': round(token_price_usd * factor**2, 8),
        'tokens_sold_to_move_price': round(tokens_sold_to_crash, 6),
        'crash_trade_proceeds_usd_before_fees': round(crash_proceeds_usd, 6),
        'buy_spend_usd': spend_usd,
        'tokens_bought_after_crash': round(tokens_bought, 6),
        'average_buy_usd_per_token': round(spend_usd / tokens_bought, 8) if tokens_bought else None,
        'pool_price_after_buy_usd': round(final_pool_price, 8),
        'exit_price_assumed_usd': target_price_usd,
        'estimated_exit_usd_before_exit_fees_slippage': round(gross_sale, 6),
        'estimated_buy_leg_pnl_usd_before_exit_fees_and_crash_cost': round(gross_sale-spend_usd, 6),
        'warning': 'NOT a complete strategy PnL. Crash cost, target-pool slippage, trading fees and gas omitted; model excludes CLMM/DLMM pools.',
    }
