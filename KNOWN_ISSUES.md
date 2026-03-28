# KNOWN ISSUES

- Local trade journal is still too small/thin for strong statistical claims; current performance numbers can look cleaner than reality.
- Session windows are rule-based heuristics in UTC, not broker-session aware calendars or holiday-aware liquidity models.
- The new session filter improves trade selectivity, but it will reduce trade count and may skip valid out-of-hours moves.
- Risk sizing is still conservative/fixed-lot because balance-aware sizing and robust per-point valuation are not implemented.
