"""Edge cases: gate configuration, NaN metrics, malformed CSV."""

import math

import pytest

from driftgate.data import read_csv_columns
from driftgate.gate import GateConfig, evaluate_gate

STABLE = {"features": [{
    "name": "age", "psi": 0.02, "severity": "stable",
    "missing_rate_delta": 0.0, "ks_p_value": 0.40,
}]}


def test_gate_config_rejects_nonsense_limits():
    with pytest.raises(ValueError):
        GateConfig(champion_margin=-0.1)
    with pytest.raises(ValueError):
        GateConfig(min_ks_p_value=1.5)
    with pytest.raises(ValueError):
        GateConfig(min_ks_p_value=-0.1)
    with pytest.raises(ValueError):
        GateConfig(max_psi=math.nan)
    with pytest.raises(ValueError):
        GateConfig(min_metrics={"accuracy": math.inf})


def test_nan_candidate_metric_blocks_promotion():
    decision = evaluate_gate(
        {"accuracy": math.nan}, drift=STABLE,
        config=GateConfig(min_metrics={"accuracy": 0.90}),
    )
    assert not decision.passed
    assert decision.failures[0].name == "metric:accuracy"


def test_empty_drift_report_blocks_promotion():
    decision = evaluate_gate({"accuracy": 0.95}, drift={"features": []})
    assert not decision.passed


def test_ks_floor_blocks_when_configured():
    decision = evaluate_gate(
        {"accuracy": 0.95}, drift=STABLE,
        config=GateConfig(min_ks_p_value=0.50),
    )
    assert not decision.passed
    assert any(c.name == "drift:ks-p-value" for c in decision.failures)


def test_ks_floor_ignored_by_default():
    decision = evaluate_gate({"accuracy": 0.95}, drift=STABLE)
    assert decision.passed


def test_csv_duplicate_header_rejected(tmp_path):
    path = tmp_path / "dup.csv"
    path.write_text("age,age\n1,2\n3,4\n")
    with pytest.raises(ValueError):
        read_csv_columns(path)


def test_csv_ragged_row_rejected(tmp_path):
    path = tmp_path / "ragged.csv"
    path.write_text("age,income\n1,2,3\n")
    with pytest.raises(ValueError):
        read_csv_columns(path)


def test_csv_short_row_reads_as_missing(tmp_path):
    path = tmp_path / "short.csv"
    path.write_text("age,income\n1\n2,5\n")
    columns = read_csv_columns(path)
    assert columns["income"] == [None, 5.0]
