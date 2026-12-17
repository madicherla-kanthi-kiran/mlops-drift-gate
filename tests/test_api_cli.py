import json
import random
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from driftgate.api import DriftGateService, make_handler
from driftgate.cli import main
from driftgate.data import read_csv_columns
from driftgate.report import build_evaluation_report, write_report


def gauss(seed, n, mu=0.0):
    rng = random.Random(seed)
    return [rng.gauss(mu, 1.0) for _ in range(n)]


def write_csv(path, columns):
    names = list(columns)
    rows = zip(*(columns[name] for name in names))
    lines = [",".join(names)]
    lines += [",".join(str(v) for v in row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture()
def datasets(tmp_path):
    ref, cur = tmp_path / "ref.csv", tmp_path / "cur.csv"
    write_csv(ref, {"age": gauss(1, 1500, mu=40), "city": ["hyd"] * 1500})
    write_csv(cur, {"age": gauss(2, 1500, mu=40), "city": ["hyd"] * 1500})
    return ref, cur


def test_csv_type_inference(datasets):
    columns = read_csv_columns(datasets[0])
    assert all(isinstance(v, float) for v in columns["age"])
    assert set(columns["city"]) == {"hyd"}


def test_cli_drift_and_evaluate(datasets, tmp_path, capsys):
    ref, cur = datasets
    out = tmp_path / "report.json"
    assert main(["drift", "--reference", str(ref), "--current", str(cur)]) == 0
    capsys.readouterr()
    code = main(["evaluate", "--reference", str(ref), "--current", str(cur),
                 "--name", "churn", "--version", "1.0.0",
                 "--metric", "accuracy=0.93", "--min-metric", "accuracy=0.90",
                 "--out", str(out)])
    assert code == 0
    report = json.loads(out.read_text())
    assert report["decision"] == "promote"
    assert report["drift"]["severity"] == "stable"
    assert report["gate"]["passed"] is True


def test_cli_register_promote_flow(datasets, tmp_path, capsys):
    ref, cur = datasets
    registry = str(tmp_path / "registry.json")
    assert main(["register", "--registry", registry, "--name", "churn",
                 "--version", "1.0.0", "--metric", "accuracy=0.93"]) == 0
    code = main(["promote", "--registry", registry, "--name", "churn",
                 "--version", "1.0.0", "--reference", str(ref),
                 "--current", str(cur), "--min-metric", "accuracy=0.90"])
    assert code == 0
    capsys.readouterr()
    assert main(["list", "--registry", registry, "--stage", "production"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [m["version"] for m in listed] == ["1.0.0"]


def test_cli_gate_rejection_exit_code(datasets, tmp_path, capsys):
    ref, _ = datasets
    drifted = tmp_path / "drifted.csv"
    write_csv(drifted, {"age": gauss(9, 1500, mu=80), "city": ["hyd"] * 1500})
    code = main(["evaluate", "--reference", str(ref), "--current", str(drifted),
                 "--metric", "accuracy=0.99", "--min-metric", "accuracy=0.90"])
    capsys.readouterr()
    assert code == 2


def test_report_round_trip(tmp_path):
    report = build_evaluation_report("churn", "1.0.0", {"accuracy": 0.9})
    assert report["decision"] == "not-evaluated"
    path = write_report(report, tmp_path / "r.json")
    assert json.loads(path.read_text())["model"]["name"] == "churn"


def test_service_health_and_evaluate(tmp_path):
    service = DriftGateService(tmp_path / "registry.json")
    assert service.health() == {"status": "ok", "models": 0, "in_production": 0}
    report = service.evaluate({
        "reference": {"x": gauss(1, 1000)},
        "current": {"x": gauss(2, 1000)},
        "metrics": {"accuracy": 0.95},
        "min_metrics": {"accuracy": 0.90},
    })
    assert report["decision"] == "promote"
    with pytest.raises(ValueError):
        service.evaluate({"reference": {"x": [1.0]}})


def test_http_health_and_evaluate(tmp_path):
    service = DriftGateService(tmp_path / "registry.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/health", timeout=5) as response:
            assert json.loads(response.read())["status"] == "ok"
        payload = json.dumps({
            "reference": {"x": gauss(1, 500)},
            "current": {"x": gauss(2, 500, mu=3.0)},
            "metrics": {"accuracy": 0.99},
            "min_metrics": {"accuracy": 0.90},
        }).encode()
        request = urllib.request.Request(
            base + "/evaluate", data=payload,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            report = json.loads(response.read())
        assert report["decision"] == "hold"
        assert report["drift"]["severity"] == "critical"
    finally:
        server.shutdown()
        thread.join(timeout=5)
