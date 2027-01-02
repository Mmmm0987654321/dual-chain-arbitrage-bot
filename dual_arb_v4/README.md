# Dual Chain Arbitrage Bot

**Solana + BNB Chain · Spot DEX-to-DEX · Multi-token scanner · Paper trading + unverified execution source**

> **Important status:** This repository contains a research scanner, a paper-trading dashboard, execution-source prototypes, and an offline demo. It is **not production-ready**. No live mainnet trade, wallet approval, or profitable route has been verified by this project build. Do not deposit funds or enable live mode before independent code review, testnet validation, contract audit, and end-to-end transaction simulation.

## Project scope

This project is designed for same-chain spot DEX arbitrage research:

- Solana: compare pools for the same SPL mint and same quote mint.
- BNB Chain: compare pools for the same BEP-20 contract and same quote-token contract.
- No CEX, futures, perpetuals, or cross-chain bridge arbitrage.
- Separate planning budgets: **$50 Solana + $50 BNB Chain**. These are configuration assumptions, not a recommendation to fund wallets.

## Main features

### Market discovery and filters

- Multi-token candidate discovery; not restricted to WIF or a fixed token.
- DEX/pool discovery and pair comparison.
- Exact token address and quote-asset address matching; symbols are never treated as identity.
- Pool liquidity, volume, swap count, pool age, spread, and trade-size filters.
- Market-cap, FDV, organic-score, holder concentration, and token metadata signals where the provider supplies them.
- Solana mint/freeze authority and token-program checks.
- BNB Chain token-security checks, including reported buy/sell tax, honeypot and owner-risk signals.
- Unknown or unsupported token behavior should fail closed rather than be marked safe.

### Cost and profit calculator

- Trade-size comparisons and liquidity-aware sizing.
- Estimated DEX fees, token buy/sell tax, gas/network costs, slippage and price impact.
- Gross spread is kept separate from estimated net return.
- Displayed pool prices are not guaranteed swap execution prices.
- Paper ledger and CSV export; hypothetical estimates are not realized profit.

### Dashboard and operations

- Phone-friendly dark dashboard.
- Separate Solana and BNB Chain views and budget controls.
- Watchlists, scanner controls, risk flags, pair rankings, calculator, and execution journal.
- Local kill switch and conservative trade/budget guards in the execution runner.
- Docker and systemd examples are provided for the scanner.

## Execution source included (V4 prototype)

- **Solana:** Jupiter Swap V2 build-based two-leg transaction composition. Requires exact route/pool validation, supported token program, minimum-output checks, and successful RPC simulation. Some routes will be rejected if they cannot fit or validate as one atomic transaction.
- **BNB Chain:** Solidity prototype for two whitelisted V2-compatible routers, plus a JavaScript adapter. It does not support V3/CLMM routers, fee-on-transfer tokens, rebasing tokens, or arbitrary token behavior.
- Explicit live-mode gates exist in the runner. Keep `EXEC_MODE=PREVIEW`; do not set live flags for ordinary testing.

See [`START_HERE_V4_HINGLISH.md`](START_HERE_V4_HINGLISH.md) for setup and limitations, and [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the system layout.

## Verification performed in this build

- Python unit tests: **40 passed**.
- Node guard tests: **11 passed**.
- Python source compilation: passed.
- Node JavaScript syntax checks: passed.
- Offline demo and guard tests are local checks only.

## Not verified / not production-ready

- No live market API connectivity or live opportunity was verified in this build environment.
- No real wallet signing, approval, mainnet transaction, or profitable execution was performed.
- The BNB Solidity contract has **not** been compiled, independently audited, or deployed.
- The JavaScript web3 integrations and both chain execution paths have **not** passed end-to-end testnet/mainnet validation.
- API quotas, stale quotes, transaction ordering, MEV, failed-transaction gas, token restrictions, and liquidity changes can erase an apparent spread.
- Free API/RPC tiers cannot guarantee sub-second scanning or execution.

## Run the scanner/dashboard

Requirements: Python 3.11+.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Configure provider keys only if needed. Do not add wallet secrets here.
python run.py
```

Open `http://127.0.0.1:8000` locally. Do not expose the dashboard directly to the public internet. Use HTTPS, authentication, firewall restrictions, and a strong `DASHBOARD_TOKEN` for remote access.

## Run the offline execution demo and local checks

Requirements: Node.js 20+.

```bash
cd execution
npm install
npm run demo
npm test
npm run check
```

The offline demo uses synthetic sample values. It does not connect to a wallet or execute a trade.

## Security

- Never commit `.env`, private keys, seed phrases, RPC credentials, or wallet backups.
- Use dedicated empty test wallets for testnet experiments.
- Do not approve unlimited token allowances.
- Do not fund this prototype until the contract and transaction paths are independently reviewed and tested.
- Read [`SECURITY.md`](SECURITY.md) before enabling any transaction-signing workflow.

## Disclaimer

This is experimental software for engineering and research. It is not investment advice, not a promise of profit, and not a substitute for professional smart-contract/security review. Crypto assets and automated trading can result in total loss of funds.
