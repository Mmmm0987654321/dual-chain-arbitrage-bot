"""Illustrative CPMM buy+sell sizing, NEVER a tradable quote.
CLMM, DLMM, routing fees, Token-2022 extensions and dynamic liquidity not modelled.
"""
import math


def cpmm_model(buy, sell, sizes, fee_bps=30, network_fee_usd=0.04,
               max_pool_fraction=0.02):
    output=[]
    if buy.mint != sell.mint or buy.quote_mint != sell.quote_mint: return output
    if not buy.price_usd or not sell.price_usd: return output
    for amount in sizes:
        if not 0 < amount <= max_pool_fraction*min(buy.liquidity_usd,sell.liquidity_usd):
            output.append({'size_usd': amount, 'status': 'LIQUIDITY_LIMIT'}); continue
        # Both sides are assumed simple 50:50 constant-product pools with USD quote.
        # This is an education model; DEX Screener liquidity alone cannot identify the curve.
        buy_q=buy.liquidity_usd/2
        buy_b=buy_q/buy.price_usd
        sell_q=sell.liquidity_usd/2
        sell_b=sell_q/sell.price_usd
        fee=1-fee_bps/10000
        in_q=amount*fee
        tokens_out=buy_b*in_q/(buy_q+in_q)
        sale_in=tokens_out*fee
        usd_out=sell_q*sale_in/(sell_b+sale_in)
        pnl=usd_out-amount-network_fee_usd
        output.append({'size_usd':amount,'status':'CPMM_MODEL_ONLY',
                       'tokens_out':round(tokens_out,8),
                       'estimated_exit_usd':round(usd_out,6),
                       'estimated_net_usd':round(pnl,6),
                       'estimated_roi_pct':round(pnl/amount*100,4)})
    return output


def dex_pair_statistics(candidates, settings=None):
    data={}
    for c in candidates:
        key=' / '.join(sorted((c.buy.dex, c.sell.dex)))
        row=data.setdefault(key, {'dex_pair':key,'seen':0,'max_indicative_spread_pct':0,
                                  'eligible':0, 'best_cpmm_model_net_usd':None})
        row['seen']+=1
        row['max_indicative_spread_pct']=max(row['max_indicative_spread_pct'],c.spread_pct)
        if (not c.risk_flags or c.risk_flags==['SAME_DEX_DIFFERENT_POOL']): row['eligible']+=1
        if c.model_net_usd is not None:
            row['best_cpmm_model_net_usd']=max(row['best_cpmm_model_net_usd'] if row['best_cpmm_model_net_usd'] is not None else -math.inf,c.model_net_usd)
    return sorted(data.values(),key=lambda x:(x['eligible'],x['best_cpmm_model_net_usd'] or -1e9),reverse=True)
