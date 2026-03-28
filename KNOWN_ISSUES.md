# KNOWN ISSUES

- Local trade journal is still too small/thin for strong statistical claims; current performance numbers can look cleaner than reality.
- Confidence scores are rule-based quality scores, not statistically trained probabilities; they improve filtering/auditability, but they are still heuristic.
- Session windows are rule-based heuristics in UTC, not broker-session aware calendars or holiday-aware liquidity models.
- The regime filter is still heuristic, not statistically trained; it should reduce chop exposure, but it can still block some valid early-trend transitions.
- The news guard is intentionally manual/configurable right now. Without a live calendar feed, missed or stale event input remains an operational risk.
- The new confidence + session + regime + news + hard RR filters will reduce trade count and can skip valid fast moves when structure is real but quality guards stay conservative.
- Hard RR floors are still rule-based and do not model slippage/news spikes tick-by-tick, so some live fills can realize slightly worse RR than the pre-trade plan.
- Risk sizing is still conservative/fixed-lot because balance-aware sizing and robust per-point valuation are not implemented.
