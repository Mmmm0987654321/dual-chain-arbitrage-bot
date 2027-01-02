/** Aave V3 flash arbitrage: pool-verified routing, dynamic premium, conservative sizing.
 * Require an independently audited/deployed AaveV3FlashArb.sol for LIVE.
 */
import {loanSizeCandidates,premiumUnits,validateRoundTrip,pickMaxNet} from './optimizer.mjs';
import {freshBscSafety,verifyV2Pools} from '../bnb.mjs';
const USDT='0x55d398326f99059ff775485246999027b3197955';
const WBNB='0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c';
export async function runBnbFlashAtomic({candidate,sizeUsd,minNetUsd,slippageBps,mode,env}) {
  const v=await import('viem'),{bsc}=await import('viem/chains'),{privateKeyToAccount}=await import('viem/accounts');
  const {parseAbi,getAddress,parseUnits,formatUnits,http,createPublicClient,createWalletClient}=v;
  for(const key of ['BNB_RPC_URL','BNB_PRIVATE_KEY','BNB_FLASH_ARB_CONTRACT','AAVE_BNB_POOL',
    'AAVE_BNB_USDT_ATOKEN','BNB_ROUTER_A','BNB_ROUTER_B'])
    if(!env[key])throw Error('Missing flash setting: '+key);
  const acc=privateKeyToAccount(env.BNB_PRIVATE_KEY);
  const client=createPublicClient({chain:bsc,transport:http(env.BNB_RPC_URL,{timeout:12000})});
  if(await client.getChainId()!==56)throw Error('Wrong BNB Chain ID');
  const arb=getAddress(env.BNB_FLASH_ARB_CONTRACT),pool=getAddress(env.AAVE_BNB_POOL);
  const aToken=getAddress(env.AAVE_BNB_USDT_ATOKEN),base=getAddress(env.BNB_USDT_TOKEN||USDT);
  const ra=getAddress(env.BNB_ROUTER_A),rb=getAddress(env.BNB_ROUTER_B),token=getAddress(candidate.mint);
  if(base.toLowerCase()!==USDT.toLowerCase())throw Error('Base must be BNB USDT');
  if(!(await client.getCode({address:arb})))throw Error('Flash contract not deployed');
  const arbAbi=parseAbi([
    'function owner() view returns (address)','function pool() view returns (address)',
    'function baseToken() view returns (address)','function routerA() view returns (address)',
    'function routerB() view returns (address)','function maxBorrowUnits() view returns (uint256)',
    'function allowedTokens(address) view returns (bool)',
    'function begin(address token,address buyRouter,address sellRouter,uint256 amount,uint256 minTokenOut,uint256 minBaseOut,uint256 minProfit,uint256 maxPremiumBps,uint256 deadline)'
  ]);
  const poolAbi=parseAbi(['function FLASHLOAN_PREMIUM_TOTAL() view returns (uint128)']);
  const ercAbi=parseAbi(['function balanceOf(address) view returns (uint256)','function decimals() view returns (uint8)']);
  const routerAbi=parseAbi(['function factory() view returns (address)',
    'function getAmountsOut(uint256 amountIn,address[] path) view returns (uint256[] amounts)']);
  const factoryAbi=parseAbi(['function getPair(address tokenA,address tokenB) view returns (address)']);
  const config=await Promise.all(['owner','pool','baseToken','routerA','routerB','maxBorrowUnits']
    .map(functionName=>client.readContract({address:arb,abi:arbAbi,functionName})));
  for(const [i,want] of [acc.address,pool,base,ra,rb].entries())
    if(String(config[i]).toLowerCase()!==want.toLowerCase())throw Error('Contract mismatch '+i);
  if(!(await client.readContract({address:arb,abi:arbAbi,functionName:'allowedTokens',args:[token]})))
    throw Error('Token is not allowlisted on contract');
  await freshBscSafety(token);
  verifyV2Pools(candidate.buy.address,candidate.sell.address,ra,rb);
  async function routerFor(pairAddress) {
    for(const router of [ra,rb]) {
      const factory=await client.readContract({address:router,abi:routerAbi,functionName:'factory'});
      const pair=await client.readContract({address:factory,abi:factoryAbi,functionName:'getPair',args:[base,token]});
      if(pair.toLowerCase()===pairAddress.toLowerCase())return router;
    }
    throw Error('Selected pool not supported by pinned V2 routers');
  }
  const buyRouter=await routerFor(candidate.buy.address),sellRouter=await routerFor(candidate.sell.address);
  if(buyRouter===sellRouter)throw Error('Must trade on different routers');
  const [p,liq,decimals]=await Promise.all([
    client.readContract({address:pool,abi:poolAbi,functionName:'FLASHLOAN_PREMIUM_TOTAL'}),
    client.readContract({address:base,abi:ercAbi,functionName:'balanceOf',args:[aToken]}),
    client.readContract({address:base,abi:ercAbi,functionName:'decimals'})
  ]);
  if(Number(decimals)!==18)throw Error('Base decimals mismatch');
  const bps=Number(p),feeCap=Number(env.AAVE_MAX_FLASH_FEE_BPS??10);
  if(!Number.isSafeInteger(bps)||bps<0||!Number.isSafeInteger(feeCap)||feeCap<0||feeCap>100||bps>feeCap)
    throw Error('Flash premium exceeds maximum');
  if(!Number.isFinite(sizeUsd)||sizeUsd<=0||sizeUsd>1000000)throw Error('Loan limit unsafe');
  const cap=parseUnits(sizeUsd.toFixed(2),18);
  const sizes=loanSizeCandidates(cap<config[5]?cap:config[5],liq,18);
  const gasUnits=BigInt(env.FLASH_BNB_MAX_GAS_UNITS||1200000);
  if(gasUnits<100000n||gasUnits>3000000n)throw Error('Invalid gas allowance');
  const gasPrice=await client.getGasPrice();
  const pQuote=await client.readContract({address:ra,abi:routerAbi,functionName:'getAmountsOut',
    args:[10n**18n,[getAddress(WBNB),base]]});
  const gasUSD=(Number(gasUnits*gasPrice)/1e18)*Number(formatUnits(pQuote.at(-1),18))*1.25;
  const gasCap=Number(env.MAX_GAS_USD??0.35);
  if(!Number.isFinite(gasUSD)||!Number.isFinite(gasCap)||gasCap<=0||gasUSD>gasCap)
    throw Error('Gas estimate above allowed budget');
  if(!Number.isInteger(slippageBps)||slippageBps<1||slippageBps>100)throw Error('Bad slippage');
  if(!Number.isFinite(minNetUsd)||minNetUsd<=0)throw Error('Minimum net profit must be positive');
  const gasBuffer=parseUnits(gasUSD.toFixed(6),18),minNet=parseUnits(minNetUsd.toFixed(6),18);
  const estimates=[];
  for(const amount of sizes) {
    try {
      const b=await client.readContract({address:buyRouter,abi:routerAbi,
        functionName:'getAmountsOut',args:[amount,[base,token]]});
      const minToken=b.at(-1)*BigInt(10000-slippageBps)/10000n;
      if(minToken<=0n)continue;
      const s=await client.readContract({address:sellRouter,abi:routerAbi,
        functionName:'getAmountsOut',args:[minToken,[token,base]]});
      const minBase=s.at(-1)*BigInt(10000-slippageBps)/10000n;
      const premium=premiumUnits(amount,bps);
      const check=validateRoundTrip({amount,buyMinTokens:minToken,sellInputTokens:minToken,
        sellMinBase:minBase,premium,gasBuffer,minProfit:minNet});
      estimates.push({amount,netUnits:check.guaranteedNetUnits,minToken,minBase,premium});
    } catch { /* fail closed for this size */ }
  }
  const best=pickMaxNet(estimates);
  const deadline=BigInt(Math.floor(Date.now()/1000)+40);
  const args=[token,buyRouter,sellRouter,best.amount,best.minToken,best.minBase,
    minNet+gasBuffer,BigInt(feeCap),deadline];
  const {request}=await client.simulateContract({account:acc,address:arb,abi:arbAbi,functionName:'begin',args});
  const gas=await client.estimateContractGas({account:acc.address,address:arb,abi:arbAbi,functionName:'begin',args});
  if(gas>gasUnits)throw Error('Gas estimate above configured maximum');
  if(await client.getBalance({address:acc.address})<gasUnits*gasPrice*2n)
    throw Error('Gas wallet balance insufficient');
  const report={chain:'bsc',provider:'AaveV3',sizeUsd:Number(formatUnits(best.amount,18)),
    premiumBps:bps,premiumUsd:Number(formatUnits(best.premium,18)),
    conservativeNetUsd:Number(formatUnits(best.netUnits,18)),gasBudgetUSD:gasUSD,
    simulation:'PASSED',mode,buyRouter,sellRouter};
  if(mode!=='LIVE')return report;
  if(env.FLASH_LIVE_AUDIT_ACK!=='YES_VERIFIED_BY_INDEPENDENT_AUDIT'||
     env.LIVE_ACK!=='YES_I_ACCEPT_REAL_MONEY_RISK')throw Error('Independent audit and live consent required');
  const wallet=createWalletClient({account:acc,chain:bsc,transport:http(env.BNB_RPC_URL,{timeout:12000})});
  const hash=await wallet.writeContract({...request,gas:gasUnits});
  const receipt=await client.waitForTransactionReceipt({hash,confirmations:1,timeout:90000});
  if(receipt.status!=='success')throw Error('Failed atomic transaction '+hash);
  return {...report,hash};
}
