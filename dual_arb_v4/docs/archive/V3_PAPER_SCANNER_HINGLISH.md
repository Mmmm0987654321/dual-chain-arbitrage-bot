# Dual-Chain Spot Arbitrage Intelligence V3 — Hinglish Setup

**Status: Working code for a read-only scanner + paper research. Live swap execution NOT IMPLEMENTED, NOT TESTED, and NOT ENABLED.** Do not share wallet seed phrases or private keys with this software.

## Exactly kya bana hai

- **Solana budget $50**: Jupiter Tokens V2 se multi-token discovery; DEX Screener pools; optional Jupiter Swap V2 read-only route checks. WIF tak limited nahi. $5, $10, $15, $20, $30, $40, $45 theoretical trade sizing.
- **BNB Chain budget $50**: GeckoTerminal BSC trending pools se candidate discovery + manual contract watchlist; DEX Screener se same contract / same quote-token pool comparison; GoPlus BSC token-security and buy/sell-tax review. $5-$45 model sizing.
- **BNB optional reserve checks**: BSC_RPC_URL lagane par UniV2-style pool ke exact on-chain token0/token1/decimals/reserves check karta hai, phir 2-leg reserve model calculate karta hai. V3/CLMM/Infinity type pools aur custom fee tokens ka executable output verify nahi hota.
- **Mobile dashboard**: Dark mode, separate Solana/BNB tabs, indicative price gaps, DEX route comparisons, liquidity, risk flags, BNB filters, calculator, scan/pause, status/errors.
- **No CEX / futures / perpetuals / cross-chain bridges.** Har candidate ke buy aur sell pools same chain par hain. Solana par mint address aur BNB par BEP20 contract address independently match hona zaroori hai.

## Kahan chalana hai (phone se dashboard)

1. Kisi Ubuntu cloud VM par ZIP extract karo. Oracle Always Free ho sakta hai, lekin capacity aur free-eligibility guarantee nahi hai.
2. Python 3.11+ install karo. Terminal mein project folder open karke:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

3. Browser mein `http://127.0.0.1:8000` kholkar V3 dashboard dekho. Detailed Solana legacy dashboard `/solana` par rahega.
4. **Public network par bina HTTPS aur strong DASHBOARD_TOKEN ke deploy MAT karo.** By default HOST=127.0.0.1 hai; public address par serve karne se pehle reverse proxy, HTTPS aur firewall configure karo. Real wallet connect mat karo.
5. `JUPITER_API_KEY=` mein free Jupiter key optional hai; bina key Solana discovery keyless rate limits par chalegi, exact-pool quote validation disabled rahegi.
6. `BSC_RPC_URL=` optional read-only BSC RPC hai. Empty rahega to BNB calculations **CPMM hypothetical** rahengi.

## Live automation ka kya status hai?

**Solana aur BNB dono par real buy/sell transactions abhi disabled hain.** Iska reason: 2-swap atomic execution, wallet signing, contract security review, transaction simulation, protection against MEV/front-running, live fee/routing and reliable fills ka setup is build mein verified nahi hai. `LIVE_TRADING=true` jaisa koi option intentionally nahi diya gaya; flag badalne se bhi trade nahi hota. Arbitrage profit ki guarantee nahi hai.

## Price/tax risk samjho

- **DEX Screener `priceUsd` display price hai**, $45 swap ka guaranteed fill nahi. Bot same token + quote contract match karta hai, but token symbol match alone par trade nahi karta.
- **Low liquidity**: Default BNB min pool liquidity $1,500. Model ko min pool liquidity ke 3% se zyada size allow nahi karta.
- **Token tax**: GoPlus `buy_tax`, `sell_tax` fractions (0.02 = 2%) hain. Unknown ya >2% wali values scanner flag karta hai; honeypot/suspicious owner powers bhi flag karta hai. Ye detection 100% accurate nahi hai. Independent on-chain simulation aur sellability test ki zaroorat hogi.
- **Solana**: Token-2022 transfer fees/hooks unknown hon to scanner unhe trusted mark nahi karta.
- **Fees**: BNB CPMM models default 0.30% per leg plus $0.12 network buffer (example values only). DEX fee tier, current gas price aur token tax actual swap par vary kar sakte hain. BSC V2 reserve model bhi swap-size estimate hai, execution guarantee nahi.
- **Transaction costs**: On-chain failed transactions par bhi gas/priority fees lag sakti hain. $50 mein capital ka portion reserve rakhna useful hai.
- **India tax**: On-chain token buy/sell tax (contract fee) alag hai; Indian VDA tax/TDS accounting alag, aur simplified bot profit model mein INCLUDED NAHI HAI. Applicable tax rules independently check karna.
- **No all-chain top-profit claim**: Aaj ka highest profitable token/chains bina live executable quotes aur monitoring ke confirm nahi kiya ja sakta.

## Automated tests

```bash
pip install -r requirements-dev.txt
pytest -q
node --check web/dual.js
```

V3 local tests cover token contract equality, same-quote matching, honeypot/tax filters, trade-size caps, fee impact, BSC V2 reserve parsing, and existing Solana functions. **Local passing tests do not mean live API connectivity or execution was verified.**

## Related official docs

- https://developers.jup.ag/docs/swap/order-and-execute
- https://developers.jup.ag/docs/tokens/token-information
- https://docs.dexscreener.com/api/reference
- https://api.geckoterminal.com/docs/index.html
- https://docs.gopluslabs.io/reference/response-details
- https://docs.pancakeswap.finance/trade/pancakeswap-exchange/fees-and-routes
