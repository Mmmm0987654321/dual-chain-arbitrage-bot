import fs from 'node:fs';
import path from 'node:path';

export function finiteNumber(x, label) {
  const n = Number(x);
  if (!Number.isFinite(n) || n < 0) throw Error(`Invalid ${label}`);
  return n;
}
export function validateCandidate(c, chain, maxUsd, maxGap = 20) {
  if (!c || c.chain !== chain || !c.buy || !c.sell) throw Error('Wrong chain or candidate structure');
  if (c.buy.address === c.sell.address) throw Error('Same pool, not arbitrage');
  const eq = (a,b) => chain === 'bsc' ? String(a).toLowerCase() === String(b).toLowerCase() : a === b;
  if (!eq(c.mint,c.buy.mint) || !eq(c.mint,c.sell.mint)) throw Error('Token address mismatch');
  const qb=c.buy.quote_mint ?? c.buy.quote;
  const qs=c.sell.quote_mint ?? c.sell.quote;
  if (!qb || !qs || !eq(qb,qs)) throw Error('Quote address mismatch');
  const gap = finiteNumber(c.gap_pct, 'gap_pct');
  if (gap < 0.5 || gap > maxGap) throw Error('Outside allowed price-gap interval');
  const liq1 = finiteNumber(c.buy.liquidity_usd, 'buy liquidity');
  const liq2 = finiteNumber(c.sell.liquidity_usd, 'sell liquidity');
  if (Math.min(liq1, liq2) < Math.max(1500, maxUsd * 100)) throw Error('Pool liquidity insufficient for execution');
  if (chain === 'bsc') {
    const s = c.security || {};
    if (s.passed !== true || (s.flags || []).length || s.buy_tax !== 0 || s.sell_tax !== 0)
      throw Error('BNB token not confirmed tax-free and safe by scanner');
    if (String(c.quote_mint).toLowerCase() !== '0x55d398326f99059ff775485246999027b3197955')
      throw Error('BNB execution is USDT-only');
  } else {
    if (c.verified !== true || (c.risk_flags || []).length > 0) throw Error('Solana token has unresolved risk flags');
    if (c.quote_mint !== 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v')
      throw Error('Solana execution is native USDC-only');
  }
  return true;
}
export function amountChoices(maxUsd, leftoverBudget) {
  const upper = Math.min(45, maxUsd, leftoverBudget);
  return [5, 10, 15, 20, 30, 40, 45].filter(n => n <= upper);
}
export function loadJournal(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); }
  catch (e) { if (e.code === 'ENOENT') return {day:'',spent:0,trades:[]}; throw e; }
}
export function saveJournal(file, journal) {
  fs.mkdirSync(path.dirname(file), {recursive:true, mode:0o700});
  const temp = file + '.tmp';
  fs.writeFileSync(temp, JSON.stringify(journal,null,2), {mode:0o600});
  fs.renameSync(temp,file);
}
export function reserveBudget(file, c, size, limit) {
  const j = loadJournal(file), today = new Date().toISOString().slice(0, 10);
  if (j.day !== today) {j.day=today;j.spent=0;j.trades=[];}
  if (j.spent + size > limit) throw Error('Daily budget exceeded');
  j.spent += size;
  j.trades.push({timestamp:new Date().toISOString(),key:c.key,size,status:'RESERVED'});
  saveJournal(file,j);
  return j;
}
