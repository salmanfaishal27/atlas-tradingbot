# CHANGELOG

## 2026-03-28
- Added real session-quality enforcement using `risk_profile.session_filter` so live signals and supervised execution are blocked outside allowed sessions instead of trading 24/7.
- Session context is now attached to signal metadata/guards for clearer auditability.
- Fixed signal approval path crash caused by an undefined variable in the approval handler.
- Added QA coverage for off-session guard vs allowed-session execution planning.
