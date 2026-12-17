import math
import random

import pytest

from driftgate.drift import (
    DriftConfig,
    detect_drift,
    js_divergence,
    ks_2samp,
    psi_categorical,
    psi_numeric,
)


def gauss(seed, n, mu=0.0, sigma=1.0):
    rng = random.Random(seed)
    return [rng.gauss(mu, sigma) for _ in range(n)]


def test_psi_identical_distribution_is_near_zero():
    sample = gauss(1, 2000)
    assert psi_numeric(sample, sample) < 1e-9


def test_psi_same_distribution_stays_stable():
    assert psi_numeric(gauss(1, 5000), gauss(2, 5000)) < 0.10


def test_psi_shifted_distribution_is_critical():
    psi = psi_numeric(gauss(1, 5000), gauss(2, 5000, mu=1.5))
    assert psi >= 0.25


def test_psi_categorical_detects_share_change():
    ref = ["a"] * 80 + ["b"] * 20
    cur = ["a"] * 20 + ["b"] * 80
    assert psi_categorical(ref, ref) < 1e-9
    assert psi_categorical(ref, cur) > 0.25


def test_psi_new_category_does_not_crash():
    psi = psi_categorical(["a", "b"] * 50, ["a", "c"] * 50)
    assert math.isfinite(psi) and psi > 0


def test_psi_empty_sample_rejected():
    with pytest.raises(ValueError):
        psi_numeric([], [1.0, 2.0])


def test_ks_identical_samples():
    sample = gauss(3, 500)
    stat, p_value = ks_2samp(sample, sample)
    assert stat == 0.0 and p_value == 1.0


def test_ks_shifted_samples_reject():
    stat, p_value = ks_2samp(gauss(3, 1000), gauss(4, 1000, mu=1.0))
    assert stat > 0.3 and p_value < 0.001


def test_js_divergence_bounds():
    assert js_divergence(["a", "b"], ["a", "b"]) == 0.0
    disjoint = js_divergence(["a"] * 10, ["b"] * 10)
    assert disjoint == pytest.approx(math.log(2), rel=1e-9)


def test_detect_drift_mixed_columns():
    ref = {"age": gauss(5, 2000, mu=40, sigma=10),
           "city": ["hyd"] * 1400 + ["chn"] * 600}
    cur = {"age": gauss(6, 2000, mu=40, sigma=10),
           "city": ["hyd"] * 600 + ["chn"] * 1400}
    report = detect_drift(ref, cur)
    by_name = {f.name: f for f in report.features}
    assert by_name["age"].kind == "numeric"
    assert by_name["age"].severity == "stable"
    assert by_name["age"].ks_p_value is not None
    assert by_name["city"].kind == "categorical"
    assert by_name["city"].severity == "critical"
    assert report.severity == "critical"
    assert report.drifted_features == ["city"]


def test_detect_drift_missing_values_and_rates():
    ref = {"x": gauss(7, 1000)}
    cur = {"x": gauss(8, 800) + [None] * 200}
    feature = detect_drift(ref, cur).features[0]
    assert feature.current_missing_rate == pytest.approx(0.2)
    assert feature.missing_rate_delta == pytest.approx(0.2)


def test_detect_drift_missing_column_rejected():
    with pytest.raises(ValueError, match="missing columns"):
        detect_drift({"a": [1.0, 2.0]}, {"b": [1.0, 2.0]})


def test_config_validation():
    with pytest.raises(ValueError):
        DriftConfig(bins=1)
    with pytest.raises(ValueError):
        DriftConfig(psi_warn=0.3, psi_critical=0.25)
