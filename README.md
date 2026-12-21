# MLOps Drift Gate

[![CI](https://github.com/madicherla-kanthi-kiran/mlops-drift-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/madicherla-kanthi-kiran/mlops-drift-gate/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Data-drift detection and a model promotion gate in pure Python
(standard library only, no runtime dependencies).

## Problem

Most promotion pipelines check offline accuracy and ship. That misses
the failure that actually hurts in production: the live distribution
has moved away from the training distribution, so a model that scored
well offline is answering a different question. This project puts both
checks in one place — a candidate model is promoted only if its
metrics clear the bar, it beats the current champion, and the current
data has not drifted critically from the reference data.

### What it does

- **Drift detection** per feature: Population Stability Index (PSI)
  with reference-quantile bins for numeric columns, category-share PSI
  and Jensen-Shannon divergence for categorical columns, two-sample
  Kolmogorov-Smirnov statistic with asymptotic p-value, mean shift in
  reference sigmas, and missing-rate delta.
- **Model registry**: JSON-backed, atomic writes, stages
  (candidate / staging / production / archived), metrics, params,
  artifact URI, tags, and an audit log that also records rejections.
- **Promotion gate**: minimum-metric rules, champion margin, max PSI,
  critical-feature budget, missing-rate limit, optional KS p-value
  floor. Every check reports its own verdict and reason.
- **Evaluation report**: one JSON document per decision
  (schema-versioned), suitable for attaching to a release or a CI run.
- **CLI and HTTP API**: `drift`, `register`, `list`, `promote`,
  `evaluate`, `serve`. Gate rejection exits with code 2 so CI fails
  on the gate alone. API: `GET /health`, `GET /models`,
  `POST /evaluate`.

## Quickstart

```bash
python -m driftgate drift \
  --reference examples/reference.csv --current examples/current.csv

python -m driftgate register --registry registry.json \
  --name churn --version 1.1.0 --metric accuracy=0.931 --metric f1=0.884

python -m driftgate promote --registry registry.json \
  --name churn --version 1.1.0 \
  --reference examples/reference.csv --current examples/current.csv \
  --min-metric accuracy=0.90 --champion-metric accuracy \
  --champion-margin 0.005 --out report.json

python -m driftgate serve --port 8080 --registry registry.json
curl localhost:8080/health
```

On the bundled examples (400 rows, 5 features) the drift report is
`stable` with max PSI 0.083, and the promotion above passes.

## Architecture

```mermaid
flowchart LR
    Ref[Reference CSV] --> Drift[Drift: PSI / KS / JS / missing-rate]
    Cur[Current CSV] --> Drift
    Drift --> Gate{Promotion gate}
    Cand[Candidate metrics] --> Gate
    Champ[Champion metrics] --> Gate
    Gate -->|pass only| Registry[(registry.json)]
    Gate --> Report[report.json]
```

```
reference CSV ─┐
               ├─ drift.detect_drift ─> DriftReport ─┐
current CSV ───┘   PSI / KS / JS / missing-rate      │
                                                     ├─ gate.evaluate_gate
candidate metrics ───────────────────────────────────┤   metric floors
champion metrics (from registry) ────────────────────┘   champion margin
                                                     │   drift limits
registry.json <─ registry.promote (only on pass) <───┘
report.json   <─ report.build_evaluation_report
```

Modules: `drift.py` (statistics), `gate.py` (rules), `registry.py`
(persistence + audit), `report.py` (JSON report), `data.py` (CSV
loading and type inference), `api.py` (stdlib HTTP), `cli.py`.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[docs/FAILURE_MODES.md](docs/FAILURE_MODES.md).

## Trade-offs

- **Reference-anchored PSI bins.** Bins come from reference quantiles,
  so PSI measures movement away from the training distribution. Equal
  width bins would let outliers stretch the scale and hide drift in
  the bulk of the data.
- **PSI thresholds 0.10 / 0.25** are the long-standing credit-scoring
  convention (stable / investigate / significant shift). They are
  configurable; treat them as a starting point, not physics.
- **KS p-value warns, PSI blocks.** With large samples the KS test
  rejects for differences too small to matter, so the gate blocks on
  PSI by default and only enforces a KS floor if one is configured.
- **JSON file registry.** One team promoting a few models does not
  need a database service. Writes are atomic (temp file + rename);
  the register/get/list/promote interface is what would survive a move
  to a real store.
- **Rejections are audited.** A failed promotion writes the reasons to
  the audit log and changes nothing else, so "why didn't 1.2.0 ship?"
  has an answer months later.
- **No dependencies.** The statistics are short enough to implement
  directly, which keeps the gate runnable in any CI image. The cost
  is speed: this is a batch check, not a streaming monitor.

## Failure modes

- Small samples make PSI noisy; below a few hundred rows per feature,
  treat warnings as hints. Empty bins are floored at 1e-4 so PSI stays
  finite when a category appears or disappears.
- A constant reference column has no quantile bins; the code falls
  back to a two-bin split so new spread still registers.
- Drift in a feature the model ignores will still block promotion.
  The critical-feature budget (`max_critical_features`) exists for
  that case — use it deliberately, not by default.
- Concept drift (the label relationship changes while features stay
  put) is invisible to input drift checks. Pair this with outcome
  monitoring once labels arrive.

## Benchmarks (measured)

From `scripts/benchmark.py`, measured 21 December 2026 on the development
machine, Python 3.12 (synthetic Gaussian data, 20 features x 20,000
rows, 3 features shifted by 1 sigma):

- Drift detection: 1.89 s for 400,000 cells (212,020 cells/second)
- Gate evaluation: ~0.12 ms per decision
- The 3 shifted features were flagged critical (max PSI 0.947),
  the other 17 stayed stable, and the gate correctly refused
  promotion despite accuracy 0.93

Tests: 37 passed (`python -m pytest tests -q`), covering PSI/KS/JS
known cases, gate rules and gate-configuration validation, registry
persistence and promotion, malformed CSV handling, CLI exit codes,
and the HTTP API over a real socket.

## Configuration

No environment variables are read and there is no `.env` file to
create. Thresholds are `GateConfig`/`DriftConfig` values or CLI
flags, so a CI run records exactly which limits it enforced.

## Layout

```
driftgate/   library + CLI + API
tests/       pytest suite
scripts/     benchmark
examples/    reference/current CSVs and a model metadata example
docs/        architecture and failure modes
```

MIT licensed. See [LICENSE](LICENSE).
