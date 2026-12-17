# Changelog

## 0.1.0

- Drift detection: PSI (numeric quantile bins and categorical shares),
  two-sample KS with asymptotic p-value, Jensen-Shannon divergence,
  mean shift in reference sigmas, missing-rate delta.
- JSON model registry with stages, atomic writes and an audit log
  that records rejected promotions with reasons.
- Promotion gate: metric floors, champion margin, max PSI,
  critical-feature budget, missing-rate limit, optional KS floor.
- Evaluation report JSON (schema version 1), CLI with gate-aware
  exit codes, and a standard-library HTTP API (/health, /models,
  /evaluate).
