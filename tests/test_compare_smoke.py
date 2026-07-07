from __future__ import annotations

from decimal import Decimal

import pandas as pd

from risk_data_tests.compare import FieldTolerance, compare_dataframes


def test_compare_dataframes_passes_within_tolerance() -> None:
    actual = pd.DataFrame(
        [
            {"business_date": "2026-06-24", "source": "MT5 LIVE", "login": 1001, "pnl": "10.005"},
        ]
    )
    expected = pd.DataFrame(
        [
            {"business_date": "2026-06-24", "source": "MT5 LIVE", "login": 1001, "pnl": "10.00"},
        ]
    )

    result = compare_dataframes(
        actual=actual,
        expected=expected,
        keys=["business_date", "source", "login"],
        tolerances=[FieldTolerance("pnl", Decimal("0.01"))],
    )

    assert result.passed


def test_compare_dataframes_reports_field_diff() -> None:
    actual = pd.DataFrame(
        [
            {"business_date": "2026-06-24", "source": "MT5 LIVE", "login": 1001, "pnl": "12.00"},
        ]
    )
    expected = pd.DataFrame(
        [
            {"business_date": "2026-06-24", "source": "MT5 LIVE", "login": 1001, "pnl": "10.00"},
        ]
    )

    result = compare_dataframes(
        actual=actual,
        expected=expected,
        keys=["business_date", "source", "login"],
        tolerances=[FieldTolerance("pnl", Decimal("0.01"))],
    )

    assert not result.passed
    assert result.diff.iloc[0]["field"] == "pnl"
    assert result.diff.iloc[0]["diff"] == Decimal("2.00")
