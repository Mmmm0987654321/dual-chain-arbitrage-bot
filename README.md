# Dual Chain Arbitrage Bot — V4

**Standalone Solana + BNB Chain spot DEX arbitrage research project.**

This repository is kept separate and is not merged into any other project.

## Complete source package

Download the complete source archive from this repository:

- [Dual_Chain_Arb_V4_Execution_Source_Unverified.zip](./Dual_Chain_Arb_V4_Execution_Source_Unverified.zip)

The ZIP preserves the original project folder structure and contains **51 project files**, including the Python scanner/dashboard, tests, Node.js execution prototypes, BNB Solidity contract source, demo, configuration examples, and Hinglish setup guides.

## Project scope

- Same-chain spot DEX-to-DEX comparison on Solana and BNB Chain.
- Exact token mint/contract and quote-asset matching; ticker symbols alone are not treated as identity.
- Multi-token discovery, pool liquidity and volume filters, token risk checks, and price-impact-aware sizing.
- Separate planning budgets: $50 Solana and $50 BNB Chain.
- Mobile-friendly dashboard, calculator, scanner, paper-trading/research components, and execution journal.
- Solana Jupiter transaction-building prototype and BNB V2-router Solidity/JavaScript prototype.

## Important release status

**This is an experimental, unverified execution prototype — not production-ready.**

- No live mainnet trade has been executed or verified.
- No realized profit is claimed.
- BNB Solidity source has not been compiled, independently audited, or deployed.
- Solana and BNB execution paths have not passed end-to-end testnet/mainnet validation.
- The included offline demo uses synthetic values only.
- Local automated tests and syntax checks are not a security audit.

Do not deposit funds, enable live mode, or approve token allowances until the code has been independently reviewed and all chain-specific testnet simulations pass.

## Quick start

See `START_HERE_V4_HINGLISH.md` inside the ZIP for the setup guide. The Python scanner/dashboard and Node.js execution prototype have separate setup requirements.

## Security

- Never commit private keys, seed phrases, wallet backups, real `.env` files, or RPC credentials.
- Use dedicated low-balance test wallets only during testing.
- Do not approve unlimited allowances.
- Keep execution in preview/simulation mode until independent review is complete.

## Contents

The ZIP includes 51 files under `dual_arb_v4/`, including:

- `arb/` — scanner, market intelligence, quote handling, BNB data, storage, API.
- `web/` — mobile-friendly dashboard assets.
- `tests/` — Python test suite.
- `execution/` — runner, guard checks, Solana and BNB adapters, Solidity contract, demo, JS tests.
- `deploy/` — service template.
- `README.md`, `START_HERE_*.md`, `.env.example`, Docker and launch configuration.

