"""CSV/JSON loading with per-column type inference."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Union

MISSING = {"", "na", "n/a", "null", "none", "nan"}


def _convert_column(values: list[str]) -> list[Any]:
    converted: list[Any] = []
    numeric = True
    for value in values:
        text = value.strip()
        if text.lower() in MISSING:
            converted.append(None)
            continue
        try:
            converted.append(float(text))
        except ValueError:
            numeric = False
            converted.append(text)
    if numeric:
        return converted
    # Mixed column: keep the original text so nothing is silently coerced.
    return [None if v.strip().lower() in MISSING else v.strip() for v in values]


def read_csv_columns(path: Union[str, Path]) -> dict[str, list[Any]]:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path} has no header row")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            # DictReader would silently merge duplicate columns, and
            # drift would then be measured on half the data.
            raise ValueError(f"{path} has duplicate column names")
        columns: dict[str, list[str]] = {name: [] for name in reader.fieldnames}
        for row in reader:
            if None in row:
                raise ValueError(f"{path} has a row with more fields than the header")
            for name in reader.fieldnames:
                columns[name].append(row.get(name) or "")
    if not any(columns.values()):
        raise ValueError(f"{path} has no data rows")
    return {name: _convert_column(values) for name, values in columns.items()}


def read_json(path: Union[str, Path]) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))
