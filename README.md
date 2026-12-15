# HUNTER AI 2.0 — Global market research

Paper only. No broker keys, orders, leverage, or real funds. Existing v1 Render setup can deploy this package without a new service or password. The existing repository must contain a file named `hunter-ai-v1.zip` at its root. Replace it with this upgrade archive (same name), then trigger a new deploy on the existing service. Existing build/start commands remain valid. Keep the v1 backup in Git history. On free hosting, redeployment may reset state and idle shutdown interrupts research.

## Research scope
- Ten Kraken USD spot cryptocurrencies, 5/15/60-minute completed bars. Existing capped, long-only paper execution; fees and slippage modeled.
- Broad daily watchlist of stocks, equity and international ETFs, bond ETFs, commodity ETFs, indices, FX, futures reference series and real estate ETFs. Yahoo public chart endpoint is unofficial and may be unavailable, delayed or rate-limited; no guarantee of coverage or permission for redistribution. Use only for personal research where permitted. Non-crypto is research and shadow observations only; no simulated main-account execution until validated asset-specific feeds and execution models are added. Daily closes use prior exchange-local day, adjusted where available, and local currency. Futures reference series are not tradable contracts or roll-aware P&L models.
- 24 deterministic strategy configurations per research lane (not autonomous LLM agents). Trend regime, validation and holdout gates, activity journal and separate forward shadow observations of raw candidate signals including rejected ones. Shadow fills use later completed bars and illustrative costs; not executable quotes or live P&L. No results from synthetic tests are performance evidence.
- Crypto loop defaults to 60 seconds between scans; full duration depends on feed latency. Global sweep defaults to six hours between completed sweeps, three concurrent requests in small batches; stops early on widespread feed failure. Displayed coverage and diagnostics show successful vs target symbols. Not an exhaustive global securities universe, and excludes individual options, bonds, OTC and prediction markets. No streaming order book in this release.

## Deployment
Existing Render build: `python -m zipfile -e hunter-ai-v1.zip . && cd hunter-ai && python -m unittest -v`
Existing start: `cd hunter-ai && python hunter.py`
Existing HOST, PORT, DATA_DIR and HUNTER_PASSWORD continue to apply. Change the temporary password via Render environment settings before ongoing use. No secrets in this archive. Existing state is loaded when available, but free hosting has ephemeral storage.

Tests: `python -m unittest -v`. External feed access needs deployment verification. Do not interpret the historical holdout as forward-tested profitability; multiple testing and repeated selection can overfit.
