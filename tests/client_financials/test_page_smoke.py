from __future__ import annotations

import pytest

from risk_data_tests.browser import SafuriskBrowserSession
from risk_data_tests.collectors.client_financials import ClientFinancialsCollector
from risk_data_tests.config import Settings


@pytest.mark.e2e
def test_client_financials_page_contains_core_fields(settings: Settings) -> None:
    if not settings.storage_state.exists() and not settings.has_web_credentials:
        pytest.skip("No storage state or SAFURISK_USER/SAFURISK_PASSWORD configured.")
    if (
        not settings.storage_state.exists()
        and settings.has_web_credentials
        and not settings.totp_secret
        and not settings.totp_code
    ):
        pytest.skip("MFA is required, but SAFURISK_TOTP_SECRET or SAFURISK_TOTP_CODE is not configured.")

    with SafuriskBrowserSession(settings) as session:
        try:
            page = session.ensure_logged_in()
        except RuntimeError as exc:
            if "MFA is required" in str(exc):
                pytest.skip("MFA is required, but SAFURISK_TOTP_SECRET or SAFURISK_TOTP_CODE is not configured.")
            raise
        collector = ClientFinancialsCollector(page=page, base_url=settings.base_url)
        df = collector.collect_visible_table_dataframe()

    raw_text = df.iloc[0]["raw_text"]
    for field in ["Client Financials", "LOGIN", "EQUITY", "CREDIT", "PNL", "DEPOSIT", "WITHDRAW"]:
        assert field in raw_text
