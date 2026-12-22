import json

import pytest

from driftgate import SchemaConfig, check_schema_drift
from driftgate.cli import main

REF = {
    "age": [20.0, 30.0, 40.0, 50.0],
    "city": ["hyd", "chn", "hyd", "blr"],
}


def test_identical_schema_is_ok():
    report = check_schema_drift(REF, dict(REF))
    assert report.severity == "ok"
    assert report.passed
    assert report.missing_columns == []
    assert report.extra_columns == []


def test_missing_column_is_critical():
    report = check_schema_drift(REF, {"age": [25.0, 35.0]})
    assert report.missing_columns == ["city"]
    assert report.severity == "critical"
    assert not report.passed


def test_extra_column_warns_by_default_and_can_be_critical():
    current = dict(REF, device=["a", "b", "a", "b"])
    assert check_schema_drift(REF, current).severity == "warning"
    strict = SchemaConfig(extra_columns_critical=True)
    assert check_schema_drift(REF, current, strict).severity == "critical"


def test_type_flip_is_critical():
    current = {"age": ["young", "old", "young", "old"], "city": REF["city"]}
    report = check_schema_drift(REF, current)
    age = next(c for c in report.columns if c.name == "age")
    assert age.type_changed
    assert age.severity == "critical"
    assert report.severity == "critical"


def test_unseen_category_rate_threshold():
    small = {"age": REF["age"], "city": ["hyd"] * 19 + ["del"]}
    report = check_schema_drift(REF, small)
    city = next(c for c in report.columns if c.name == "city")
    assert city.unseen_categories == ["del"]
    assert city.unseen_category_rate == pytest.approx(0.05)
    assert city.severity == "warning"  # at the limit, not over it

    large = {"age": REF["age"], "city": ["hyd", "del", "del", "del"]}
    report = check_schema_drift(REF, large)
    assert report.severity == "critical"


def test_out_of_range_rate():
    current = {"age": [25.0, 35.0, 45.0, 500.0], "city": REF["city"]}
    report = check_schema_drift(REF, current)
    age = next(c for c in report.columns if c.name == "age")
    assert age.out_of_range_rate == pytest.approx(0.25)
    assert age.severity == "critical"


def test_became_constant_warns():
    current = {"age": [30.0, 30.0, 30.0, 30.0], "city": REF["city"]}
    report = check_schema_drift(REF, current)
    age = next(c for c in report.columns if c.name == "age")
    assert age.became_constant
    assert report.severity == "warning"


def test_missing_values_do_not_count_as_unseen_or_out_of_range():
    current = {"age": [25.0, None, 35.0, None],
               "city": ["hyd", None, "chn", None]}
    report = check_schema_drift(REF, current)
    assert report.severity == "ok"


def test_config_rejects_invalid_rates():
    with pytest.raises(ValueError):
        SchemaConfig(max_unseen_category_rate=1.5)
    with pytest.raises(ValueError):
        SchemaConfig(max_out_of_range_rate=float("nan"))


def test_report_is_json_serialisable():
    payload = check_schema_drift(REF, {"age": [1.0]}).to_dict()
    assert json.loads(json.dumps(payload))["severity"] == "critical"


def test_cli_schema_exit_codes(tmp_path, capsys):
    ref = tmp_path / "ref.csv"
    cur = tmp_path / "cur.csv"
    ref.write_text("age,city\n20,hyd\n40,chn\n")
    cur.write_text("age\n25\n35\n")
    code = main(["schema", "--reference", str(ref), "--current", str(cur)])
    assert code == 2
    assert json.loads(capsys.readouterr().out)["missing_columns"] == ["city"]

    cur.write_text("age,city\n25,hyd\n35,chn\n")
    code = main(["schema", "--reference", str(ref), "--current", str(cur)])
    assert code == 0
