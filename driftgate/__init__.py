"""Drift detection, a model registry and a promotion gate."""

from .drift import DriftConfig, DriftReport, detect_drift, js_divergence, ks_2samp
from .drift import psi_categorical, psi_numeric
from .gate import GateConfig, GateDecision, evaluate_gate
from .observability import EventReporter, redact
from .registry import ModelRegistry, ModelVersion, RegistryError
from .report import build_evaluation_report, write_report
from .schema import ColumnSchema, SchemaConfig, SchemaReport, check_schema_drift

__version__ = "0.1.0"

__all__ = [
    "DriftConfig",
    "DriftReport",
    "EventReporter",
    "GateConfig",
    "GateDecision",
    "ModelRegistry",
    "ModelVersion",
    "RegistryError",
    "ColumnSchema",
    "SchemaConfig",
    "SchemaReport",
    "build_evaluation_report",
    "check_schema_drift",
    "detect_drift",
    "evaluate_gate",
    "js_divergence",
    "ks_2samp",
    "psi_categorical",
    "psi_numeric",
    "redact",
    "write_report",
]
