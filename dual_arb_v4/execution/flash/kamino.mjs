/** Kamino SDK: fresh reserve fee/liquidity, same-transaction borrow/repay instructions.
 * Uses docs.kamino.com/build/borrow/multiply/flash-loans (SDK 14.x).
 * Always simulate full final transaction; never silently omit a flash instruction.
 */
import {ceilDiv} from './optimizer.mjs';
const USDC='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v';
const DENOM=1n<<60n;
export function kaminoFeeUnits(amount,feeSf) {
  const fee=BigInt(feeSf);
  if(typeof amount!=='bigint'||amount<=0n||fee<0n||fee>DENOM)throw Error('Invalid reserve fee');
  return ceilDiv(amount*fee,DENOM);
}
export async function loadKaminoContext({env,payer,secretBytes,PublicKey,TransactionInstruction}) {
  if(!env.SOLANA_RPC_URL||!env.SOLANA_KAMINO_MARKET)throw Error('Kamino market not configured');
  const kit=await import('@solana/kit');
  const sdk=await import('@kamino-finance/klend-sdk');
  const Decimal=(await import('decimal.js')).default;
  const rpc=kit.createSolanaRpc(env.SOLANA_RPC_URL);
  const market=await sdk.KaminoMarket.load(rpc,kit.address(env.SOLANA_KAMINO_MARKET),await sdk.getMedianSlotDurationInMsFromLastEpochs());
  if(!market)throw Error('Kamino market absent');
  const reserve=market.getExistingFloatRateReserveByMint(kit.address(USDC));
  if(!reserve?.state?.config?.fees)throw Error('USDC reserve missing');
  const raw=BigInt(reserve.state.config.fees.flashLoanFeeSf.toString());
  const maxBps=Number(env.KAMINO_MAX_FLASH_FEE_BPS??10);
  if(!Number.isSafeInteger(maxBps)||maxBps<0||maxBps>100||raw<0n||raw>DENOM||
     raw*10000n>BigInt(maxBps)*DENOM)throw Error('Reserve fee invalid or above cap');
  const liquidity=BigInt(reserve.state.liquidity?.availableAmount?.toString()??'-1');
  if(liquidity<=0n)throw Error('Kamino liquidity unknown');
  const signer=await kit.createKeyPairSignerFromBytes(Uint8Array.from(secretBytes));
  if(signer.address!==payer.publicKey.toBase58())throw Error('Wallet signer mismatch');
  const ata=await sdk.getAssociatedTokenAddress(kit.address(USDC),signer.address,reserve.getLiquidityTokenProgram());
  const auth=await market.getLendingMarketAuthority();
  const toLegacy=ix=>{
    if(!ix?.programAddress||!Array.isArray(ix.accounts))throw Error('Unexpected Kamino instruction');
    return new TransactionInstruction({
      programId:new PublicKey(ix.programAddress),
      keys:ix.accounts.map(a=>{
        const role=Number(a.role);
        if(![0,1,2,3].includes(role))throw Error('Unknown SDK role');
        return {pubkey:new PublicKey(a.address),isWritable:(role&1)!==0,isSigner:(role&2)!==0};
      }),
      data:Buffer.from(ix.data??[]),
    });
  };
  function buildInstructions(amount,borrowIxIndex=2) {
    if(borrowIxIndex!==2||typeof amount!=='bigint'||amount<=0n||amount>liquidity*80n/100n)
      throw Error('Invalid borrow size or instruction index');
    const {flashBorrowIx,flashRepayIx}=sdk.getFlashLoanInstructions({
      borrowIxIndex,userTransferAuthority:signer,lendingMarketAuthority:auth,
      lendingMarketAddress:market.getAddress(),reserve,amountLamports:new Decimal(amount.toString()),
      destinationAta:ata,referrerAccount:kit.none(),referrerTokenState:kit.none(),programId:sdk.PROGRAM_ID
    });
    return {borrowIx:toLegacy(flashBorrowIx),repayIx:toLegacy(flashRepayIx)};
  }
  return {liquidity,feeSf:raw,feeUnits:amount=>kaminoFeeUnits(amount,raw),buildInstructions};
}
