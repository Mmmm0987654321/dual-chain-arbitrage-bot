import test from 'node:test';
import assert from 'node:assert/strict';
import {validateCandidate,amountChoices} from '../guard.mjs';
import {isExactPool,assertGuaranteedRoundTrip} from '../solana.mjs';
import {verifyV2Pools} from '../bnb.mjs';
const base='0x55d398326f99059ff775485246999027b3197955';
const token='0x0000000000000000000000000000000000000003';
const candidate=()=>({chain:'bsc',mint:token,quote_mint:base,gap_pct:2,
 buy:{address:'a',mint:token,quote:base,liquidity_usd:20000},
 sell:{address:'b',mint:token,quote:base,liquidity_usd:25000},
 security:{passed:true,flags:[],buy_tax:0,sell_tax:0}});
test('accepts bounded amount choices',()=>assert.deepEqual(amountChoices(20,20),[5,10,15,20]));
test('rejects fake mint in sell pool',()=>{const c=candidate();c.sell.mint='not same';assert.throws(()=>validateCandidate(c,'bsc',20),/mismatch/)});
test('rejects fee-on-transfer token',()=>{const c=candidate();c.security.sell_tax=0.05;assert.throws(()=>validateCandidate(c,'bsc',20),/tax-free/)});
test('rejects insufficient liquidity',()=>{const c=candidate();c.buy.liquidity_usd=25;assert.throws(()=>validateCandidate(c,'bsc',20),/liquidity/)});
test('rejects extreme fake spread',()=>{const c=candidate();c.gap_pct=75;assert.throws(()=>validateCandidate(c,'bsc',20),/gap/)});
test('Solana base58 addresses are case-sensitive',()=>{const c={chain:'solana',mint:'CaseSensitiveMint',quote_mint:'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',gap_pct:3,verified:true,risk_flags:[],buy:{address:'a',mint:'CaseSensitiveMint',quote_mint:'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',liquidity_usd:20000},sell:{address:'b',mint:'casesensitivemint',quote_mint:'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',liquidity_usd:30000}};assert.throws(()=>validateCandidate(c,'solana',20),/mismatch/)});
test('accepts safe BNB fixture',()=>assert.equal(validateCandidate(candidate(),'bsc',20),true));
test('rejects duplicate routers',()=>assert.throws(()=>verifyV2Pools('a','b','c','c'),/Same router/));
test('exact amm key required',()=>{
 const q={inputMint:'base',outputMint:'token',routePlan:[{percent:100,swapInfo:{ammKey:'target',inputMint:'base',outputMint:'token'}}]};
 assert.equal(isExactPool(q,'target','base','token'),true);
 assert.equal(isExactPool(q,'different','base','token'),false);
});
test('reject insufficient guaranteed output',()=>assert.throws(()=>assertGuaranteedRoundTrip({otherAmountThreshold:'400'},{inAmount:'400',otherAmountThreshold:'1000'},'1000','5','10'),/principal/));
test('accept sufficient guaranteed output',()=>assert.equal(assertGuaranteedRoundTrip({otherAmountThreshold:'500'},{inAmount:'490',otherAmountThreshold:'1030'},'1000','5','10'),true));
