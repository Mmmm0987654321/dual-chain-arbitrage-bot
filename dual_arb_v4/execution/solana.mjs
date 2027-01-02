import {loadKaminoContext} from './flash/kamino.mjs';
/** Solana atomic USDC -> SPL token -> USDC (two Metis legs, one v0 tx).
 * Prototype: fails closed if an exact AMM key, min-out guarantee, account list,
 * compute/size simulation or signing check is unavailable. No Token-2022 support.
 * Never call for real funds without reviewing/auditing final transaction.
 */
const USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
export const SOL_USDC = USDC;
const API = 'https://api.jup.ag/swap/v2/build';

async function apiBuild(params, key) {
  const response = await fetch(`${API}?${new URLSearchParams(params)}`, {
    headers: key ? {'x-api-key':key} : {},signal:AbortSignal.timeout(12000),
  });
  if (!response.ok) throw Error(`Jupiter /build HTTP ${response.status}: ${(await response.text()).slice(0,120)}`);
  return response.json();
}
export function isExactPool(build, requestedPool, input, output) {
  const routes = build?.routePlan;
  return build.inputMint === input && build.outputMint === output &&
    Array.isArray(routes) && routes.length === 1 &&
    routes[0].swapInfo?.ammKey === requestedPool &&
    routes[0].swapInfo?.inputMint === input && routes[0].swapInfo?.outputMint === output &&
    Number(routes[0].percent ?? 100) === 100;
}
export function assertGuaranteedRoundTrip(buy, sell, originalAmount, minimumProfit, networkCostBuffer) {
  if (BigInt(buy.otherAmountThreshold) < BigInt(sell.inAmount))
    throw Error('Cannot fund sell leg from guaranteed buy-leg output');
  if (BigInt(sell.otherAmountThreshold) < BigInt(originalAmount)+BigInt(minimumProfit)+BigInt(networkCostBuffer))
    throw Error('Second leg does not guarantee principal + profit + fee reserve');
  return true;
}
function ixFromAPI(raw, PublicKey, TransactionInstruction) {
  if (!raw || !raw.programId || !Array.isArray(raw.accounts)) throw Error('Invalid Jupiter instruction');
  return new TransactionInstruction({
    programId:new PublicKey(raw.programId),
    keys:raw.accounts.map(a=>({pubkey:new PublicKey(a.pubkey),isSigner:!!a.isSigner,isWritable:!!a.isWritable})),
    data:Buffer.from(raw.data,'base64'),
  });
}
export async function runSolanaAtomic({candidate,sizeUsd,minNetUsd,slippageBps,mode,env}) {
  const {Connection, Keypair, PublicKey, TransactionInstruction, ComputeBudgetProgram, TransactionMessage, VersionedTransaction,AddressLookupTableAccount} = await import('@solana/web3.js');
  const bs58 = (await import('bs58')).default;
  if (!env.SOLANA_RPC_URL || !env.SOLANA_SECRET_KEY_BASE58) throw Error('Solana wallet/RPC missing');
  const payer = Keypair.fromSecretKey(bs58.decode(env.SOLANA_SECRET_KEY_BASE58));
  const connection=new Connection(env.SOLANA_RPC_URL,'confirmed');
  const amount=BigInt(Math.round(sizeUsd*1_000_000));
  const flashMode=env.FLASH_LOAN_MODE==='ON';
  const kamino=flashMode?await loadKaminoContext({env,payer,secretBytes:bs58.decode(env.SOLANA_SECRET_KEY_BASE58),PublicKey,TransactionInstruction}):null;
  const flashPremium=kamino?kamino.feeUnits(amount):0n;
  const feeBuffer=BigInt(Math.round(Number(env.MAX_GAS_USD ?? 0.35)*1_000_000));
  const minProfit=BigInt(Math.round(minNetUsd*1_000_000));
  const base={taker:payer.publicKey.toBase58(),slippageBps:String(slippageBps),
              wrapAndUnwrapSol:'false',transactionVersion:'0',maxAccounts:'32'};
  const initialTime=Date.now();
  const b1=await apiBuild({...base,inputMint:USDC,outputMint:candidate.mint,amount:String(amount)},env.JUPITER_API_KEY);
  if (!isExactPool(b1,candidate.buy.address,USDC,candidate.mint)) throw Error('Buy quote does not match EXACT target pool');
  const b2=await apiBuild({...base,inputMint:candidate.mint,outputMint:USDC,amount:String(b1.otherAmountThreshold)},env.JUPITER_API_KEY);
  if (!isExactPool(b2,candidate.sell.address,candidate.mint,USDC)) throw Error('Sell quote does not match EXACT target pool');
  assertGuaranteedRoundTrip(b1,b2,amount,minProfit,feeBuffer+flashPremium);
  if (Date.now()-initialTime > Number(env.MAX_QUOTE_AGE_SECONDS ?? 10)*1000) throw Error('Stale double quote');
  for (const b of [b1,b2]) {
    if (b.transactionVersion !== undefined && String(b.transactionVersion) !== '0') throw Error('Only v0 transactions supported');
    if (b.cleanupInstruction || (b.otherInstructions||[]).length || b.tipInstruction) throw Error('Unexpected cleanup/other/tip instruction');
    const signers=[...(b.setupInstructions||[]),b.swapInstruction].flatMap(x=>(x.accounts||[]).filter(a=>a.isSigner));
    if (signers.some(a=>a.pubkey !==payer.publicKey.toBase58())) throw Error('Unknown transaction signer');
  }
  const keys=new Map();
  for(const b of [b1,b2]) for(const [k,addresses] of Object.entries(b.addressesByLookupTableAddress||{})) {
    if (keys.has(k) && JSON.stringify(keys.get(k))!==JSON.stringify(addresses)) throw Error('ALT mismatch');
    keys.set(k,addresses);
  }
  const alt=[...keys.entries()].map(([k,addresses])=>new AddressLookupTableAccount({
    key:new PublicKey(k),state:{deactivationSlot:BigInt('18446744073709551615'),lastExtendedSlot:0,lastExtendedSlotStartIndex:0,addresses:addresses.map(a=>new PublicKey(a))}}));
  let combined=[...(b1.setupInstructions||[]),b1.swapInstruction,...(b2.setupInstructions||[]),b2.swapInstruction]
    .map(x=>ixFromAPI(x,PublicKey,TransactionInstruction));
  if(kamino){const {borrowIx,repayIx}=kamino.buildInstructions(amount,2);combined=[borrowIx,...combined,repayIx];}
  const latest=await connection.getLatestBlockhash('confirmed');
  const ix=[ComputeBudgetProgram.setComputeUnitLimit({units:1400000}),
       ComputeBudgetProgram.setComputeUnitPrice({microLamports:1000}),...combined];
  const compile=(steps)=>new VersionedTransaction(new TransactionMessage({
    payerKey:payer.publicKey,recentBlockhash:latest.blockhash,instructions:steps,
  }).compileToV0Message(alt));
  const tx=compile(ix);
  if (tx.serialize().length>1232) throw Error('Atomic transaction too large for Solana v0');
  const simulation=await connection.simulateTransaction(tx,{replaceRecentBlockhash:true,sigVerify:false});
  if (simulation.value.err) throw Error('Atomic simulation failed: '+JSON.stringify(simulation.value.err));
  const units=simulation.value.unitsConsumed;
  if (!Number.isFinite(units) || units > 1_166_666) throw Error('Compute budget too high for safe execution');
  const final=compile([ComputeBudgetProgram.setComputeUnitLimit({units:Math.ceil(units*1.2)}),
    ComputeBudgetProgram.setComputeUnitPrice({microLamports:1000}),...combined]);
  if (final.serialize().length>1232) throw Error('Final transaction too large');
  const report={chain:'solana',sizeUsd,flashLoan:flashMode,flashPremiumUSD:Number(flashPremium)/1e6,guaranteedMinUSD:Number(BigInt(b2.otherAmountThreshold)-amount)/1e6,
    simulation:'PASSED',units, pools:[candidate.buy.address,candidate.sell.address],mode};
  if (mode!=='LIVE') return report;
  if (env.LIVE_ACK!=='YES_I_ACCEPT_REAL_MONEY_RISK') throw Error('Explicit live authorization missing');
  if(flashMode&&env.FLASH_LIVE_AUDIT_ACK!=='YES_VERIFIED_BY_INDEPENDENT_AUDIT')throw Error('Independent audit required before Kamino flash LIVE');
  final.sign([payer]);
  const signature=await connection.sendRawTransaction(final.serialize(),{skipPreflight:false,maxRetries:0});
  const confirmed=await connection.confirmTransaction({signature,...latest},'confirmed');
  if (confirmed.value.err) throw Error(`Transaction landed but failed: ${signature}`);
  return {...report,signature,explorer:`https://solscan.io/tx/${signature}`};
}
