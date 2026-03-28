# ROADMAP

## Next priorities
- Backtest the tighter RR-floor-gated signal set on a larger local journal before loosening any threshold or factor weight.
- Review whether live execution needs an extra spread/slippage RR buffer beyond the new hard floor once enough broker-side samples exist.
- Add richer market-quality gating on top of session filter: volatility regime + spread percentile + news proximity.
- Persist per-trade `risk_r` and entry context so expectancy and drawdown analysis stop relying on thin PnL-only journal data.
- Separate strategy-specific session rules so scalps can be stricter than intraday continuation setups.
- Add broker/journal feedback loops so confidence thresholds can be reviewed against real false-positive clusters instead of intuition only.
