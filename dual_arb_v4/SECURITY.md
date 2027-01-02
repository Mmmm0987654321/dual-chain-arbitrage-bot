# Security Policy and Safe-Use Notes

## Current security status

This project is **not independently audited** and is **not production-ready**. Passing local unit tests does not establish contract safety, correct provider behavior, or profitable execution.

## Do not expose secrets

- Never commit `.env` files, private keys, seed phrases, wallet JSON files, RPC credentials, or backups.
- `.env.example` files contain variable names/placeholders only.
- Never paste wallet secrets into ChatGPT, GitHub issues, the dashboard, logs, or screenshots.
- Use dedicated low-balance wallets for testnet-only validation.

## Execution safeguards

- Keep `EXEC_MODE=PREVIEW` until all reviews and tests are complete.
- Do not use the BNB Solidity prototype with real funds before compilation, independent audit, testnet testing, and verified router/factory configuration.
- Do not enable unlimited token approvals.
- Reject unknown token taxes, transfer hooks, fee-on-transfer behavior, suspicious authorities, and unsupported pool types.
- Re-check quotes, pool identity, minimum outputs, deadlines, gas, liquidity, and slippage immediately before any transaction.
- Use the stop/kill switch if data or execution behavior is unexpected.

## Reporting

Do not publish wallet secrets or private exploit details in a public issue. For a suspected vulnerability, stop using the affected code and report a minimal reproducible description without credentials or funds.
