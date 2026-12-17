"""Evaluation report: one JSON document per promotion decision."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from .drift import DriftReport
from .gate import GateDecision

SCHEMA_VERSION = 1


def build_evaluation_report(
    model_name: str,
    model_version: str,
    metrics: Mapping[str, float],
    drift: Optional[Union[DriftReport, Mapping[str, Any]]] = None,
    gate: Optional[GateDecision] = None,
) -> dict[str, Any]:
    drift_dict: Optional[dict[str, Any]] = None
    if isinstance(drift, DriftReport):
        drift_dict = drift.to_dict()
    elif drift is not None:
        drift_dict = dict(drift)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": {"name": model_name, "version": model_version},
        "metrics": dict(metrics),
        "drift": drift_dict,
        "gate": gate.to_dict() if gate is not None else None,
        "decision": (
            "promote" if gate is not None and gate.passed
            else "hold" if gate is not None
            else "not-evaluated"
        ),
    }


def write_report(report: Mapping[str, Any], path: Union[str, Path]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return target
