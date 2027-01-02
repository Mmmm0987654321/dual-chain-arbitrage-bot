/** Demo uses synthetic fixtures; never fetches or sends real trades. */
import {amountChoices,validateCandidate} from '../guard.mjs';
const token='0x0000000000000000000000000000000000000003';
const quote='0x55d398326f99059ff775485246999027b3197955';
const c={key:'SYNTHETIC-TEST-ONLY',chain:'bsc',mint:token,quote_mint:quote,gap_pct:3.2,
 buy:{address:'0x0000000000000000000000000000000000000001',mint:token,quote,liquidity_usd:40000,price_usd:1.00},
 sell:{address:'0x0000000000000000000000000000000000000002',mint:token,quote,liquidity_usd:42000,price_usd:1.032},
 security:{passed:true,flags:[],buy_tax:0,sell_tax:0}};
validateCandidate(c,'bsc',20);
const f=0.9975;
function model(size){
  const buyCash=20000,sellCash=21000,tokenBuy=20000,tokenSell=sellCash/1.032;
  const tokens=tokenBuy*(size*f)/(buyCash+size*f);
  const output=sellCash*(tokens*f)/(tokenSell+tokens*f);
  return {tradeUSD:size,receivedUSD:+output.toFixed(4),netBeforeGasUSD:+(output-size).toFixed(4),
    netAfterAssumedGasUSD:+(output-size-0.12).toFixed(4)};
}
const results=amountChoices(45,50).map(model);
console.log(JSON.stringify({DEMO_ONLY:true,chain:'bsc',token:'SYNTHETIC-TOKEN-NOT-REAL',
  poolPrices:{buy:1,sell:1.032},poolsLiquidityUsd:[40000,42000],
  feeAssumptionPerSwap:'0.25%',assumedGasUSD:0.12,results,
  bestTrade:results.reduce((a,b)=>b.netAfterAssumedGasUSD>a.netAfterAssumedGasUSD?b:a),
  note:'Sample mathematics only. No live exchange quote, wallet, transaction, or revenue.'},null,2));
