/** BNB mainnet atomic two V2-router swaps; NO cross-chain, no futures.
 * Requires an independently audited & deployed AtomicV2Arb contract and one-time
 * exact USDT allowance from a dedicated hot wallet. Not production audited.
 */
const DEFAULT_USDT='0x55d398326f99059ff775485246999027b3197955';
const CONTRACT_ABI=[
  {type:'function',name:'baseToken',stateMutability:'view',inputs:[],outputs:[{type:'address'}]},
  {type:'function',name:'routerA',stateMutability:'view',inputs:[],outputs:[{type:'address'}]},
  {type:'function',name:'routerB',stateMutability:'view',inputs:[],outputs:[{type:'address'}]},
  {type:'function',name:'runAtomic',stateMutability:'nonpayable',inputs:[
    {type:'address',name:'token'},{type:'address',name:'buyRouter'},{type:'address',name:'sellRouter'},
    {type:'uint256',name:'amountIn'},{type:'uint256',name:'minTokenOut'},
    {type:'uint256',name:'minBaseOut'},{type:'uint256',name:'minProfit'},
    {type:'uint256',name:'deadline'}],outputs:[{type:'uint256',name:'profit'}]},
];
const ROUTER_ABI=[
  {type:'function',name:'factory',stateMutability:'view',inputs:[],outputs:[{type:'address'}]},
  {type:'function',name:'getAmountsOut',stateMutability:'view',inputs:[{type:'uint256'},{type:'address[]'}],outputs:[{type:'uint256[]'}]},
];
const FACTORY_ABI=[{type:'function',name:'getPair',stateMutability:'view',inputs:[{type:'address'},{type:'address'}],outputs:[{type:'address'}]}];
const ERC20_ABI=[
  {type:'function',name:'allowance',stateMutability:'view',inputs:[{type:'address'},{type:'address'}],outputs:[{type:'uint256'}]},
  {type:'function',name:'balanceOf',stateMutability:'view',inputs:[{type:'address'}],outputs:[{type:'uint256'}]},
  {type:'function',name:'decimals',stateMutability:'view',inputs:[],outputs:[{type:'uint8'}]},
  {type:'function',name:'approve',stateMutability:'nonpayable',inputs:[{type:'address'},{type:'uint256'}],outputs:[{type:'bool'}]},
];

export async function freshBscSafety(mint) {
  const r=await fetch(`https://api.gopluslabs.io/api/v1/token_security/56?contract_addresses=${mint}`,{signal:AbortSignal.timeout(12000)});
  if(!r.ok) throw Error(`GoPlus unavailable: ${r.status}`);
  const x=(await r.json()).result?.[mint.toLowerCase()];
  if(!x) throw Error('GoPlus has no security result');
  const no=['is_honeypot','cannot_buy','cannot_sell_all','is_blacklisted','hidden_owner','owner_change_balance','trading_cooldown','slippage_modifiable','transfer_pausable','anti_whale_modifiable'];
  if (['is_honeypot','cannot_sell_all'].some(k=>x[k]!=='0') ||
      no.some(k=>x[k]==='1') || x.is_open_source !== '1' ||
      Number(x.buy_tax)!==0 || Number(x.sell_tax)!==0 || x.buy_tax==null || x.sell_tax==null)
    throw Error('GoPlus security/tax flags unsafe or unknown');
  return true;
}
export function verifyV2Pools(buy,sell,addressA,addressB) {
  if(!buy || !sell || buy.toLowerCase()===sell.toLowerCase())throw Error('Invalid/same pools');
  if(addressA.toLowerCase()===addressB.toLowerCase())throw Error('Same router configured twice');
  return true;
}
export async function runBnbAtomic({candidate,sizeUsd,minNetUsd,slippageBps,mode,env}) {
  const viem=await import('viem'), {bsc}=await import('viem/chains'),{privateKeyToAccount}=await import('viem/accounts');
  const {createPublicClient,createWalletClient,http,getAddress,parseUnits,formatUnits}=viem;
  if(!env.BNB_RPC_URL||!env.BNB_PRIVATE_KEY||!env.BNB_ARB_CONTRACT||!env.BNB_ROUTER_A||!env.BNB_ROUTER_B)
    throw Error('BNB wallet/RPC/contract/router settings incomplete');
  const acc=privateKeyToAccount(env.BNB_PRIVATE_KEY);
  const publicClient=createPublicClient({chain:bsc,transport:http(env.BNB_RPC_URL,{timeout:12000})});
  const walletClient=createWalletClient({account:acc,chain:bsc,transport:http(env.BNB_RPC_URL,{timeout:12000})});
  if(await publicClient.getChainId()!==56) throw Error('BNB chain ID does not equal 56');
  const arb=getAddress(env.BNB_ARB_CONTRACT),usdt=getAddress(env.BNB_USDT_TOKEN||DEFAULT_USDT);
  const firstRouter=getAddress(env.BNB_ROUTER_A),secondRouter=getAddress(env.BNB_ROUTER_B);
  verifyV2Pools(candidate.buy.address,candidate.sell.address,firstRouter,secondRouter);
  const [baseOnchain,ca,cb]=await Promise.all(['baseToken','routerA','routerB'].map(functionName=>
    publicClient.readContract({address:arb,abi:CONTRACT_ABI,functionName})));
  if(baseOnchain.toLowerCase()!==usdt.toLowerCase()|| ca.toLowerCase()!==firstRouter.toLowerCase()||cb.toLowerCase()!==secondRouter.toLowerCase())
    throw Error('Contract deployment configuration mismatch');
  // Find router for each exact pair address by resolving the V2 factory. Reject V3/CLMM pools.
  async function findRouter(targetPair) {
    for(const router of [firstRouter,secondRouter]) {
      const factory=await publicClient.readContract({address:router,abi:ROUTER_ABI,functionName:'factory'});
      const pair=await publicClient.readContract({address:factory,abi:FACTORY_ABI,functionName:'getPair',args:[usdt,getAddress(candidate.mint)]});
      if(pair.toLowerCase()===targetPair.toLowerCase()) return router;
    }
    throw Error('Target pool is NOT a recognized V2 factory pair');
  }
  const buyRouter=await findRouter(candidate.buy.address), sellRouter=await findRouter(candidate.sell.address);
  if(buyRouter===sellRouter) throw Error('Two legs cannot use same router');
  await freshBscSafety(candidate.mint);
  const decimals=Number(await publicClient.readContract({address:usdt,abi:ERC20_ABI,functionName:'decimals'}));
  if(decimals!==18) throw Error('BNB USDT decimals not confirmed as 18');
  const spend=parseUnits(String(sizeUsd),decimals);
  const walletBase=await publicClient.readContract({address:usdt,abi:ERC20_ABI,functionName:'balanceOf',args:[acc.address]});
  if(walletBase < spend+parseUnits('2',decimals)) throw Error('USDT balance too low; reserve $2 stablecoin');
  const allowance=await publicClient.readContract({address:usdt,abi:ERC20_ABI,functionName:'allowance',args:[acc.address,arb]});
  if(allowance < spend) throw Error('USDT not approved to arb contract: manual exact allowance required');
  const buyQuote=await publicClient.readContract({address:buyRouter,abi:ROUTER_ABI,functionName:'getAmountsOut',args:[spend,[usdt,getAddress(candidate.mint)]]});
  const minToken=buyQuote.at(-1)*BigInt(10000-slippageBps)/10000n;
  const sellQuote=await publicClient.readContract({address:sellRouter,abi:ROUTER_ABI,functionName:'getAmountsOut',args:[minToken,[getAddress(candidate.mint),usdt]]});
  const minBase=sellQuote.at(-1)*BigInt(10000-slippageBps)/10000n;
  const feeBudgetUsd=Number(env.MAX_GAS_USD ?? 0.35);
  const minimumProfit=parseUnits(String(minNetUsd+feeBudgetUsd),decimals);
  if(minBase<spend+minimumProfit) throw Error('Not profitable after conservative minOut + gas buffer');
  const deadline=BigInt(Math.floor(Date.now()/1000)+45);
  const args=[getAddress(candidate.mint),buyRouter,sellRouter,spend,minToken,minBase,minimumProfit,deadline];
  const [gasPrice,gasLimit]=await Promise.all([
    publicClient.getGasPrice(),publicClient.estimateContractGas({account:acc.address,address:arb,abi:CONTRACT_ABI,functionName:'runAtomic',args})
  ]);
  // Conservative gas estimate assumes a max gas spend in USDT; query spot onchain WBNB->USDT.
  const wbnb=getAddress(env.BNB_WBNB_TOKEN||'0xbb4CdB9CBd36B01bD1cBaEBF2De08d9173bc095c');
  const bnbQuote=await publicClient.readContract({address:firstRouter,abi:ROUTER_ABI,functionName:'getAmountsOut',args:[10n**18n,[wbnb,usdt]]});
  const bnbPriceUSD=Number(formatUnits(bnbQuote.at(-1),decimals));
  const gasUsd=Number(gasLimit*gasPrice)/1e18*bnbPriceUSD;
  if(gasUsd*1.5 > feeBudgetUsd) throw Error(`Gas budget exceeded: estimated $${gasUsd.toFixed(4)}`);
  if(await publicClient.getBalance({address:acc.address}) < gasLimit*gasPrice*2n)
    throw Error('Not enough BNB reserved for gas');
  const report={chain:'bsc',sizeUsd,estimatedMinGrossUSD:Number(formatUnits(minBase-spend,decimals)),
    gasEstimatedUSD:gasUsd,simulation:'PASSED',buyPool:candidate.buy.address,sellPool:candidate.sell.address,
    mode,routerBuy:buyRouter,routerSell:sellRouter};
  if(mode!=='LIVE') return report;
  if(env.LIVE_ACK!=='YES_I_ACCEPT_REAL_MONEY_RISK')throw Error('Explicit live authorization missing');
  const hash=await walletClient.writeContract({address:arb,abi:CONTRACT_ABI,functionName:'runAtomic',args,
    gas:gasLimit*120n/100n});
  const receipt=await publicClient.waitForTransactionReceipt({hash,confirmations:1,timeout:60000});
  if(receipt.status!=='success')throw Error(`Transaction reverted: ${hash}`);
  return {...report,hash,explorer:`https://bscscan.com/tx/${hash}`};
}
export async function approveBnbExact(amountUsd,env){
  const viem=await import('viem'),{bsc}=await import('viem/chains'),{privateKeyToAccount}=await import('viem/accounts');
  if(env.LIVE_ACK!=='YES_I_ACCEPT_REAL_MONEY_RISK')throw Error('Missing explicit approval authorization');
  if(!env.BNB_PRIVATE_KEY||!env.BNB_RPC_URL||!env.BNB_ARB_CONTRACT)throw Error('BNB config missing');
  if(!(amountUsd>0&&amountUsd<=45))throw Error('Approval only permits $0–$45');
  const acc=privateKeyToAccount(env.BNB_PRIVATE_KEY);
  const c=viem.createPublicClient({chain:bsc,transport:viem.http(env.BNB_RPC_URL)}),
      w=viem.createWalletClient({chain:bsc,account:acc,transport:viem.http(env.BNB_RPC_URL)});
  if(await c.getChainId()!==56)throw Error('Wrong chain');
  const usdt=viem.getAddress(env.BNB_USDT_TOKEN||DEFAULT_USDT), contract=viem.getAddress(env.BNB_ARB_CONTRACT);
  const hash=await w.writeContract({address:usdt,abi:ERC20_ABI,functionName:'approve',args:[contract,viem.parseUnits(String(amountUsd),18)]});
  const receipt=await c.waitForTransactionReceipt({hash});
  if(receipt.status!=='success')throw Error('Approval reverted: '+hash);
  return {hash,approvedUSD:amountUsd};
}
