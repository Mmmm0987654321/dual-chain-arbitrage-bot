/** V4 live-capable CLI controller. No remote wallet-control HTTP endpoint.
 * Only runs LIVE with three explicit opt-ins and local wallet credentials.
 */
import 'dotenv/config';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {validateCandidate, amountChoices,loadJournal,reserveBudget} from './guard.mjs';
import {runSolanaAtomic} from './solana.mjs';
import {runBnbAtomic,approveBnbExact} from './bnb.mjs';
import {runBnbFlashAtomic} from './flash/aave-bnb.mjs';
const HERE=path.dirname(fileURLToPath(import.meta.url));
const env={...process.env};
const flags=new Set(process.argv.slice(2));
const FLASH=env.FLASH_LOAN_MODE==='ON';
const LIVE=flags.has('--live') && env.EXEC_MODE==='LIVE' && env.LIVE_ACK==='YES_I_ACCEPT_REAL_MONEY_RISK';
const MAX_TRADE=FLASH?Math.min(1000000,Math.max(1,Number(env.FLASH_MAX_USD_PER_TRADE||100))):Math.min(45,Number(env.MAX_USD_PER_TRADE||20));
const DAILY_LIMIT=FLASH?Math.min(1000000,Math.max(1,Number(env.FLASH_MAX_DAILY_USD_NOTIONAL||500))):Math.min(50,Number(env.MAX_DAILY_USD_SPEND||50));
const MIN_NET=Math.max(0.1,Number(env.MIN_NET_USD||0.35));
const INTERVAL=Math.max(20,Number(env.SCAN_POLL_SECONDS||35));
const LOGDIR=path.join(HERE,'local-state');
const KILL=path.join(HERE,'STOP');
const timeout=(ms)=>new Promise(resolve=>setTimeout(resolve,ms));
if (flags.has('--approve-bnb')) {
  if(FLASH)throw Error('Flash loans do NOT require wallet USDT approvals');
  const amount=Number(process.argv[process.argv.indexOf('--approve-bnb')+1]);
  const data=await approveBnbExact(amount,env);
  console.log(JSON.stringify({action:'APPROVAL',...data}));
  process.exit(0);
}
function record(row){
  fs.mkdirSync(LOGDIR,{recursive:true,mode:0o700});
  const safe={...row,timestamp:new Date().toISOString()};
  fs.appendFileSync(path.join(LOGDIR,'events.ndjson'),JSON.stringify(safe)+'\n',{mode:0o600});
  console.log(JSON.stringify(safe));
}
if(flags.has('--status')){
  for(const chain of ['solana','bsc']) {
    const j=loadJournal(path.join(LOGDIR,`${chain}-budget.json`));
    console.log(JSON.stringify({chain,mode:LIVE?'LIVE':'PREVIEW',spentToday:j.day===new Date().toISOString().slice(0,10)?j.spent:0}));
  }
  process.exit(0);
}
if(FLASH&&LIVE&&env.FLASH_LIVE_AUDIT_ACK!=='YES_VERIFIED_BY_INDEPENDENT_AUDIT')throw Error('Independent audit required for flash LIVE');
if(flags.has('--live')&&!LIVE)throw Error('LIVE requires --live, EXEC_MODE=LIVE, LIVE_ACK=YES_I_ACCEPT_REAL_MONEY_RISK');
if(!(MAX_TRADE>0&&DAILY_LIMIT>0&&Number.isFinite(MAX_TRADE)))throw Error('Invalid capital limits');
if(fs.existsSync(KILL))throw Error('STOP file present; remove STOP to enable scanning');
// Local singleton lock prevents running two independent automated instances using same wallet.
fs.mkdirSync(LOGDIR,{recursive:true,mode:0o700});
let fd;
try{fd=fs.openSync(path.join(LOGDIR,'RUNNING.lock'),'wx',0o600);}catch{throw Error('Another runner may be active. Check lock safely before restarting.');}
process.on('exit',()=>{try{fs.closeSync(fd);fs.unlinkSync(path.join(LOGDIR,'RUNNING.lock'));}catch{}});
let cycle=0;
const tried=new Map();
async function getCandidates(){
  const url=String(env.ARB_API_URL||'http://127.0.0.1:8000').replace(/\/$/,'');
  if(!url.startsWith('http://127.0.0.1:') && !url.startsWith('http://localhost:'))
    throw Error('For key safety, only fetch local scanner API (localhost). Use SSH tunnel to remote server.');
  const r=await fetch(`${url}/api/dual/opportunities`,{headers:env.DASHBOARD_TOKEN?{'X-Dashboard-Token':env.DASHBOARD_TOKEN}:{},signal:AbortSignal.timeout(10000)});
  if(!r.ok)throw Error(`Scanner HTTP ${r.status}`);
  return r.json();
}
async function checkOne(chain,c){
  const budgetPath=path.join(LOGDIR,`${chain}-budget.json`);
  const j=loadJournal(budgetPath);const today=new Date().toISOString().slice(0,10);
  const available=DAILY_LIMIT-(j.day===today?j.spent:0);
  const sized=FLASH?[Math.min(MAX_TRADE,available)]:amountChoices(MAX_TRADE,available);
  if(!sized.length)return;
  validateCandidate(c,chain,MAX_TRADE,Number(env.MAX_GAP_PCT||20));
  // Use max one candidate per chain per cycle, re-quote all legs at execution time.
  const suggested=Number(c.best_size_usd || c.optimal_size_usd || c.model_best_size_usd || 10);
  const best=FLASH?(chain==='bsc'?sized[0]:Math.min(sized[0],suggested)):sized.reduce((acc,size)=>Math.abs(size-suggested)<Math.abs(acc-suggested)?size:acc,sized[0]);
  const params={candidate:c,sizeUsd:best,minNetUsd:MIN_NET,slippageBps:Math.min(100,Math.max(10,Number(env.SLIPPAGE_BPS||40))),mode:LIVE?'LIVE':'PREVIEW',env};
  // LIVE balance is reserved *before* network submission. Failed trade still consumes daily budget.
  if(LIVE)reserveBudget(budgetPath,c,best,DAILY_LIMIT);
  const report=await(chain==='solana'?runSolanaAtomic(params):(FLASH?runBnbFlashAtomic(params):runBnbAtomic(params)));
  record({type:LIVE?'TRADE_SUBMITTED_OR_CONFIRMED':'SIMULATION_ONLY',key:c.key,...report});
  tried.set(c.key,Date.now());
}
record({type:'START',mode:LIVE?'LIVE':'PREVIEW',maxTradeUsd:MAX_TRADE,dailyBudgetUsd:DAILY_LIMIT,
  warning:'No execution success guarantee. Separate gas tokens required.'});
while(!fs.existsSync(KILL)){
  cycle++;
  try {
    const data=await getCandidates();
    for(const chain of ['solana','bsc']){
      const sorted=(data[chain]||[]).slice().sort((a,b)=>(b.estimated_net_usd??b.model_net_usd??0)-(a.estimated_net_usd??a.model_net_usd??0));
      let attempted=0;
      for(const c of sorted){
        if(attempted>=2)break;
        if(Date.now()-(tried.get(c.key)||0)<300000)continue;
        try{
          // Fail closed: require explicit scanner validation, no indicative-only execution.
          if(chain==='solana' && c.quote_status!=='QUOTE_BACKED_PAPER')continue;
          if(chain==='bsc' && (!c.security?.passed || (c.risk_flags||[]).length))continue;
          validateCandidate(c,chain,MAX_TRADE,Number(env.MAX_GAP_PCT||20));
          attempted++;
          await checkOne(chain,c);
        }catch(e){record({type:'REJECTED',chain,key:c.key||'?',reason:String(e.message).slice(0,180)});tried.set(c.key,Date.now());}
      }
    }
    record({type:'HEARTBEAT',mode:LIVE?'LIVE':'PREVIEW',cycle,candidates:{solana:(data.solana||[]).length,bsc:(data.bsc||[]).length}});
  }catch(e){record({type:'SCAN_ERROR',reason:String(e.message).slice(0,180)});}
  if(flags.has('--once'))break;
  await timeout(INTERVAL*1000);
}
record({type:'STOP',reason:fs.existsSync(KILL)?'KILL_SWITCH':'ONCE_FINISHED'});
