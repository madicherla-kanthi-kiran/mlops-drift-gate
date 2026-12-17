# Architecture

## Flow

1. `data.read_csv_columns` loads reference and current datasets as
   column dictionaries, inferring numeric vs categorical per column.
   Empty cells and `NA`/`null`/`nan` become missing values; a column
   with any non-numeric text stays categorical with its original text.
2. `drift.detect_drift` compares every reference column against the
   same column in current. A missing column is an error, not a skip:
   silently dropping a feature is how drift checks lie.
3. `gate.evaluate_gate` combines candidate metrics, champion metrics
   (if a production model exists) and the drift report into a
   `GateDecision` with one entry per check.
4. `registry.ModelRegistry.promote` runs the gate and, only on a pass,
   archives the old champion and moves the candidate to production.
   Either way the outcome lands in the audit log.
5. `report.build_evaluation_report` packages model, metrics, drift
   and gate into one schema-versioned JSON document.

## Statistics

- **PSI (numeric):** reference quantile bins (10 by default),
  proportions floored at 1e-4, `sum((actual - expected) * ln(actual / expected))`.
- **PSI (categorical):** category shares over the union of categories,
  so new or vanished categories contribute instead of crashing.
- **KS:** exact ECDF gap with tied values advanced together, p-value
  from the asymptotic Kolmogorov series with the standard
  finite-sample lambda correction.
- **Jensen-Shannon:** natural-log divergence over category shares,
  bounded by ln 2.
- **Mean shift:** `(current_mean - reference_mean) / reference_std`,
  a scale-free effect size next to the PSI verdict.

## Persistence

The registry is one JSON file: `{"models": [...], "audit": [...]}`.
Every mutation rewrites it atomically (temp file in the same
directory, then `os.replace`), so a crash mid-write cannot corrupt
the previous state. There is no locking; concurrent writers are out
of scope for a file registry and are the trigger to move to a
database behind the same interface.

## API

`api.DriftGateService` holds the logic; the HTTP handler is a thin
shell over it, which keeps the service testable without sockets.
Request bodies are capped at 5 MB and errors return JSON with a
400/404/413 status. No auth or TLS — see SECURITY.md.
