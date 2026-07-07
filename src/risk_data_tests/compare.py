from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Iterable

import pandas as pd

from risk_data_tests.normalizers import to_decimal


@dataclass(frozen=True)
class FieldTolerance:
    field: str
    abs_tolerance: Decimal


@dataclass
class CompareResult:
    passed: bool
    diff: pd.DataFrame

    def assert_passed(self) -> None:
        if not self.passed:
            preview = self.diff.head(20).to_string(index=False)
            raise AssertionError(f"Data accuracy comparison failed:\n{preview}")

    def write_diff_csv(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.diff.to_csv(path, index=False, encoding="utf-8-sig")


def compare_dataframes(
    actual: pd.DataFrame,
    expected: pd.DataFrame,
    keys: Iterable[str],
    tolerances: Iterable[FieldTolerance],
) -> CompareResult:
    key_list = list(keys)
    tolerance_list = list(tolerances)
    _validate_columns(actual, key_list, "actual")
    _validate_columns(expected, key_list, "expected")

    actual_prefixed = actual.copy()
    expected_prefixed = expected.copy()

    fields = [tol.field for tol in tolerance_list]
    _validate_columns(actual_prefixed, fields, "actual")
    _validate_columns(expected_prefixed, fields, "expected")

    merged = actual_prefixed.merge(
        expected_prefixed,
        how="outer",
        on=key_list,
        suffixes=("_actual", "_expected"),
        indicator=True,
    )

    diffs: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        base = {key: row.get(key) for key in key_list}
        if row["_merge"] != "both":
            diffs.append({**base, "field": "__row__", "actual": row["_merge"], "expected": "both", "diff": None})
            continue

        for tol in tolerance_list:
            actual_value = to_decimal(row.get(f"{tol.field}_actual"))
            expected_value = to_decimal(row.get(f"{tol.field}_expected"))
            if actual_value is None and expected_value is None:
                continue
            if actual_value is None or expected_value is None:
                diffs.append(
                    {
                        **base,
                        "field": tol.field,
                        "actual": actual_value,
                        "expected": expected_value,
                        "diff": None,
                        "tolerance": tol.abs_tolerance,
                    }
                )
                continue
            diff = actual_value - expected_value
            if abs(diff) > tol.abs_tolerance:
                diffs.append(
                    {
                        **base,
                        "field": tol.field,
                        "actual": actual_value,
                        "expected": expected_value,
                        "diff": diff,
                        "tolerance": tol.abs_tolerance,
                    }
                )

    diff_df = pd.DataFrame(diffs)
    return CompareResult(passed=diff_df.empty, diff=diff_df)


def _validate_columns(df: pd.DataFrame, columns: Iterable[str], name: str) -> None:
    missing = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(f"{name} dataframe is missing columns: {missing}")
