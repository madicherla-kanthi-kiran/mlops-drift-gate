"""Drift detection, a model registry and a promotion gate."""

from .drift import DriftConfig, DriftReport, detect_drift, js_divergence, ks_2samp
from .drift import psi_categorical, psi_numeric
from .gate import GateConfig, GateDecision, evaluate_gate
from .registry import ModelRegistry, ModelVersion, RegistryError
from .report import build_evaluation_report, write_report

__version__ = "0.1.0"

__all__ = [
    "DriftConfig",
    "DriftReport",
    "GateConfig",
    "GateDecision",
    "ModelRegistry",
    "ModelVersion",
    "RegistryError",
    "build_evaluation_report",
    "detect_drift",
    "evaluate_gate",
    "js_divergence",
    "ks_2samp",
    "psi_categorical",
    "psi_numeric",
    "write_report",
]
