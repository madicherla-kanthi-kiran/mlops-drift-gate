"""Data-drift statistics: PSI, two-sample KS and Jensen-Shannon.

Pure standard library. The reference sample defines the bins for PSI,
which is the usual convention: PSI answers "how far has production
moved away from the distribution the model was trained on?", so the
training (reference) distribution must anchor the comparison.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

EPSILON = 1e-4  # proportion floor so empty bins stay finite in PSI


@dataclass(frozen=True)
class DriftConfig:
    bins: int = 10
    psi_warn: float = 0.10
    psi_critical: float = 0.25
    ks_alpha: float = 0.05

    def __post_init__(self) -> None:
        if self.bins < 2:
            raise ValueError("bins must be >= 2")
        if not 0 < self.psi_warn < self.psi_critical:
            raise ValueError("need 0 < psi_warn < psi_critical")
        if not 0 < self.ks_alpha < 1:
            raise ValueError("ks_alpha must be in (0, 1)")


@dataclass
class FeatureDrift:
    name: str
    kind: str  # "numeric" or "categorical"
    psi: float
    severity: str  # "stable", "warning" or "critical"
    reference_count: int
    current_count: int
    reference_missing_rate: float
    current_missing_rate: float
    ks_statistic: Optional[float] = None
    ks_p_value: Optional[float] = None
    js_divergence: Optional[float] = None
    reference_mean: Optional[float] = None
    current_mean: Optional[float] = None
    mean_shift_sigma: Optional[float] = None

    @property
    def missing_rate_delta(self) -> float:
        return abs(self.current_missing_rate - self.reference_missing_rate)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["missing_rate_delta"] = self.missing_rate_delta
        return data


@dataclass
class DriftReport:
    features: list[FeatureDrift]
    config: DriftConfig = field(default_factory=DriftConfig)

    @property
    def max_psi(self) -> float:
        return max((f.psi for f in self.features), default=0.0)

    @property
    def severity(self) -> str:
        if any(f.severity == "critical" for f in self.features):
            return "critical"
        if any(f.severity == "warning" for f in self.features):
            return "warning"
        return "stable"

    @property
    def drifted_features(self) -> list[str]:
        return [f.name for f in self.features if f.severity != "stable"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "max_psi": self.max_psi,
            "drifted_features": self.drifted_features,
            "feature_count": len(self.features),
            "config": asdict(self.config),
            "features": [f.to_dict() for f in self.features],
        }


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def _numeric_values(values: Iterable[Any]) -> tuple[list[float], int]:
    """Return (clean floats, total rows seen including missing)."""
    clean: list[float] = []
    total = 0
    for value in values:
        total += 1
        if _is_missing(value):
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"expected a number, got {value!r}")
        clean.append(float(value))
    return clean, total


def _quantile_edges(sorted_values: Sequence[float], bins: int) -> list[float]:
    edges: list[float] = []
    n = len(sorted_values)
    for i in range(1, bins):
        pos = i * (n - 1) / bins
        lo, hi = math.floor(pos), math.ceil(pos)
        edge = sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)
        if not edges or edge > edges[-1]:
            edges.append(edge)
    return edges


def _bin_proportions(values: Sequence[float], edges: Sequence[float]) -> list[float]:
    counts = [0] * (len(edges) + 1)
    for value in values:
        # bisect_right by hand keeps the module dependency-free and obvious
        lo, hi = 0, len(edges)
        while lo < hi:
            mid = (lo + hi) // 2
            if value < edges[mid]:
                hi = mid
            else:
                lo = mid + 1
        counts[lo] += 1
    total = len(values)
    return [max(c / total, EPSILON) for c in counts]


def _psi_from_proportions(expected: Sequence[float], actual: Sequence[float]) -> float:
    return sum((a - e) * math.log(a / e) for e, a in zip(expected, actual))


def psi_numeric(reference: Iterable[Any], current: Iterable[Any], bins: int = 10) -> float:
    """Population Stability Index of current against reference quantile bins."""
    ref, _ = _numeric_values(reference)
    cur, _ = _numeric_values(current)
    if not ref or not cur:
        raise ValueError("PSI needs non-empty reference and current samples")
    if len(set(ref)) == 1:
        # A constant reference has one bin; any spread in current is drift
        # the binning cannot express, so fall back to a two-bin split.
        edges = [ref[0]]
    else:
        edges = _quantile_edges(sorted(ref), bins)
    return _psi_from_proportions(_bin_proportions(ref, edges), _bin_proportions(cur, edges))


def _category_proportions(values: Iterable[Any]) -> tuple[dict[str, float], int, int]:
    counts: dict[str, int] = {}
    total = missing = 0
    for value in values:
        total += 1
        if _is_missing(value):
            missing += 1
            continue
        key = str(value)
        counts[key] = counts.get(key, 0) + 1
    seen = total - missing
    if seen == 0:
        raise ValueError("categorical sample is empty after dropping missing values")
    return {k: v / seen for k, v in counts.items()}, total, missing


def psi_categorical(reference: Iterable[Any], current: Iterable[Any]) -> float:
    ref, _, _ = _category_proportions(reference)
    cur, _, _ = _category_proportions(current)
    keys = set(ref) | set(cur)
    expected = [max(ref.get(k, 0.0), EPSILON) for k in keys]
    actual = [max(cur.get(k, 0.0), EPSILON) for k in keys]
    return _psi_from_proportions(expected, actual)


def js_divergence(reference: Iterable[Any], current: Iterable[Any]) -> float:
    """Jensen-Shannon divergence (natural log) over category shares."""
    ref, _, _ = _category_proportions(reference)
    cur, _, _ = _category_proportions(current)
    total = 0.0
    for key in set(ref) | set(cur):
        p, q = ref.get(key, 0.0), cur.get(key, 0.0)
        m = 0.5 * (p + q)
        if p > 0:
            total += 0.5 * p * math.log(p / m)
        if q > 0:
            total += 0.5 * q * math.log(q / m)
    return total


def ks_2samp(reference: Iterable[Any], current: Iterable[Any]) -> tuple[float, float]:
    """Two-sample Kolmogorov-Smirnov statistic and asymptotic p-value."""
    ref, _ = _numeric_values(reference)
    cur, _ = _numeric_values(current)
    if not ref or not cur:
        raise ValueError("KS test needs non-empty reference and current samples")
    ref.sort()
    cur.sort()
    i = j = 0
    d = 0.0
    n, m = len(ref), len(cur)
    while i < n and j < m:
        # Advance both ECDFs past the same value before comparing, or
        # tied values would show up as a spurious gap.
        value = min(ref[i], cur[j])
        while i < n and ref[i] <= value:
            i += 1
        while j < m and cur[j] <= value:
            j += 1
        d = max(d, abs(i / n - j / m))
    if d == 0.0:
        return 0.0, 1.0
    n_eff = n * m / (n + m)
    lam = (math.sqrt(n_eff) + 0.12 + 0.11 / math.sqrt(n_eff)) * d
    # Kolmogorov survival function as an alternating series.
    series = 0.0
    for k in range(1, 101):
        term = math.exp(-2.0 * (k * lam) ** 2)
        series += term if k % 2 == 1 else -term
        if term < 1e-12:
            break
    return d, min(1.0, max(0.0, 2.0 * series))


def _mean_std(values: Sequence[float]) -> tuple[float, float]:
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return mean, math.sqrt(var)


def _severity(psi: float, config: DriftConfig) -> str:
    if psi >= config.psi_critical:
        return "critical"
    if psi >= config.psi_warn:
        return "warning"
    return "stable"


def _is_numeric_column(values: Sequence[Any]) -> bool:
    seen = [v for v in values if not _is_missing(v)]
    return bool(seen) and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in seen
    )


def detect_drift(
    reference: Mapping[str, Sequence[Any]],
    current: Mapping[str, Sequence[Any]],
    config: Optional[DriftConfig] = None,
) -> DriftReport:
    """Compare column-wise datasets; every reference column must be present."""
    config = config or DriftConfig()
    if not reference:
        raise ValueError("reference dataset has no columns")
    missing_columns = [name for name in reference if name not in current]
    if missing_columns:
        raise ValueError(f"current dataset is missing columns: {missing_columns}")

    features: list[FeatureDrift] = []
    for name, ref_values in reference.items():
        cur_values = current[name]
        if _is_numeric_column(ref_values) and _is_numeric_column(cur_values):
            ref, ref_total = _numeric_values(ref_values)
            cur, cur_total = _numeric_values(cur_values)
            if not ref or not cur:
                raise ValueError(f"column {name!r} is empty after dropping missing values")
            psi = psi_numeric(ref, cur, bins=config.bins)
            ks_stat, ks_p = ks_2samp(ref, cur)
            ref_mean, ref_std = _mean_std(ref)
            cur_mean, _ = _mean_std(cur)
            shift = (cur_mean - ref_mean) / ref_std if ref_std > 0 else 0.0
            features.append(
                FeatureDrift(
                    name=name,
                    kind="numeric",
                    psi=psi,
                    severity=_severity(psi, config),
                    reference_count=len(ref),
                    current_count=len(cur),
                    reference_missing_rate=(ref_total - len(ref)) / ref_total if ref_total else 0.0,
                    current_missing_rate=(cur_total - len(cur)) / cur_total if cur_total else 0.0,
                    ks_statistic=ks_stat,
                    ks_p_value=ks_p,
                    reference_mean=ref_mean,
                    current_mean=cur_mean,
                    mean_shift_sigma=shift,
                )
            )
        else:
            ref_props, ref_total, ref_missing = _category_proportions(ref_values)
            cur_props, cur_total, cur_missing = _category_proportions(cur_values)
            psi = psi_categorical(ref_values, cur_values)
            features.append(
                FeatureDrift(
                    name=name,
                    kind="categorical",
                    psi=psi,
                    severity=_severity(psi, config),
                    reference_count=ref_total - ref_missing,
                    current_count=cur_total - cur_missing,
                    reference_missing_rate=ref_missing / ref_total if ref_total else 0.0,
                    current_missing_rate=cur_missing / cur_total if cur_total else 0.0,
                    js_divergence=js_divergence(ref_values, cur_values),
                )
            )
    return DriftReport(features=features, config=config)
