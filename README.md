# 🩺 Trading Autopsy — Behavioral Bias Detector for Zerodha Kite CLI

> **"Spotify Wrapped for your trading psychology."**  
> Analyze *why* your equity curve looks the way it does — built locally on Zerodha's open-source [`kite-cli`](https://github.com/zerodha/kite-cli) in **strict read-only mode**.

![Read-Only](https://img.shields.io/badge/mode-strict%20read--only-10b981)
![Local-First](https://img.shields.io/badge/privacy-100%25%20local-06b6d4)
![Python](https://img.shields.io/badge/python-3.10%2B-8b5cf6)
[![Live Demo](https://img.shields.io/badge/demo-live%20on%20GitHub%20Pages-f59e0b)](https://sachingouda.github.io/trading-autopsy/)

👉 **[Try the Live Interactive Demo →](https://sachingouda.github.io/trading-autopsy/)** *(uses synthetic NSE personas — no login required)*

## What It Detects

Instead of predicting stock prices, **Trading Autopsy** runs a behavioral post-mortem on your fills paired with OHLCV candles:

1. **Real Equity Curve vs. Disciplined Counterfactual** — Plots your actual cumulative P&L alongside what your curve *would* have looked like if you skipped Revenge & FOMO trades ("The Behavioral Tax").
2. **Disposition Effect ("Sold Too Early?")** — Compares winner vs. loser holding durations and measures `+1h`, `+1d`, and `+5d` post-exit price drift to estimate money left on the table.
3. **Revenge Trading Detector** — Flags rapid re-entries (`≤ 15 min`) after a red trade, especially upsized (`≥ 1.25×`) or same-symbol tilt trades.
4. **FOMO Entry Chaser** — Uses historical candles around entry timestamps to detect buys in the top 20% of a `≥ 1.6×` volume-spike bar.
5. **Session Giveback ("Clock Watch")** — Breaks down P&L and win rate across IST market windows (`09:15–10:15`, `10:15–12:00`, `12:00–14:00`, `14:00–15:30`).
6. **Wrapped Story Mode** — Interactive 6-slide summary deck with your Trading Archetype and 5-axis Behavioral DNA Radar.

## Three Input Modes

- **🎭 Demo Personas (Zero Account Needed):** Explore 4 deterministic synthetic NSE personas (*The Tilt Sprinter*, *The Breakout Chaser*, *The Nervous Profit-Taker*, *The Calm Operator*).
- **📄 Zerodha Console Tradebook CSV + Kite Candles:** Upload your multi-month Console CSV locally and optionally enrich entries/exits with live `kite --json historical candles`.
- **⚡ Live Kite CLI (Today's Session):** Pulls today's trades via `kite --json orders trades` and enriches them with historical candles locally.

## Quick Start

```powershell
cd trading-autopsy
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

Open `http://127.0.0.1:8000` in your browser.

### Static Demo (GitHub Pages)

```powershell
python export_static_demo.py
```

Builds a self-contained `docs/` folder with precomputed synthetic personas (no backend or Kite account required) ready for GitHub Pages.

## Security, Privacy & Regulatory Disclaimer

> **Not Investment Advice (SEBI Disclaimer):** Trading Autopsy is a free, open-source **retrospective behavioral analytics & trade-journaling tool** built for educational and personal self-review purposes only. The author is **not** a SEBI-registered Investment Adviser (IA) or Research Analyst (RA). This tool **does not** provide buy/sell recommendations, stock tips, price targets, algorithmic trading signals, or automated order execution—it solely analyzes a user's own historical execution patterns.

- **Strictly read-only:** Only invokes read-only `kite --json` commands (`doctor`, `orders trades`, `portfolio holdings`, `market resolve`, and `historical candles`). Never places, modifies, or cancels orders, never passes `--confirm`, and never reads `config.json`.
- **100% local & private:** Uploaded CSV tradebooks and live Kite CLI queries stay strictly on `localhost` and are never transmitted to or stored on any external server.
- **No market data redistribution:** The public repository and static demo use **100% synthetic/simulated data** only.
