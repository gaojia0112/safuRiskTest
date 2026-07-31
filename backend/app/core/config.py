from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Risk Data Monitor"
    environment: str = "local"
    database_url: str = "postgresql+psycopg://monitor:monitor@postgres:5432/monitor"

    safurisk_base_url: str = "https://safurisk.com"
    safurisk_storage_state_path: Path = Path("/app/.auth/safurisk-prod.json")
    safurisk_test_base_url: str = "https://mercury-test.mohicanstech.com"
    safurisk_test_storage_state_path: Path = Path("/app/.auth/storage.json")
    safurisk_test_user: str | None = None
    safurisk_test_password: str | None = None
    riskhub_web_base_url: str = "https://riskhub-mh.sigmarisk.com.au"
    riskhub_api_base_url: str = "https://api-mh.sigmarisk.com.au"
    riskhub_storage_state_path: Path = Path("/app/.auth/riskhub.json")
    riskhub_user: str | None = None
    riskhub_password: str | None = None
    riskhub_broker: str = "086b901d2640f43cb4c80e043169132ac419b7fc36beca4de9ff66e7b048c422"
    safu_test_db_host: str | None = None
    safu_test_db_port: int = 5432
    safu_test_db_name: str = "postgres"
    safu_test_db_user: str | None = None
    safu_test_db_password: str | None = None
    crm_db_host: str | None = None
    crm_db_port: int = 5432
    crm_db_name: str = "crm"
    crm_db_user: str | None = None
    crm_db_password: str | None = None
    mt_db_host: str | None = None
    mt_db_port: int = 3306
    mt_db_user: str | None = None
    mt_db_password: str | None = None
    mt4_db_name: str = "mt4_report"
    mt5_db_name: str = "mt5_report"
    mysql_mt5_1_host: str | None = None
    mysql_mt5_1_port: int = 3306
    mysql_mt5_1_db: str | None = None
    mysql_mt5_1_user: str | None = None
    mysql_mt5_1_password: str | None = None
    alert_daily_monitoring_page_size: int = 50

    artifact_dir: Path = Path("/app/artifacts")
    host_artifact_dir: Path | None = None
    # Watchlist UI evidence is transient and is served back to the automation page.
    # Keep it outside the repository-backed artifact volume.
    watchlist_screenshot_dir: Path = Path("/tmp/risk-data-tests-watchlist-screenshots")

    request_timeout_seconds: int = 30

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
