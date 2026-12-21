# Roadmap

PSI/KS drift checks, a model registry, a promotion gate and an audit log.
37 tests, CI on GitHub Actions.

## Now
- Data-quality checks (schema, null rate, range) before drift statistics,
  so bad input is reported as bad input, not as drift.
- Scheduled drift report generated from the audit log.

## Next
- Calibration check (ECE) as a promotion-gate criterion alongside drift.
- Dataset versioning recorded with each registered model.

## Later
- Alert webhook when a promotion is blocked, with the blocking metric.

## Not planned
- Auto-promoting a model without the gate passing.
