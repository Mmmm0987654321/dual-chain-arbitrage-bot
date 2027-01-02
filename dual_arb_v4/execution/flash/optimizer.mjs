/** Worst-case, integer-only notional sizing for USDC/USDT atomic arbitrage. */
export function ceilDiv(a,b) {
  if(typeof a!=='bigint'||typeof b!=='bigint'||a<0n||b<=0n)throw Error('Invalid division');
  return (a+b-1n)/b;
}
export function premiumUnits(amount,bps) {
  if(typeof amount!=='bigint'||amount<=0n||!Number.isSafeInteger(bps)||bps<0||bps>10000)
    throw Error('Invalid premium');
  return ceilDiv(amount*BigInt(bps),10000n);
}
export function loanSizeCandidates(maxUnits,liquidityUnits,decimals=6) {
  if(typeof maxUnits!=='bigint'||typeof liquidityUnits!=='bigint'||maxUnits<=0n||liquidityUnits<=0n)throw Error('Invalid capacity');
  if(!Number.isSafeInteger(decimals)||decimals<0||decimals>18)throw Error('Invalid decimals');
  const cap=maxUnits<liquidityUnits*80n/100n?maxUnits:liquidityUnits*80n/100n;
  const min=10n**BigInt(decimals);
  const sizes=[10n,20n,35n,50n,70n,85n,100n].map(f=>cap*f/100n).filter(x=>x>=min);
  if(!sizes.length)throw Error('Loan liquidity below minimum');
  return [...new Set(sizes.map(String))].map(BigInt);
}
export function validateRoundTrip({amount,buyMinTokens,sellInputTokens,sellMinBase,premium,gasBuffer,minProfit}) {
  for(const x of [amount,buyMinTokens,sellInputTokens,sellMinBase,premium,gasBuffer,minProfit])
    if(typeof x!=='bigint'||x<0n)throw Error('Invalid token amount');
  if(amount===0n||buyMinTokens===0n||sellInputTokens===0n||sellInputTokens>buyMinTokens)
    throw Error('Cannot fund second leg');
  const repayment=amount+premium, required=repayment+gasBuffer+minProfit;
  if(sellMinBase<required)throw Error('Profit below worst-case requirement');
  return {repayment,required,guaranteedNetUnits:sellMinBase-repayment-gasBuffer};
}
export function pickMaxNet(items) {
  const good=items.filter(x=>x&&typeof x.netUnits==='bigint'&&x.netUnits>0n&&typeof x.amount==='bigint'&&x.amount>0n);
  if(!good.length)throw Error('No profitable executable loan size');
  return good.reduce((a,b)=>b.netUnits>a.netUnits||(b.netUnits===a.netUnits&&b.amount<a.amount)?b:a);
}
