from arb.simulator import simulate_50_50
import pytest

def test_example_historical_tiny_pool():
    result=simulate_50_50(pool_liquidity_usd=25.51,token_price_usd=.297,
                          crash_pct=75,spend_usd=1000,target_price_usd=.2315)
    assert result['pool_price_after_crash_usd']==.07425
    assert 80 < result['tokens_bought_after_crash'] < 90
    assert result['estimated_exit_usd_before_exit_fees_slippage'] < 21
    assert result['estimated_buy_leg_pnl_usd_before_exit_fees_and_crash_cost'] < -970

def test_buy_pushes_price_up():
    result=simulate_50_50(pool_liquidity_usd=1000,token_price_usd=.5,
                          crash_pct=50,spend_usd=100,target_price_usd=.5)
    assert result['pool_price_after_buy_usd'] > result['pool_price_after_crash_usd']

def test_crash_not_free_money():
    result=simulate_50_50(pool_liquidity_usd=25,token_price_usd=.25,
                          crash_pct=75,spend_usd=1000,target_price_usd=.25)
    assert result['tokens_sold_to_move_price'] > 0
    assert result['crash_trade_proceeds_usd_before_fees'] < 25

def test_invalid_crash():
    with pytest.raises(ValueError):
        simulate_50_50(pool_liquidity_usd=25,token_price_usd=.25,
                       crash_pct=100,spend_usd=10,target_price_usd=.25)
