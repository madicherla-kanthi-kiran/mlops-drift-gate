"""Promotion gate: the rules a candidate model must pass to go live.

A gate that only checks accuracy will happily promote a model into a
drifted production distribution. The checks here therefore combine
offline metrics, a margin over the current champion, and drift limits.
Every check reports its own verdict so a rejection is explainable
instead of a bare "no".
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Optional, Union

from .drift import DriftReport


@dataclass(frozen=True)
class GateConfig:
    # Minimum acceptable value per metric, e.g. {"accuracy": 0.90}.
    min_metrics: Mapping[str, float] = field(default_factory=dict)
    # Metric that must beat the champion, and by how much. None disables it.
    champion_metric: Optional[str] = None
    champion_margin: float = 0.0
    max_psi: float = 0.25
    max_critical_features: int = 0
    max_missing_rate_delta: float = 0.05
    # KS p-values shrink with sample size, so they warn rather than block
    # unless a floor is set explicitly.
    min_ks_p_value: Optional[float] = None

    def __post_init__(self) -> None:
        # A gate configured with nonsense limits must fail at startup,
        # not silently pass or block every promotion later. NaN limits
        # are rejected too: every comparison against NaN is False,
        # which would quietly disable the check it belongs to.
        if not math.isfinite(self.max_psi) or self.max_psi <= 0:
            raise ValueError("max_psi must be a positive finite number")
        if self.max_critical_features < 0:
            raise ValueError("max_critical_features must be >= 0")
        if not 0 <= self.max_missing_rate_delta <= 1:
            raise ValueError("max_missing_rate_delta must be in [0, 1]")
        if not math.isfinite(self.champion_margin) or self.champion_margin < 0:
            raise ValueError("champion_margin must be a finite number >= 0")
        if self.min_ks_p_value is not None and not 0 <= self.min_ks_p_value <= 1:
            raise ValueError("min_ks_p_value must be in [0, 1]")
        for metric, floor in self.min_metrics.items():
            if not math.isfinite(floor):
                raise ValueError(f"min_metrics[{metric!r}] must be finite")


@dataclass
class GateCheck:
    name: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GateDecision:
    passed: bool
    checks: list[GateCheck]

    @property
    def failures(self) -> list[GateCheck]:
        return [c for c in self.checks if not c.passed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [c.to_dict() for c in self.checks],
            "failures": [c.name for c in self.failures],
        }


def _drift_features(drift: Union[DriftReport, Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(drift, DriftReport):
        return drift.to_dict()["features"]
    return list(drift.get("features", []))


def evaluate_gate(
    candidate_metrics: Mapping[str, float],
    drift: Optional[Union[DriftReport, Mapping[str, Any]]] = None,
    champion_metrics: Optional[Mapping[str, float]] = None,
    config: Optional[GateConfig] = None,
) -> GateDecision:
    config = config or GateConfig()
    checks: list[GateCheck] = []

    for metric, floor in sorted(config.min_metrics.items()):
        value = candidate_metrics.get(metric)
        if value is None:
            checks.append(GateCheck(f"metric:{metric}", False,
                                    f"{metric} missing, need >= {floor}"))
        else:
            checks.append(GateCheck(f"metric:{metric}", value >= floor,
                                    f"{metric}={value:.4f}, need >= {floor}"))

    if config.champion_metric is not None:
        metric = config.champion_metric
        candidate = candidate_metrics.get(metric)
        champion = (champion_metrics or {}).get(metric)
        if champion is None:
            checks.append(GateCheck("champion-margin", candidate is not None,
                                    "no champion to beat" if candidate is not None
                                    else f"{metric} missing"))
        elif candidate is None:
            checks.append(GateCheck("champion-margin", False, f"{metric} missing"))
        else:
            needed = champion + config.champion_margin
            checks.append(GateCheck(
                "champion-margin", candidate >= needed,
                f"{metric}={candidate:.4f}, champion={champion:.4f}, "
                f"need >= {needed:.4f}"))

    if drift is not None:
        features = _drift_features(drift)
        if not features:
            checks.append(GateCheck("drift", False, "drift report has no features"))
        else:
            worst = max(features, key=lambda f: f["psi"])
            checks.append(GateCheck(
                "drift:max-psi", worst["psi"] <= config.max_psi,
                f"worst PSI {worst['psi']:.4f} on {worst['name']!r}, "
                f"limit {config.max_psi}"))
            critical = [f["name"] for f in features if f.get("severity") == "critical"]
            checks.append(GateCheck(
                "drift:critical-features",
                len(critical) <= config.max_critical_features,
                f"{len(critical)} critical feature(s) {critical}, "
                f"limit {config.max_critical_features}"))
            worst_missing = max(features, key=lambda f: f.get("missing_rate_delta", 0.0))
            delta = worst_missing.get("missing_rate_delta", 0.0)
            checks.append(GateCheck(
                "drift:missing-rate", delta <= config.max_missing_rate_delta,
                f"worst missing-rate delta {delta:.4f} on "
                f"{worst_missing['name']!r}, limit {config.max_missing_rate_delta}"))
            if config.min_ks_p_value is not None:
                p_values = [f["ks_p_value"] for f in features
                            if f.get("ks_p_value") is not None]
                if p_values:
                    checks.append(GateCheck(
                        "drift:ks-p-value", min(p_values) >= config.min_ks_p_value,
                        f"smallest KS p-value {min(p_values):.4g}, "
                        f"floor {config.min_ks_p_value}"))

    return GateDecision(passed=all(c.passed for c in checks), checks=checks)
