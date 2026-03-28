# CHANGELOG

## 2026-03-28
- Added explainable confidence scoring with weighted multi-factor validation for all 4 live evaluators instead of a single loose confidence heuristic.
- Actionable signals now carry a 0-100 audit trail (`context.confidence`) with factor passes/warnings, RR floor checks, and strategy-specific minimum score thresholds.
- Low-quality setups are now downgraded to `guarded` with explicit issues like `confidence_below_threshold` / `multi_factor_validation`, so auto-trading keeps a stronger no-trade bias.
- Dashboard queue + signal modal now expose confidence audit details so operator review is inspectable instead of opaque.
- Added QA coverage for confidence gating, multi-factor guard behavior, and ensuring auto-trading only consumes the ready/high-quality candidate.
- Added real session-quality enforcement using `risk_profile.session_filter` so live signals and supervised execution are blocked outside allowed sessions instead of trading 24/7.
- Session context is now attached to signal metadata/guards for clearer auditability.
- Fixed signal approval path crash caused by an undefined variable in the approval handler.
- Added QA coverage for off-session guard vs allowed-session execution planning.
- Tightened hard RR floor enforcement end-to-end: strategy RR floors were raised modestly, low-RR signals now fail the RR factor itself, and supervised execution now blocks any signal/plan that still falls below the strategy hard floor.
- Fallback supervised plans now inherit the strategy RR floor instead of allowing softer baseline RR targets that could bypass signal quality gating.
- Added QA coverage for RR floor guard behavior, including low-RR signal blocking and fallback-plan floor enforcement.
