# Benchmarks

Measured locally on 2026-12-21 (Python 3.12, single machine, synthetic/local workloads). These are reproducibility checks, not production capacity claims; rerun the command on your hardware before quoting a number.

`python scripts/benchmark.py`

```json
{"rows": 20000, "features": 20, "shifted_features": 3, "drift_seconds": 2.4194, "cells_per_second": 165332, "gate_seconds_per_eval": 0.000166, "severity": "critical", "max_psi": 0.9469, "drifted_features": ["f0", "f1", "f2"], "gate_passed": false}
```

The three deliberately shifted features are exactly the three flagged, and the gate correctly fails. Test suite: `37 passed in 0.94s`.
