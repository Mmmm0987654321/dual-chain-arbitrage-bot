## Latest V5 source (flash-loan preview)

[Download complete updated V5 ZIP](./Dual_Chain_Arb_V5_Flash_Loan_Source_Unverified.zip) — includes both Solana Kamino and BNB Aave flash-loan prototypes, conservative loan sizing and tests. **Not audited, deployed, or verified on mainnet.** The V4 ZIP below is an archive.

# Dual Chain Arbitrage Bot — V4

**Standalone Solana + BNB Chain spot DEX arbitrage research project.** This repository is separate and is not merged into HyperTrade, Original4, or any other project.

## Complete source package

[Download the complete V4 source ZIP](./Dual_Chain_Arb_V4_Execution_Source_Unverified.zip)

The ZIP contains **54 files**: Python scanner and API, mobile dashboard, market/risk/quote logic, Python tests, Node.js execution runner and guards, Solana and BNB adapters, BNB Solidity prototype, offline demo, deployment samples, configuration examples, setup guides, security notes, and architecture/release documentation.

## Project scope

- Same-chain spot DEX-to-DEX research on Solana and BNB Chain.
- Multi-token discovery and pool comparison; not limited to one token or ticker.
- Exact token mint/contract and quote-asset matching. Symbols alone are never treated as token identity.
- Liquidity, volume, pool-age, spread, trade-size, tax, token-risk and price-impact filters where provider data is available.
- Separate planning budgets: **$50 Solana + $50 BNB Chain**. These are configuration assumptions, not a recommendation to fund wallets.
- Net-return calculator accounts for modeled DEX fees, tax, network costs, slippage and price impact.
- Mobile-friendly dashboard, watchlists, paper/research ledger, execution guards and offline synthetic demo.
- Solana Jupiter transaction-building prototype and BNB V2-compatible router Solidity/JavaScript prototype.

## Verification

- Python unit tests: **40 passed**.
- JavaScript execution-guard tests: **11 passed**.
- Python compilation and Node.js syntax checks: passed.
- ZIP integrity: passed; 54 regular files.

These are local tests only. They do not prove live market connectivity, executable arbitrage, contract safety, or profit.

## Important live-trading status

**This is an experimental, unverified execution prototype — not production-ready.**

- No real mainnet trade, wallet approval, or realized profit has been verified.
- The BNB Solidity source has not been compiled, independently audited, or deployed.
- Solana and BNB execution paths have not passed end-to-end testnet/mainnet validation.
- The included offline demo uses synthetic values only.
- Do not deposit funds, enable live mode, or approve token allowances before independent review, testnet validation, and a contract audit.

## Quick start

Extract the ZIP, then:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open `http://127.0.0.1:8000` locally. For the Node.js offline demo and execution-guard tests, see `execution/README.md` if present, or `execution/package.json`.

## Security

- Never commit real `.env` files, private keys, seed phrases, wallet backups, or RPC credentials.
- Use dedicated low-balance test wallets only.
- Do not approve unlimited allowances.
- Keep execution in preview/simulation mode until all independent reviews and chain-specific tests pass.

This software is for engineering and research. It is not investment advice and does not promise profit. Automated crypto trading can result in total loss of funds.


## Flash-loan branchless integration (research update)
The unpacked source in `dual_arb_v4/` is now the editable project. The root V4 ZIP is the historical release snapshot (NOT the updated source). Source changes to `main` are intentionally not deployed to any wallet or blockchain.
- Enable `FLASH_LOAN_MODE=ON` for two-chain flash-loan PREVIEW. Default remains PREVIEW.
- BNB: `dual_arb_v4/execution/contracts/AaveV3FlashArb.sol` plus `flash/aave-bnb.mjs`. Requires a separately **audited and deployed** receiver, verified pool/aToken/router/token allowlist and pre-trade simulation.
- Solana: `flash/kamino.mjs` composes Kamino reserve borrow and repay around the existing Jupiter swap instructions, inside one v0 transaction, with fee and liquidity checks.
- No mainnet trade or real profit is verified. No paid deployment or approvals were performed. Live mode requires independent security audit and explicit local opt-ins.
- Read `dual_arb_v4/docs/FLASH_LOAN_SETUP.md` before any testing.
