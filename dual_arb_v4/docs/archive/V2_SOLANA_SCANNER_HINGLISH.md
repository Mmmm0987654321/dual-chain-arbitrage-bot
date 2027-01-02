# Solana Arb Intelligence V2 — Hinglish Guide

Ye **multi-token paper scanner** hai, sirf WIF bot nahi. Ye automatically Jupiter par top-traded/top-trending tokens discover karta hai, DexScreener par multiple pools compare karta hai, aur security checks ke baad research opportunities dikhata hai. **Wallet ka paisa touch nahi karta.**

## Mobile dashboard par kya dikhega?

- **Overview:** Kitne tokens, pools aur candidate gaps mile.
- **Opportunities:** Same mint + same quote asset, buy/sell pools, spread, risk aur $10–$100 ka CPMM model. Model profit actual execution quote nahi hai.
- **Intelligent filters:** Auto discovery ON/OFF, top-traded/trending/organic universe, 0–80 token count, liquidity, market cap, FDV, volume, token age, swap count, authority, concentration, trade amount aur estimated fees.
- **Pool explorer:** Pool ki price, liquidity, volume aur original link.
- **Paper history:** Sirf strict exact-pool V2 quote validation ke baad hypothetical fills, agar API supports routePlan matching.
- **DEX pair comparison:** Current scanned Solana sample mein kis DEX combination par gaps dekhe gaye, not a promise of profit.

## Local run

Python 3.11+ wale computer ya cloud server par ZIP extract karke:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Phone par same Wi-Fi ya secure HTTPS cloud address se dashboard open karo. Python environment nahi hai to ZIP sirf phone browser se automatically run nahi hogi: backend server zaroori hai.

## Free cloud server

Oracle Cloud Always Free VM ya eligible Google Cloud free VM par run kar sakte ho, subject to region, resources, quotas aur account checks. Publicly accessible server par `.env` mein ek strong `DASHBOARD_TOKEN` mandatory hai. Tab browser ke Settings page mein token save karo; kabhi bhi seed phrase use mat karo.

## API limits

Bina Jupiter key ke metadata API 0.5 requests/second tak; free key se aam taur par 1 RPS. V2 Swap `/order` se read-only quotes test ho sakte hain, lekin selected **exact AMM address** verify na ho to bot candidate ko verified nahi bolega. Jupiter key Developer Portal se mil sakti hai: https://developers.jup.ag/

## Risk and "tax"

Solana SPL tokens par classic EVM sell tax jaisi field har token ke liye apply nahi hoti. Token-2022 mein transfer fees/hooks ho sakte hain. Bot unko **unknown** flag karta hai aur quote-backed paper trade block karta hai; kabhi zero tax assume nahi karta. "Verified" label ka matlab absolute safety nahi.

## Actual testing status

Automated local tests run kiye gaye hain. Is environment mein external APIs connect nahi ho sakti, isliye live prices ya real profits verify nahi hue. No transaction sending or live trading code is present.
