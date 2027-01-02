# Dual-Chain Arb V4 — Hinglish Guide

**Current truth:** V3 paper scanner + V4 atomic execution *source code* and offline demo are provided. This is **not deployed, not audited, not mainnet-tested**. $50 Solana and $50 BNB chain are separate. Wallet keys are NOT stored in web dashboard and no transactions are sent without an explicit CLI opt-in.

## What is genuinely implemented?

1. Solana/BNB same-chain spot DEX discovery and filters (Python scanner).
2. Solana atomic two-leg USDC->token->USDC transaction builder using Jupiter `/swap/v2/build`; both swap instructions compiled in one v0 transaction. Exact pool IDs, SPL token security flags, guaranteed minimum output, compute limits, size, and simulation required. Some routes cannot fit in one transaction and will be **rejected**.
3. BNB Chain V2-to-V2 atomic Solidity smart contract (two whitelisted router addresses) and JS execution adapter. EVM estimate, pair-factory matching, token tax screening, on-chain gas estimate, and profit guard. CLMM/V3 pools are **not supported** by this execution contract.
4. Separate automatic CLI runner, $45 max trade, $50 daily turnover per chain, $0.35 min gain, 5-minute cooldown, local journal, STOP kill switch and 3-part LIVE enable gate.
5. Mobile dashboard read-only execution log plus offline synthetic demo.

## Show the demo on Android (NO real money)

Open `execution/demo/preview.html` in a browser. Change the prices, liquidity, and fees. The live scanner runs through the Python backend, not this offline HTML.

## Run scanning/dashboard on Ubuntu (Oracle free VM is not guaranteed)

```bash
cd dual_arb_v4
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set JUPITER_API_KEY and, for access from outside localhost, strong DASHBOARD_TOKEN
python run.py
# On the same server: http://127.0.0.1:8000
```

**Never expose 8000 directly to the internet.** For phone access use SSH tunnel or authenticated HTTPS proxy. `.env` must not be shared.

## Execution module setup (preview/simulation only initially)

```bash
cd execution
npm install
cp .env.example .env
# Configure BNB_RPC_URL, BNB_PRIVATE_KEY, BNB_ARB_CONTRACT, both
# verified V2 routers, SOLANA_RPC_URL, SOLANA_SECRET_KEY_BASE58, JUPITER_API_KEY
npm run demo              # synthetic offline demo, needs no keys
npm test                  # static safety-guard tests
node runner.mjs --once    # attempts simulation, no transactions sent
```

The execution runner reads candidates from Python at localhost and applies more checks. If no wallets/RPC configured, **simulation is unavailable** and it logs REJECTED, not success. For Solana, the route must be exactly 1 pool, v0, standard SPL token, both swap instructions must fit and RPC simulation pass. BNB requires a manually deployed and independently audited AtomicV2Arb contract, allowance and BNB gas.

### BNB contract is NOT compiled, audited or deployed in this package

- `execution/contracts/AtomicV2Arb.sol` source is intended for Solidity ^0.8.24, but was NOT compiled or verified in this environment.
- The constructor takes BNB USDT address and two independently verified, V2-compatible router addresses.
- Use testnet and independently review the router/factory pairing; don't assume BNB V3 pools are compatible.
- Approve only a fixed dollar amount on a dedicated low-balance wallet. No unlimited approvals.
- If a token has transfer tax, blacklist, pause, arbitrary balance modification or missing security metadata, bot must block it.

### LIVE mode (ONLY after independent audit/testnet/mainnet simulation)

Real transactions require **all** of: `.env` `EXEC_MODE=LIVE`, `.env` `LIVE_ACK=YES_I_ACCEPT_REAL_MONEY_RISK`, and the `--live` CLI switch:

```bash
# VERY HIGH RISK: do not run on unreviewed code!
node runner.mjs --live
```

`node runner.mjs --approve-bnb 20` explicitly approves a one-time $20 USDT allowance **and sends a real approval transaction** when fully configured. This is not needed for preview or demo. Never paste a seed phrase/private key into ChatGPT or the dashboard. Use dedicated hot wallets with no other assets.

`touch execution/STOP` stops additional scans after the current cycle. Journal keeps a conservative daily-spend count; failures may consume budget. Kill switch does not undo a submitted transaction.

## Significant limitations

- No real on-chain transaction, approval, wallet signing, mainnet execution, testnet contract deployment or live profitable route has been tested in this build environment. No claim of guaranteed earnings.
- npm packages could not be installed here due unavailable registry access; JavaScript syntax + pure-function guards passed, but web3 integration is **not end-to-end tested**.
- The Solana Jupiter route must match the exact requested AMM key (one-hop). Combined setup instructions can conflict; simulation rejects them. Jupiter compute/time limits can reject 2-leg transactions.
- BNB implementation covers two V2 routers only; cross-DEX V3/CLMM/fee-on-transfer and all cross-chain bridging are not supported.
- Free RPC/API throttling and full block times mean sub-second execution cannot be promised. Price-gap screening is not executable quote and scanner prices alone are not trade signals.
- Not a substitute for a professional smart-contract security audit. Don't fund the bot before independent review and full testnet testing.
