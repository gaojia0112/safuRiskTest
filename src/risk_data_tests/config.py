from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parents[2]


def load_project_env() -> None:
    load_dotenv(ROOT_DIR / ".env")


def str_to_bool(value: str | None, default: bool = True) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    base_url: str
    username: str | None
    password: str | None = field(repr=False)
    totp_secret: str | None = field(repr=False)
    totp_code: str | None = field(repr=False)
    storage_state: Path
    headless: bool
    business_date: str | None
    business_timezone: str
    default_source: str

    @property
    def has_web_credentials(self) -> bool:
        return bool(self.username and self.password)


@dataclass(frozen=True)
class WebAppSettings:
    base_url: str
    username: str | None
    password: str | None = field(repr=False)
    totp_secret: str | None = field(repr=False)
    totp_code: str | None = field(repr=False)
    storage_state: Path
    headless: bool

    @property
    def has_credentials(self) -> bool:
        return bool(self.username and self.password)


@dataclass(frozen=True)
class AlertDailyMonitoringSettings:
    base_url: str
    storage_state: Path
    db_host: str | None
    db_port: int
    db_name: str
    db_user: str | None
    db_password: str | None = field(repr=False)
    page_size: int

    @property
    def has_db_credentials(self) -> bool:
        return bool(self.db_host and self.db_user and self.db_password)


def get_settings() -> Settings:
    load_project_env()
    storage_state = _resolve_project_path(
        _env_first("SAFURISK_TEST_STORAGE_STATE", "SAFURISK_STORAGE_STATE") or ".auth/storage.json"
    )

    return Settings(
        base_url=(
            _env_first("SAFURISK_TEST_BASE_URL", "SAFURISK_BASE_URL")
            or "https://mercury-test.mohicanstech.com"
        ).rstrip("/"),
        username=_env_first("SAFURISK_TEST_USER", "SAFURISK_USER") or None,
        password=_env_first("SAFURISK_TEST_PASSWORD", "SAFURISK_PASSWORD") or None,
        totp_secret=_env_first("SAFURISK_TEST_TOTP_SECRET", "SAFURISK_TOTP_SECRET") or None,
        totp_code=_env_first("SAFURISK_TEST_TOTP_CODE", "SAFURISK_TOTP_CODE") or None,
        storage_state=storage_state,
        headless=str_to_bool(os.getenv("HEADLESS"), default=True),
        business_date=os.getenv("BUSINESS_DATE") or None,
        business_timezone=os.getenv("BUSINESS_TIMEZONE", "Etc/GMT-3"),
        default_source=os.getenv("DEFAULT_SOURCE", "MT5 LIVE"),
    )


def get_safurisk_account_settings() -> WebAppSettings:
    load_project_env()
    return WebAppSettings(
        base_url=(
            _env_first("SAFURISK_PROD_BASE_URL", "SAFURISK_ACCOUNT_BASE_URL")
            or "https://safurisk.com"
        ).rstrip("/"),
        username=_env_first("SAFURISK_PROD_USER", "SAFURISK_ACCOUNT_USER", "SAFURISK_USER") or None,
        password=_env_first("SAFURISK_PROD_PASSWORD", "SAFURISK_ACCOUNT_PASSWORD", "SAFURISK_PASSWORD") or None,
        totp_secret=(
            _env_first("SAFURISK_PROD_TOTP_SECRET", "SAFURISK_ACCOUNT_TOTP_SECRET", "SAFURISK_TOTP_SECRET")
            or None
        ),
        totp_code=_env_first("SAFURISK_PROD_TOTP_CODE", "SAFURISK_ACCOUNT_TOTP_CODE", "SAFURISK_TOTP_CODE") or None,
        storage_state=_resolve_project_path(
            _env_first("SAFURISK_PROD_STORAGE_STATE", "SAFURISK_ACCOUNT_STORAGE_STATE")
            or ".auth/safurisk-prod.json"
        ),
        headless=str_to_bool(os.getenv("HEADLESS"), default=True),
    )


def get_riskhub_settings() -> WebAppSettings:
    load_project_env()
    return WebAppSettings(
        base_url=os.getenv("RISKHUB_BASE_URL", "https://riskhub-mh.sigmarisk.com.au").rstrip("/"),
        username=os.getenv("RISKHUB_USER") or None,
        password=os.getenv("RISKHUB_PASSWORD") or None,
        totp_secret=os.getenv("RISKHUB_TOTP_SECRET") or None,
        totp_code=os.getenv("RISKHUB_TOTP_CODE") or None,
        storage_state=_resolve_project_path(os.getenv("RISKHUB_STORAGE_STATE", ".auth/riskhub.json")),
        headless=str_to_bool(os.getenv("HEADLESS"), default=True),
    )


def get_alert_daily_monitoring_settings() -> AlertDailyMonitoringSettings:
    load_project_env()
    return AlertDailyMonitoringSettings(
        base_url=(
            _env_first("SAFURISK_TEST_BASE_URL", "SAFURISK_BASE_URL")
            or "https://mercury-test.mohicanstech.com"
        ).rstrip("/"),
        storage_state=_resolve_project_path(
            _env_first("SAFURISK_TEST_STORAGE_STATE", "SAFURISK_STORAGE_STATE") or ".auth/storage.json"
        ),
        db_host=os.getenv("SAFU_TEST_DB_HOST") or None,
        db_port=int(os.getenv("SAFU_TEST_DB_PORT", "5432")),
        db_name=os.getenv("SAFU_TEST_DB_NAME", "postgres"),
        db_user=os.getenv("SAFU_TEST_DB_USER") or None,
        db_password=os.getenv("SAFU_TEST_DB_PASSWORD") or None,
        page_size=int(os.getenv("ALERT_DAILY_MONITORING_PAGE_SIZE", "50")),
    )


def _resolve_project_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = ROOT_DIR / path
    return path


def _env_first(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value:
            return _resolve_env_reference(value)
    return None


def _resolve_env_reference(value: str) -> str:
    if value.startswith("${") and value.endswith("}"):
        return os.getenv(value[2:-1], value)
    return value
