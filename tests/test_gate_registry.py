import random

import pytest

from driftgate.drift import detect_drift
from driftgate.gate import GateConfig, evaluate_gate
from driftgate.registry import ModelRegistry, RegistryError


def gauss(seed, n, mu=0.0):
    rng = random.Random(seed)
    return [rng.gauss(mu, 1.0) for _ in range(n)]


def stable_drift():
    return detect_drift({"x": gauss(1, 3000)}, {"x": gauss(2, 3000)})


def drifted():
    return detect_drift({"x": gauss(1, 3000)}, {"x": gauss(2, 3000, mu=2.0)})


def test_gate_passes_good_model_stable_data():
    decision = evaluate_gate({"accuracy": 0.93}, drift=stable_drift(),
                             config=GateConfig(min_metrics={"accuracy": 0.90}))
    assert decision.passed and not decision.failures


def test_gate_blocks_low_metric():
    decision = evaluate_gate({"accuracy": 0.85},
                             config=GateConfig(min_metrics={"accuracy": 0.90}))
    assert not decision.passed
    assert decision.failures[0].name == "metric:accuracy"


def test_gate_blocks_missing_metric():
    decision = evaluate_gate({}, config=GateConfig(min_metrics={"f1": 0.8}))
    assert not decision.passed


def test_gate_blocks_critical_drift_even_with_good_metric():
    decision = evaluate_gate({"accuracy": 0.99}, drift=drifted(),
                             config=GateConfig(min_metrics={"accuracy": 0.90}))
    assert not decision.passed
    names = {c.name for c in decision.failures}
    assert "drift:max-psi" in names and "drift:critical-features" in names


def test_gate_champion_margin():
    config = GateConfig(champion_metric="accuracy", champion_margin=0.01)
    assert not evaluate_gate({"accuracy": 0.905},
                             champion_metrics={"accuracy": 0.90},
                             config=config).passed
    assert evaluate_gate({"accuracy": 0.92},
                         champion_metrics={"accuracy": 0.90},
                         config=config).passed
    # No champion yet: first model only needs the metric present.
    assert evaluate_gate({"accuracy": 0.80}, config=config).passed


def test_registry_register_and_persist(tmp_path):
    path = tmp_path / "registry.json"
    registry = ModelRegistry(path)
    registry.register("churn", "1.0.0", {"accuracy": 0.91},
                      artifact_uri="s3://models/churn/1.0.0",
                      params={"trees": 300})
    reloaded = ModelRegistry(path)
    model = reloaded.get("churn", "1.0.0")
    assert model.stage == "candidate"
    assert model.params == {"trees": 300}
    assert reloaded.audit_log[0]["action"] == "register"


def test_registry_rejects_duplicate_and_bad_version(tmp_path):
    registry = ModelRegistry(tmp_path / "registry.json")
    registry.register("churn", "1.0.0", {"accuracy": 0.91})
    with pytest.raises(RegistryError):
        registry.register("churn", "1.0.0", {"accuracy": 0.92})
    with pytest.raises(RegistryError):
        registry.register("churn", "v2", {"accuracy": 0.92})


def test_promotion_replaces_champion_and_audits(tmp_path):
    registry = ModelRegistry(tmp_path / "registry.json")
    registry.register("churn", "1.0.0", {"accuracy": 0.90})
    registry.register("churn", "1.1.0", {"accuracy": 0.93})
    config = GateConfig(min_metrics={"accuracy": 0.88},
                        champion_metric="accuracy", champion_margin=0.01)
    decision, promoted = registry.promote("churn", "1.0.0",
                                          drift=stable_drift(), config=config)
    assert decision.passed and promoted.stage == "production"
    decision, promoted = registry.promote("churn", "1.1.0",
                                          drift=stable_drift(), config=config)
    assert decision.passed
    assert registry.champion("churn").version == "1.1.0"
    assert registry.get("churn", "1.0.0").stage == "archived"
    actions = [entry["action"] for entry in registry.audit_log]
    assert actions.count("promote") == 2 and "archive" in actions


def test_failed_promotion_changes_nothing_but_audit(tmp_path):
    registry = ModelRegistry(tmp_path / "registry.json")
    registry.register("churn", "2.0.0", {"accuracy": 0.99})
    decision, promoted = registry.promote(
        "churn", "2.0.0", drift=drifted(),
        config=GateConfig(min_metrics={"accuracy": 0.90}))
    assert not decision.passed and promoted is None
    assert registry.get("churn", "2.0.0").stage == "candidate"
    assert registry.champion("churn") is None
    assert registry.audit_log[-1]["action"] == "promote-rejected"
