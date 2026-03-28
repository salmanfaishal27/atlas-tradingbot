# ROADMAP

## Next priorities
- Backtest the new confidence-gated signal set on a larger local journal before loosening any threshold or factor weight.
- Add richer market-quality gating on top of session filter: volatility regime + spread percentile + news proximity.
- Persist per-trade `risk_r` and entry context so expectancy and drawdown analysis stop relying on thin PnL-only journal data.
- Separate strategy-specific session rules so scalps can be stricter than intraday continuation setups.
- Add broker/journal feedback loops so confidence thresholds can be reviewed against real false-positive clusters instead of intuition only.
