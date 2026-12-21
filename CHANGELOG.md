# Changelog

## Unreleased

### Added

- CI workflow (`.github/workflows/ci.yml`): tests on Python 3.10 and
  3.12 plus a CLI smoke test on the example data, with
  least-privilege permissions, per-ref concurrency cancellation and
  a job timeout.
- Edge-case tests for gate configuration, NaN candidate metrics,
  empty drift reports, the KS p-value floor and malformed CSV input.

### Fixed

- `GateConfig` now rejects a negative champion margin, a KS p-value
  floor outside [0, 1], and non-finite limits. A NaN limit would
  otherwise disable its check silently, since every comparison
  against NaN is False.
- CSV loading rejects duplicate column names (previously merged
  silently by the CSV reader, so drift was measured on half the
  data) and rows with more fields than the header.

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
