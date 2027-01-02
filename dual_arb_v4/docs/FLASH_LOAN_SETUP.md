# V5 Flash-loan integration — implementation and limits
Both chains are same-chain USDC/USDT DEX-to-DEX only. Not cross-chain, CEX or perpetual futures.
Default EXEC_MODE=PREVIEW. A flash loan is atomic: borrow, buy, sell, repay; a failed
transaction can still cost gas. This source has not passed mainnet end-to-end tests, an
independent contract audit, or Solana SDK integration tests. Do not fund wallets or enable LIVE.

## Pricing
- BNB Aave V3: read FLASHLOAN_PREMIUM_TOTAL from configured Pool every run.
  Read available USDT liquidity on the verified aToken. Only exact pinned V2 factory pairs.
  Sample 7 amounts, conservative minToken/minBase and gas buffer, select highest worst-case
  net profit; prefer less principal on ties. eth_call simulates whole flash callback.
- Solana Kamino: get reserve fee from flashLoanFeeSf (scaled 2^60), liquidity from reserve,
  exact Jupiter AMM route on both legs; repay in the same transaction after swaps.
  A conservative fee buffer and min USDC profit guard are required.
- On-chain token amounts use bigint; price impact is covered by fresh executable router/Jupiter
  quotes rather than subtracting a second invented DEX-fee percentage.
- No model can promise profit or prevent all MEV, price changes, or bugs. The strict profit
  check is a floor on swap proceeds, not a guarantee of net profit after failed transaction gas.

## Required config
FLASH_LOAN_MODE=ON
EXEC_MODE=PREVIEW
FLASH_MAX_USD_PER_TRADE=100
FLASH_MAX_DAILY_USD_NOTIONAL=500
SOLANA_KAMINO_MARKET= # verified market address, USDC reserve required
KAMINO_MAX_FLASH_FEE_BPS=10
AAVE_BNB_POOL= # verified canonical deployment
AAVE_BNB_USDT_ATOKEN= # independently verify this belongs to Pool USDT reserve
AAVE_MAX_FLASH_FEE_BPS=10
BNB_FLASH_ARB_CONTRACT= # independently audited and deployed receiver (not supplied)
FLASH_BNB_MAX_GAS_UNITS=1200000
FLASH_LIVE_AUDIT_ACK= # never set without independently completed audit

Existing wallet/RPC/Jupiter/routers/MAX_GAS_USD/SLIPPAGE_BPS settings remain required.
BNB contract constructor: Pool, BNB USDT, V2 router A, V2 router B, max USDT units.
Owner must explicitly allowlist each risk-reviewed token; no wallet USDT approve needed
for a flash loan. Contract is not deployed, solc compilation has not been run.
Solana SDK dependencies must be installed on the host; test-only mocks do not validate
real route composition or feature availability. Free-tier RPC may be insufficient.

## Mandatory validation before LIVE
1. Verify Aave on-chain Pool/aToken/router addresses and actual chain/network.
2. Compile, audit, test and deploy BNB contract. Test malicious ERC20/reentrancy/revert
   and partial pool liquidity. Audit all approvals and call graph.
3. Verify Kamino SDK, fee fixed-point scale and reserve structure on chain; simulate
   atomic v0 instructions on Solana and ensure address lookup tables and signer roles work.
4. Test profitability calculations at every sampled size with live quotes and recorded
   transaction receipts. Model AMM price impact, MEV, and priority fees.
5. Do not start LIVE before two complete independent chain-specific integration tests.

Sources: https://docs.kamino.com/build/borrow/multiply/flash-loans
https://aave.com/docs/aave-v3/guides/flash-loans
