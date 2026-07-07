from __future__ import annotations

from datetime import datetime

import pytest

from risk_data_tests.alert_daily_monitoring import STATUSES, compare_status
from risk_data_tests.config import ROOT_DIR, get_alert_daily_monitoring_settings


@pytest.mark.e2e
def test_alert_daily_monitoring_api_matches_safu_test_db() -> None:
    settings = get_alert_daily_monitoring_settings()
    if not settings.has_db_credentials:
        pytest.skip(
            "Safu test DB env is not configured. Required: "
            "SAFU_TEST_DB_HOST, SAFU_TEST_DB_USER, SAFU_TEST_DB_PASSWORD."
        )
    if not settings.storage_state.exists():
        pytest.skip(f"Safurisk storage state does not exist: {settings.storage_state}")

    output_dir = ROOT_DIR / "reports" / f"alert-daily-monitoring-pytest-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    output_dir.mkdir(parents=True, exist_ok=True)

    results = [
        compare_status(
            settings=settings,
            status=status,
            output_dir=output_dir,
            page_size=settings.page_size,
            all_pages=True,
        )
        for status in STATUSES
    ]

    failures = [result for result in results if not result.passed]
    assert not failures, "Alert daily-monitoring API/DB diff exists: " + ", ".join(
        f"{result.status} diff={result.diff_count} file={result.diff_path}" for result in failures
    )
