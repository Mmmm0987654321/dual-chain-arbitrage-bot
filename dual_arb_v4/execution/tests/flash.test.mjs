import test from 'node:test';
import assert from 'node:assert/strict';
import {ceilDiv,premiumUnits,loanSizeCandidates,validateRoundTrip,pickMaxNet} from '../flash/optimizer.mjs';
import {kaminoFeeUnits} from '../flash/kamino.mjs';
test('premium rounds up',()=>{
  assert.equal(premiumUnits(1000001n,5),501n);
  assert.equal(kaminoFeeUnits(1_000_000n,11529215046068n),10n);
  assert.equal(kaminoFeeUnits(1_000_001n,11529215046068n),11n);
  assert.throws(()=>premiumUnits(-1n,5));
});
test('loan never exceeds 80 percent of liquidity',()=>{
  const samples=loanSizeCandidates(1000000000n,100000000n,6);
  assert.equal(samples.at(-1),80000000n);
  assert(samples.every(x=>x<=80000000n));
});
test('reject unprofitable second leg or insufficient token',()=>{
  const x={amount:1000n,buyMinTokens:500n,sellInputTokens:500n,
    sellMinBase:1005n,premium:5n,gasBuffer:1n,minProfit:1n};
  assert.throws(()=>validateRoundTrip(x));
  assert.throws(()=>validateRoundTrip({...x,sellInputTokens:501n}));
  assert.equal(validateRoundTrip({...x,sellMinBase:1020n}).guaranteedNetUnits,14n);
});
test('choose highest net; tie chooses smaller principal',()=>{
  assert.equal(pickMaxNet([{amount:10n,netUnits:2n},{amount:5n,netUnits:2n}]).amount,5n);
  assert.throws(()=>pickMaxNet([{amount:1n,netUnits:0n}]));
});
