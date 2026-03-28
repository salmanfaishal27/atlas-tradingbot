# Atlas XAUUSD MT5 Dashboard

Local-first FastAPI dashboard for guarded XAUUSD MT5 trading with explicit DEMO/REAL mode selection.

## What it does
- MT5 path discovery + handshake snapshot
- Background runtime daemon (`ATLAS_RUNTIME_LOOP_SECONDS`, default 2s) so scan/trailing/runtime refresh no longer depend on page requests
- Guarded supervised execution flow
- Explicit DEMO/REAL operator mode with session-level Start Bot authorization for REAL auto-trading
- Live signal engine for 4 strategies with explainable 0-100 confidence audit + multi-factor gating
- Market regime guard to keep breakout/trend/liquidity strategies out of sideways chop and only allow range-fade when the tape actually looks mean-reverting
- Honest/manual high-impact news guard with blackout windows, manual block override, and auditable reasons on every blocked signal/plan
- Honest single-indicator handling: review-only, explicitly blocked from broker execution until a true per-indicator execution model exists
- Local performance analytics from saved trade/signal history
- Local persistence only (`data/dashboard_state.json` is ignored by git)

## Strategy coverage
- Live evaluators: `BREAKOUT_RETEST_ADX`, `VWAP_PULLBACK_TREND`, `LIQUIDITY_SWEEP_SCALP`, `RANGE_FADE_VWAP`
- Default enabled: all except `RANGE_FADE_VWAP`
- Safety: DEMO/REAL mode stays explicit, Start Bot is the session-level authorization, and MT5/risk guards still gate every execution attempt

## Run
```bash
pip install -r requirements.txt
uvicorn app:app --reload
```

## Environment
Copy `.env.example` to `.env` if needed. Keep real credentials, broker login, local MT5 paths, and journal data out of git.

## Guardrails added
- `risk_profile.market_regime_guard`: ON by default. Directional strategies now need a directional regime score; range-fade needs a true ranging regime.
- `risk_profile.regime_min_trend_score`: default `0.58` to bias toward cleaner expansion, not marginal chop.
- `risk_profile.news_guard`: ON by default.
- `risk_profile.news_blackout_minutes_before` / `news_blackout_minutes_after`: default `20/20` minutes.
- `risk_profile.news_manual_block_until`: optional manual freeze for known event risk.
- `risk_profile.news_events`: manual/configurable high-impact event list (`title`, `starts_at`, `impact`, `currency`, `enabled`, `note`).

Important: there is still no native live economic-calendar feed in this codebase. News blocking is therefore honest/manual-configurable, not a fake real-time integration.

## GitHub / privacy notes
The repo is prepared to exclude:
- local dashboard state and journal files in `data/`
- local memory/note folders such as `memory/`, `notes/`, and `scratch/`
- OpenClaw local runtime files
- `.env` and key material

Before pushing, review any manually-added local notes outside those ignored folders for personal/account-identifying content.
