'use strict';
const $=id=>document.getElementById(id);
let chain='solana';let payload={};let isPaused=false;
const clean=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=(v,n=2)=>v==null||!Number.isFinite(Number(v))?'—':'$'+Number(v).toLocaleString('en-US',{maximumFractionDigits:n,minimumFractionDigits:n});
const pct=v=>v==null?'—':Number(v).toFixed(3)+'%';
const date=v=>v?new Date(v).toLocaleString():'—';
const short=s=>String(s||'').slice(0,8)+'…'+String(s||'').slice(-5);
const key=()=>sessionStorage.getItem('arb-dual-access')||'';
async function api(path,method='GET',body){const res=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json',...(key()?{'X-Dashboard-Token':key()}:{})},...(body?{body:JSON.stringify(body)}:{})});const json=await res.json().catch(()=>({}));if(!res.ok)throw new Error(json.detail||'HTTP '+res.status);return json;}
function badge(text,cls=''){return `<span class="${cls}">${clean(text)}</span>`;}
function showLog(text){const el=$('health');el.textContent=(new Date().toLocaleTimeString())+' '+text+'\n'+(el.textContent||'').slice(0,2000);}
function render(){const st=payload.status?.[chain];if(!st)return;const data=payload.opps?.[chain]||[];isPaused=!!st.paused;
 $('scan-status').textContent=st.paused?'Paused':'Active';$('scan-status').style.color=st.paused?'#f7b66e':'#5ad5b8';$('pause').textContent=st.paused?'Resume':'Pause';
 $('last-scan').textContent=date(st.last_scan_at);$('pools-count').textContent=Number(st.pools_seen??st.pools??st.pool_count??0).toLocaleString();
 $('opps-count').textContent=data.length.toLocaleString();$('chain-title').textContent=chain==='bsc'?'BNB Chain spot DEX markets':'Solana spot DEX markets';
 $('data-label').textContent=chain==='bsc'?'Same EVM contract + exact quote token':'Same Solana mint + exact quote mint';
 $('rows').innerHTML=data.slice(0,65).map(c=>{const buy=c.buy||{},sell=c.sell||{},min=Math.min(buy.liquidity_usd||0,sell.liquidity_usd||0);
 const model=chain==='bsc'?c.best_size_usd:(c.optimal_size_usd??c.model_best_size_usd);
 const net=chain==='bsc'?c.estimated_net_usd:(c.estimated_net_usd??c.model_net_usd);
 const status=chain==='bsc'?c.quote_status:c.status;
 const flags=c.risk_flags||[];
 return `<tr><td><b>${clean(c.symbol||c.token_symbol)}</b><small class="mono" title="${clean(c.mint)}">${clean(short(c.mint))}</small></td>
 <td>${clean(buy.dex)}<small>${money(buy.price_usd,7)}</small></td><td>${clean(sell.dex)}<small>${money(sell.price_usd,7)}</small></td>
 <td><strong>${pct(c.gap_pct??c.spread_pct)}</strong></td><td>${money(min,0)}</td><td>${model==null?'No model':`${money(model,0)} / ${money(net,4)}`}<small>${clean(status||'UNVERIFIED')}</small></td>
 <td>${flags.length?badge(flags.slice(0,3).join(', '),'warn'):'No scanner flags'}<small>${clean(flags.length>3?`+${flags.length-3} more`:'')}</small></td></tr>`;}).join('')||'<tr><td colspan="7">No matching same-token DEX prices from latest scan. Check server logs and API availability.</td></tr>';
 const route=payload.routes?.[chain]||[];
 $('dex-stats').innerHTML=route.slice(0,16).map(x=>`<tr><td>${clean(x.dex_pair||x.pair)}</td><td>${Number(x.seen??x.count??0)}</td><td>${pct(x.max_indicative_spread_pct??x.max_gap_pct)}</td></tr>`).join('')||'<tr><td colspan="3">No route comparisons yet.</td></tr>';
 const b=payload.status?.bnb||{};
 $('security-box').textContent=chain==='bsc'?`GoPlus checks for candidates. Read-only BSC RPC: ${b.has_bsc_rpc?'Configured (reserve modelling enabled)':'Not configured (CPMM hypothetical only)'}. Unknown or unsafe tokens are blocked from trusted classification.`:'Jupiter token metadata checks. Non-standard token programs, missing mint security or unknown profiles stay flagged. No real trades are submitted.';
 if(st.last_error)showLog(chain+': '+st.last_error);
}
async function refresh(){try{const [status,opps,routes,execution]=await Promise.all([api('dual/status'),api('dual/opportunities'),api('dual/dex-stats'),api('dual/execution-status')]);payload={status,opps,routes,execution};render();$('exec-status').textContent=`${execution.runner} • ${execution.message}`;$('exec-events').textContent=(execution.last_events||[]).slice(-8).map(e=>`${e.timestamp||''} | ${e.type||''} | ${e.chain||''} | ${e.reason||e.explorer||''}`).join('\n') || 'No transactions recorded.';$('health').textContent=`Solana last scan: ${status.solana.last_scan_at||'none'}\nBNB last scan: ${status.bnb.last_scan_at||'none'}\nSolana error: ${status.solana.last_error||'none'}\nBNB error: ${status.bnb.last_error||'none'}\nLive execution: ${status.live_execution}\n${status.reason}`;}catch(e){showLog('Connection: '+e.message);}}
document.querySelectorAll('[data-chain]').forEach(btn=>btn.addEventListener('click',()=>{chain=btn.dataset.chain;document.querySelectorAll('[data-chain]').forEach(b=>b.classList.toggle('active',b===btn));render();}));
$('scan-now').addEventListener('click',async()=>{try{const r=await api(`dual/control/${chain}/scan`,'POST');showLog(chain+' '+r.status);setTimeout(refresh,1500);}catch(e){showLog(e.message)}});
$('pause').addEventListener('click',async()=>{try{await api(`dual/control/${chain}/${isPaused?'resume':'pause'}`,'POST');await refresh()}catch(e){showLog(e.message)}});
$('save-key').addEventListener('click',()=>{const k=$('access-key').value.trim();if(k)sessionStorage.setItem('arb-dual-access',k);else sessionStorage.removeItem('arb-dual-access');$('access-key').value='';refresh()});
$('calc').addEventListener('submit',async e=>{e.preventDefault();const vals={};for(const [k,v] of new FormData(e.target))vals[k]=v;const query=new URLSearchParams({chain,...vals});try{const r=await api('dual/calculator?'+query.toString());const x=r.result;$('calc-result').className='result '+(x.net_usd>0?'good':'bad');$('calc-result').textContent=`Status: ${x.status} • Spend: ${money(x.size_usd)} • Return: ${money(x.received_usd,4)} • Net P/L: ${money(x.net_usd,4)} • ROI: ${pct(x.roi_pct)}. This is a model, not an executable quote.`;}catch(e){$('calc-result').textContent=e.message;}});
$('bsc-filters').addEventListener('submit',async e=>{e.preventDefault();const raw=Object.fromEntries(new FormData(e.target));try{const r=await api('dual/bsc/filters','POST',{min_liq_usd:Number(raw.min_liq_usd),min_volume_usd:Number(raw.min_volume_usd),min_gap_pct:Number(raw.min_gap_pct),max_token_tax:Number(raw.max_token_tax_pct)/100,max_pool_fraction:Number(raw.max_pool_fraction_pct)/100});showLog('BNB risk filters saved. Next scan uses them.');await api('dual/control/bsc/scan','POST');}catch(e){showLog(e.message)}});
$('bsc-watch').addEventListener('submit',async e=>{e.preventDefault();try{const address=$('bsc-address').value.trim();const out=await api('dual/bsc/watch','POST',{address});$('bsc-address').value='';showLog('BNB watch added: '+out.address+' — requires security review.');}catch(e){showLog(e.message)}});
refresh();setInterval(refresh,12000);
