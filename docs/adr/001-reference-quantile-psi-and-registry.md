# ADR-001: Reference-Quantile PSI Binning, Atomic JSON Registry, and CI Gate Exit Codes

## Status
Accepted

## Context
Production ML models frequently degrade due to upstream feature drift even while offline test metrics look strong. Equal-width histogram bins mask bulk distribution shifts under outliers, and non-atomic registry writes risk corruption.

## Decision
- Anchor Population Stability Index (`PSI`) bins on reference training quantiles rather than naive equal-width intervals, paired with two-sample KS and Jensen-Shannon divergence.
- Use atomic temp-file writes and rename swaps for `registry.json` while appending rejected promotion attempts to the audit trail.
- Enforce machine-readable gate exit codes (`exit 2` on gate rejection) alongside a stdlib HTTP health/evaluate endpoint.

## Consequences
- Reproducible, dependency-free release gates in any CI environment with full auditability for rejected promotions.
