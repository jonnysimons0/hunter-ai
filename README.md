# HUNTER AI v1.0 — paper research desk

A standalone Python 3.11+ web application that reads public Kraken spot market data. No exchange credentials, brokerage integration, deposits, or real order execution. No packages or paid AI API required. The ML agent is a regularized logistic model, not an LLM or swarm of independent GPT agents.

## Run locally (Mac, Windows, Linux)
1. Install Python 3.11 or newer and unzip this folder.
2. In a terminal opened inside `hunter-ai`, run `python hunter.py` (use `python3` if necessary).
3. Open http://127.0.0.1:8080. First scan takes time; data errors appear in the dashboard. Stop with Ctrl+C. Paper state is saved in `data/state.json`.

## Cloud hosting for iPhone access (Render example)
1. Create a private GitHub repository and upload the contents of this folder (include `Dockerfile`). Do not upload a state file or password.
2. In Render, create a Web Service from that repository, select Docker, and use an always-on paid instance. Set health check path `/health`. Use one instance only.
3. Set environment variable `HUNTER_PASSWORD` to a unique random password of at least 16 characters. Do not put it in source code. Set `DATA_DIR=/data` and attach a persistent disk mounted at `/data` to retain trades on restart. Ensure the process can write there. Render's HTTPS endpoint terminates TLS; do not expose this HTTP server directly over the public internet.
4. Deploy. Open the assigned HTTPS URL in Safari, log in as `hunter` with your password, and optionally use Share > Add to Home Screen. Never share the URL credentials. Hosting is not included, and pricing is subject to the provider. Free services can sleep and aren't appropriate for continuous operation.

Docs: https://render.com/docs/docker ; https://render.com/docs/disks ; https://docs.kraken.com/api/docs/rest-api/get-ohlc-data ; https://support.kraken.com/hc/en-us/articles/360000919986-public-endpoint-examples-you-can-try-them-directly-in-a-web-browser

## Design and defaults
- BTC, ETH, XRP, SOL against USD; 5, 15, and 60 minute closed candles, 12 lanes, 12 strategy variants each (144 candidate-lane tests per full scan).
- Momentum, mean reversion, breakout/volume and logistic classifier variants. First half trains the classifier; next quarter selects a candidate; final quarter tests the selected candidate. Trades in each historical segment do not overlap. All label/fill windows remain inside the relevant segment. The final quarter must show positive average net return, at least 8 trades and drawdown under 8%; selection quarter also needs positive mean and 8 trades. This is a rolling historical screen, NOT an independent forward test or a guarantee. Multiple-testing and selection bias remain.
- Historical fills use next-bar open, hold four bars, and apply costs. Live paper fills use observed public bid/ask quotes, fees and modeled slippage, then exit at first available quote after four intervals. Historical vs live fill timing can differ. No intrabar stop loss, shorting, leverage, or automated real execution. Max two simultaneous positions, one per asset, 10% of marked account equity per position, starting balance $10,000. No new entry on stale bars or spread above 0.3%. Feed outages can delay exits. Quotes are indicative, not guaranteed fills or order-book capacity. No portfolio-level kill switch is included in v1.
- Default fees 40 bps per side and slippage 10 bps per side. Historical spread allowance another 5 bps per side. These are assumptions, not verified personal exchange fees. Set `FEE_BPS`, `SLIPPAGE_BPS`, `SPREAD_BPS`, `POLL_SECONDS` (default 60, minimum 30) to configure. Scans are sequential, not high-frequency; interval between scan starts includes processing time. State history is capped at 2,000 observations; trades are retained. The ML score is uncalibrated.
- Live requests require internet access. Data availability, latency and exchange terms apply. This is for private personal research, not data redistribution. A Kraken candle request supplies at most about 720 rows, limiting historical evidence, particularly on five-minute intervals. No whale tracking or cross-venue arbitrage in v1.

## Testing
Run `python -m unittest -v` for offline synthetic tests of the historical fill logic, segment boundaries, model, paper accounting and dashboard/auth endpoints. Synthetic tests validate code behavior, not strategy profitability. Keep the application running with paper capital and compare the forward journal against a simple benchmark before considering any financial decisions. Do not treat a favorable short sample as proof of edge.
