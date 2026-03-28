# KNOWN ISSUES

- Local trade journal is still too small/thin for strong statistical claims; current performance numbers can look cleaner than reality.
- Confidence scores are rule-based quality scores, not statistically trained probabilities; they improve filtering/auditability, but they are still heuristic.
- Session windows are rule-based heuristics in UTC, not broker-session aware calendars or holiday-aware liquidity models.
- The new confidence + session filters will reduce trade count and can skip valid fast moves when structure is real but measured quality stays below threshold.
- Risk sizing is still conservative/fixed-lot because balance-aware sizing and robust per-point valuation are not implemented.
