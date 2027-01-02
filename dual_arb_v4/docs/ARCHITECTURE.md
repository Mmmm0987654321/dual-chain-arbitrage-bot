# Architecture Overview

## Components

1. **Python scanner (`arb/`)** — market discovery, candidate normalization, pool/token identity checks, risk filters, quote/model calculations, persistence, and HTTP API.
2. **Web dashboard (`web/`)** — mobile-friendly monitoring UI, scanner controls, pair comparisons, risk details, and calculator.
3. **Execution adapter (`execution/`)** — separate Node.js process that reads scanner candidates from localhost, revalidates them, applies limits, and builds/simulates chain-specific transactions.
4. **Solidity prototype (`execution/contracts/AtomicV2Arb.sol`)** — BNB Chain two-router V2-compatible atomic swap prototype.
5. **Offline demo (`execution/demo/`)** — synthetic example to inspect the dashboard and calculator without a wallet or network transaction.
6. **Tests (`tests/`, `execution/tests/`)** — Python scanner/model tests and JavaScript execution-guard tests.

## Trade flow (intended)

1. Discover candidate spot pools on one chain.
2. Confirm the exact same token mint/contract and exact same quote-asset mint/contract on both pools.
3. Reject stale, low-liquidity, unsupported, taxed, or suspicious tokens.
4. Obtain fresh buy and sell quotes and calculate minimum outputs, network cost, DEX fees, tax, slippage, and price impact.
5. Enforce per-chain budget, per-trade cap, daily limits, cooldown, and minimum net-return threshold.
6. Build one atomic same-chain transaction where supported; simulate it immediately before any optional submission.
7. Record the outcome and stop on any mismatch or failed check.

## Important distinctions

- A displayed price spread is not an executable arbitrage opportunity.
- Sequential quote responses do not guarantee that both legs can execute atomically.
- Solana transaction size/compute limits can prevent a two-leg transaction from fitting.
- The included BNB contract supports only whitelisted V2-compatible routers and is not audited.
- No bridge or cross-chain arbitrage is part of this project.
