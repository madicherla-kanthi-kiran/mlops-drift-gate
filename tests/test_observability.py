"""Observability: offline by default, redaction, JSONL persistence."""

import json

from driftgate.observability import EventReporter, redact


def test_default_is_offline_and_buffers():
    reporter = EventReporter(_from_env=False)
    assert reporter.offline
    event = reporter.emit("gate_decision", model="churn", promoted=True)
    assert event["type"] == "gate_decision"
    assert reporter.summary()["buffered"] == 1
    assert reporter.summary()["forwarded"] == 0


def test_secret_fields_redacted_recursively():
    assert redact({"api_key": "x", "nested": {"auth_token": "y"}, "psi": 0.2}) == {
        "api_key": "[redacted]",
        "nested": {"auth_token": "[redacted]"},
        "psi": 0.2,
    }
    reporter = EventReporter(_from_env=False)
    event = reporter.emit("run", sentry_dsn="https://secret@example.invalid/1")
    assert "secret" not in json.dumps(event)


def test_jsonl_log_roundtrip(tmp_path):
    log = tmp_path / "events.jsonl"
    reporter = EventReporter(log_path=log)
    reporter.emit("drift_check", psi=0.31)
    reporter.emit("gate_decision", promoted=False)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert [r["type"] for r in rows] == ["drift_check", "gate_decision"]
    assert rows[0]["psi"] == 0.31


def test_transport_failure_never_raises():
    def broken(_event):
        raise ConnectionError("down")

    reporter = EventReporter(_from_env=False, transport=broken)
    reporter.emit("drift_check", psi=0.1)  # must not raise
    assert reporter.forward_failures == 1
    assert reporter.forwarded == 0
