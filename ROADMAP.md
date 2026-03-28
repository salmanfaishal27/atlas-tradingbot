# ROADMAP

## Next priorities
- Add richer market-quality gating on top of session filter: volatility regime + spread percentile + news proximity.
- Persist per-trade `risk_r` and entry context so expectancy and drawdown analysis stop relying on thin PnL-only journal data.
- Separate strategy-specific session rules so scalps can be stricter than intraday continuation setups.
- Backtest session-gated behavior on a larger local journal before loosening any filter.
