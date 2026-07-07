from __future__ import annotations

import os
from pathlib import Path
import webbrowser

import pytest

from risk_data_tests.config import ROOT_DIR, Settings, get_settings
from risk_data_tests.output_cleanup import clean_generated_outputs


REPORT_PATH = ROOT_DIR / "reports" / "latest.html"


def pytest_configure(config: pytest.Config) -> None:
    clean_generated_outputs()


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config: pytest.Config) -> None:
    open_latest_report()


def open_latest_report() -> None:
    if os.getenv("OPEN_TEST_REPORT", "true").strip().lower() in {"0", "false", "no", "off"}:
        return
    if REPORT_PATH.exists():
        webbrowser.open_new_tab(REPORT_PATH.as_uri())


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def artifacts_dir() -> Path:
    path = ROOT_DIR / "artifacts"
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture(scope="session")
def business_date(settings: Settings) -> str:
    if not settings.business_date:
        pytest.skip("BUSINESS_DATE is not configured.")
    return settings.business_date
