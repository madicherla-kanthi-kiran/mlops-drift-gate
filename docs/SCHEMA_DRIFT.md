# Schema drift

Distribution drift (PSI/KS/JS) assumes the reference and current
datasets have the same shape. In production the shape usually breaks
first, and it breaks silently: a renamed column simply disappears
from the drift report instead of failing it.

`driftgate.schema.check_schema_drift` compares structure before
statistics:

| Check | Severity |
|---|---|
| Reference column missing in current | critical |
| Column type flipped (numeric ↔ categorical) | critical |
| Unseen-category rate above `max_unseen_category_rate` (default 5%) | critical |
| Out-of-reference-range rate above `max_out_of_range_rate` (default 5%) | critical |
| Extra column in current | warning (critical with `extra_columns_critical`) |
| Any unseen category / out-of-range value below the rate limit | warning |
| Column became constant | warning |

Rates are fractions of the current column's non-missing values;
missing values never count as unseen or out-of-range.

## CLI

```bash
python -m driftgate schema \
  --reference examples/reference.csv --current examples/current.csv
# exit 0 = ok/warning, exit 2 = critical (CI fails), exit 1 = data error
python -m driftgate schema --reference ref.csv --current cur.csv \
  --max-unseen-rate 0.01 --extra-columns-critical --out schema.json
```

On the bundled examples the report is `warning` (a small share of
`age` values fall just outside the reference range) and exits 0.

## Python

```python
from driftgate import SchemaConfig, check_schema_drift

report = check_schema_drift(reference_columns, current_columns,
                            SchemaConfig(max_unseen_category_rate=0.01))
if not report.passed:
    raise SystemExit(report.to_dict())
```

## Limits

- Type is inferred per column (all-numeric vs categorical), matching
  `data.py`; a numeric column with one stray text value reads as
  categorical and is flagged as a type flip — that is intentional,
  since that is exactly the upstream break to catch.
- Out-of-range uses the reference min/max, so a legitimately growing
  feature (e.g. account age) will warn; raise the rate limit or
  widen the reference window for such features.
