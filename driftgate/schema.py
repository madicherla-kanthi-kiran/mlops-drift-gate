"""Schema drift: structural change between reference and current data.

Distribution drift (PSI/KS) assumes both datasets have the same shape.
In production the shape breaks first: a column is renamed or dropped,
a numeric field starts arriving as text, a new category appears, or
values land far outside the training range. Those failures are silent
in a PSI report — the feature simply disappears from it — so they get
their own check with its own verdict.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


@dataclass
class SchemaConfig:
    """Thresholds for schema-drift severity.

    Rates are fractions of the current column's non-missing values.
    """

    max_unseen_category_rate: float = 0.05
    max_out_of_range_rate: float = 0.05
    # Extra columns are usually harmless (a new logging field), so they
    # warn by default; set True to treat them as critical.
    extra_columns_critical: bool = False

    def __post_init__(self) -> None:
        for name in ("max_unseen_category_rate", "max_out_of_range_rate"):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be a finite rate in [0, 1]")


@dataclass
class ColumnSchema:
    name: str
    kind: str  # "numeric" | "categorical" | "empty"
    reference_kind: str
    type_changed: bool = False
    unseen_categories: list[str] = field(default_factory=list)
    unseen_category_rate: float = 0.0
    out_of_range_rate: float = 0.0
    became_constant: bool = False
    severity: str = "ok"  # ok | warning | critical

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "reference_kind": self.reference_kind,
            "type_changed": self.type_changed,
            "unseen_categories": self.unseen_categories,
            "unseen_category_rate": round(self.unseen_category_rate, 6),
            "out_of_range_rate": round(self.out_of_range_rate, 6),
            "became_constant": self.became_constant,
            "severity": self.severity,
        }


@dataclass
class SchemaReport:
    missing_columns: list[str]
    extra_columns: list[str]
    columns: list[ColumnSchema]
    severity: str  # ok | warning | critical

    @property
    def passed(self) -> bool:
        return self.severity != "critical"

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "passed": self.passed,
            "missing_columns": self.missing_columns,
            "extra_columns": self.extra_columns,
            "columns": [c.to_dict() for c in self.columns],
        }


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def _present(values: Sequence[Any]) -> list[Any]:
    return [v for v in values if not _is_missing(v)]


def _kind(values: Sequence[Any]) -> str:
    present = _present(values)
    if not present:
        return "empty"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool)
           for v in present):
        return "numeric"
    return "categorical"


def check_schema_drift(
    reference: Mapping[str, Sequence[Any]],
    current: Mapping[str, Sequence[Any]],
    config: SchemaConfig | None = None,
) -> SchemaReport:
    """Compare column structure of ``current`` against ``reference``.

    Critical: a reference column is missing, a column changed type
    (numeric <-> categorical), unseen categories or out-of-range
    values exceed their configured rates. Warning: extra columns
    (unless configured critical), any unseen category or out-of-range
    value below the rate limit, or a column that became constant.
    """
    config = config or SchemaConfig()
    missing = sorted(set(reference) - set(current))
    extra = sorted(set(current) - set(reference))
    columns: list[ColumnSchema] = []

    for name in sorted(set(reference) & set(current)):
        ref_values = _present(reference[name])
        cur_values = _present(current[name])
        ref_kind = _kind(reference[name])
        cur_kind = _kind(current[name])
        column = ColumnSchema(
            name=name,
            kind=cur_kind,
            reference_kind=ref_kind,
            type_changed=(
                ref_kind != "empty" and cur_kind != "empty"
                and ref_kind != cur_kind
            ),
            became_constant=(
                len({str(v) for v in ref_values}) > 1
                and len({str(v) for v in cur_values}) == 1
            ),
        )
        if ref_kind == "categorical" and cur_kind == "categorical" and cur_values:
            known = {str(v) for v in ref_values}
            unseen = [str(v) for v in cur_values if str(v) not in known]
            column.unseen_categories = sorted(set(unseen))
            column.unseen_category_rate = len(unseen) / len(cur_values)
        if ref_kind == "numeric" and cur_kind == "numeric" and cur_values:
            low = min(float(v) for v in ref_values)
            high = max(float(v) for v in ref_values)
            outside = sum(
                1 for v in cur_values if not low <= float(v) <= high
            )
            column.out_of_range_rate = outside / len(cur_values)

        if (
            column.type_changed
            or column.unseen_category_rate > config.max_unseen_category_rate
            or column.out_of_range_rate > config.max_out_of_range_rate
        ):
            column.severity = "critical"
        elif (
            column.unseen_categories
            or column.out_of_range_rate > 0
            or column.became_constant
        ):
            column.severity = "warning"
        columns.append(column)

    if missing or any(c.severity == "critical" for c in columns) or (
        extra and config.extra_columns_critical
    ):
        severity = "critical"
    elif extra or any(c.severity == "warning" for c in columns):
        severity = "warning"
    else:
        severity = "ok"
    return SchemaReport(
        missing_columns=missing,
        extra_columns=extra,
        columns=columns,
        severity=severity,
    )
