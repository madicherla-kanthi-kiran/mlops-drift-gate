"""Benchmark drift detection and the gate on synthetic data.

Usage: python scripts/benchmark.py [--rows 20000] [--features 20]
Prints one JSON object with measured timings only.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from driftgate.drift import detect_drift  # noqa: E402
from driftgate.gate import GateConfig, evaluate_gate  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=20000)
    parser.add_argument("--features", type=int, default=20)
    parser.add_argument("--shifted", type=int, default=3,
                        help="features shifted by 1 sigma in current")
    args = parser.parse_args()

    rng = random.Random(42)
    reference = {f"f{i}": [rng.gauss(0, 1) for _ in range(args.rows)]
                 for i in range(args.features)}
    current = {}
    for i in range(args.features):
        mu = 1.0 if i < args.shifted else 0.0
        current[f"f{i}"] = [rng.gauss(mu, 1) for _ in range(args.rows)]

    start = time.perf_counter()
    report = detect_drift(reference, current)
    drift_seconds = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(1000):
        decision = evaluate_gate({"accuracy": 0.93}, drift=report,
                                 config=GateConfig(min_metrics={"accuracy": 0.9}))
    gate_seconds = (time.perf_counter() - start) / 1000

    cells = args.rows * args.features
    print(json.dumps({
        "rows": args.rows,
        "features": args.features,
        "shifted_features": args.shifted,
        "drift_seconds": round(drift_seconds, 4),
        "cells_per_second": round(cells / drift_seconds),
        "gate_seconds_per_eval": round(gate_seconds, 6),
        "severity": report.severity,
        "max_psi": round(report.max_psi, 4),
        "drifted_features": report.drifted_features,
        "gate_passed": decision.passed,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
