from __future__ import annotations

import json
from datetime import datetime
from time import perf_counter
from typing import Any
from uuid import uuid4

import httpx
import psycopg
from psycopg.rows import dict_row

from app.core.config import settings
from app.services.auth_state import BrowserStorageState


STATUSES = ("monitoring", "non_risk", "resolved")
API_PATH = "/api/risk-alert/cases"
AUTH_TOKEN_KEY = "AUTH_AhF5PuH9Z"
AUTH_USER_KEY = "USER_N6W6EDBZ"
REFRESH_TOKEN_KEY = "refresh_token"
FINGERPRINT_KEY = "YnJvd3Nlcl9maW5nZXJwcmludA=="
TOKEN_EXPIRED_CODES = {10002, "10002"}

COMPARE_FIELDS = [
    "last_trigger_at",
    "login",
    "case_number",
    "name",
    "source",
    "first_trigger_at",
    "rule_name",
]

SQL = """
select
    to_char(c.last_trigger_at at time zone 'Etc/GMT-3', 'YYYY-MM-DD HH24:MI:SS') as last_trigger_at,
    c.login as login,
    c.id as case_number,
    c.name as name,
    c.title as title,
    to_char(c.first_trigger_at at time zone 'Etc/GMT-3', 'YYYY-MM-DD HH24:MI:SS') as first_trigger_at,
    coalesce(r.name, c.title, c.rule_id::text) as rule_name,
    c.ai_context_json as ai_context_json
from t_risk_alert_case c
left join t_risk_alert_rule r
  on r.id = c.rule_id
and r.is_deleted = 0
where c.status = %s
order by
    c.last_trigger_at desc nulls last,
    c.id desc
"""


async def run_safu_alter_compare(statuses: list[str] | None = None) -> dict[str, Any]:
    requested_statuses = tuple(statuses or STATUSES)
    _validate_statuses(requested_statuses)
    _validate_db_config()

    started = datetime.utcnow()
    started_clock = perf_counter()
    status_results = []
    for status in requested_statuses:
        status_results.append(await compare_status(status))

    total_diff = sum(item["diff_count"] for item in status_results)
    finished = datetime.utcnow()
    return {
        "run_id": f"safu_alter_{uuid4().hex[:16]}",
        "module": "Safu Alter",
        "status": "PASS" if total_diff == 0 else "FAIL",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": int((perf_counter() - started_clock) * 1000),
        "api_url": f"{settings.safurisk_test_base_url}{API_PATH}",
        "db_label": "Database",
        "total_api_rows": sum(item["api_count"] for item in status_results),
        "total_db_rows": sum(item["db_count"] for item in status_results),
        "total_diff_rows": total_diff,
        "compare_fields": COMPARE_FIELDS,
        "statuses": status_results,
    }


async def compare_status(status: str) -> dict[str, Any]:
    api_rows = await fetch_api_cases(status)
    db_rows = fetch_db_cases(status)
    api_by_id = {row["case_number"]: row for row in (normalize_api_row(row) for row in api_rows)}
    db_by_id = {row["case_number"]: row for row in (normalize_db_row(row) for row in db_rows)}
    diffs = compare_rows(api_by_id, db_by_id)
    return {
        "status": status,
        "result": "PASS" if not diffs else "FAIL",
        "api_count": len(api_by_id),
        "db_count": len(db_by_id),
        "diff_count": len(diffs),
        "cases": compare_case_results(status, api_by_id, db_by_id, diffs),
        "diffs": diffs[:200],
    }


async def fetch_api_cases(status: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    page = 1
    page_size = settings.alert_daily_monitoring_page_size
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        while True:
            payload = await get_api_json(
                client,
                params={"page": page, "page_size": page_size, "status": status},
            )
            if payload.get("code") not in {200, "200"}:
                raise ValueError(f"Safurisk API returned code={payload.get('code')}: {payload.get('message')}")
            page_rows = extract_api_list(payload)
            rows.extend(page_rows)
            if len(page_rows) < page_size:
                return rows
            page += 1


async def get_api_json(client: httpx.AsyncClient, params: dict[str, Any]) -> dict[str, Any]:
    response = await client.get(
        f"{settings.safurisk_test_base_url}{API_PATH}",
        params=params,
        headers=auth_headers(),
    )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") in TOKEN_EXPIRED_CODES:
        if await refresh_safurisk_token(client):
            response = await client.get(
                f"{settings.safurisk_test_base_url}{API_PATH}",
                params=params,
                headers=auth_headers(),
            )
            response.raise_for_status()
            payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Safurisk API response is not a JSON object")
    return payload


async def refresh_safurisk_token(client: httpx.AsyncClient) -> bool:
    storage = BrowserStorageState(settings.safurisk_test_storage_state_path)
    local_storage = storage.local_storage_for_origin(settings.safurisk_test_base_url)
    refresh_token = local_storage.get(REFRESH_TOKEN_KEY)
    if not refresh_token:
        return False

    headers = {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "origin": settings.safurisk_test_base_url,
        "referer": f"{settings.safurisk_test_base_url}/alert/daily-monitoring",
        "user-agent": "RiskDataMonitor/SafuAlter",
    }
    fingerprint = local_storage.get(FINGERPRINT_KEY)
    if fingerprint:
        headers["x-device-fingerprint"] = fingerprint

    response = await client.post(
        f"{settings.safurisk_test_base_url}/api/auth/refresh",
        json={"refreshToken": refresh_token},
        headers=headers,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("code") not in {200, "200"}:
        return False
    auth_data = payload.get("data")
    if not isinstance(auth_data, dict):
        return False

    updates: dict[str, str] = {}
    if auth_data.get("token"):
        updates[AUTH_TOKEN_KEY] = str(auth_data["token"])
    if auth_data.get("refreshToken"):
        updates[REFRESH_TOKEN_KEY] = str(auth_data["refreshToken"])
    if auth_data.get("user") is not None:
        updates[AUTH_USER_KEY] = json.dumps(auth_data["user"], ensure_ascii=False)
    if not updates:
        return False
    storage.update_local_storage_for_origin(settings.safurisk_test_base_url, updates)
    storage.save()
    return True


def fetch_db_cases(status: str) -> list[dict[str, Any]]:
    with psycopg.connect(
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
        row_factory=dict_row,
        connect_timeout=20,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(SQL, (status,))
            return [dict(row) for row in cursor.fetchall()]


def auth_headers() -> dict[str, str]:
    storage = BrowserStorageState(settings.safurisk_test_storage_state_path)
    local_storage = storage.local_storage_for_origin(settings.safurisk_test_base_url)
    token = local_storage.get(AUTH_TOKEN_KEY)
    if not token:
        raise ValueError(f"Safurisk test auth token not found: {settings.safurisk_test_storage_state_path}")
    headers = {
        "accept": "application/json, text/plain, */*",
        "authorization": token if token.lower().startswith("bearer ") else f"Bearer {token}",
        "content-type": "application/json",
        "referer": f"{settings.safurisk_test_base_url}/alert/daily-monitoring",
        "user-agent": "RiskDataMonitor/SafuAlter",
    }
    fingerprint = local_storage.get(FINGERPRINT_KEY)
    if fingerprint:
        headers["x-device-fingerprint"] = fingerprint
    return headers


def extract_api_list(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data") or {}
    rows = data.get("list") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Safurisk API response data.list is not a list")
    return [row for row in rows if isinstance(row, dict)]


def normalize_api_row(row: dict[str, Any]) -> dict[str, Any]:
    context = json_object(row.get("ai_context_json"))
    account = context.get("account") if isinstance(context.get("account"), dict) else {}
    return {
        "last_trigger_at": text(row.get("last_trigger_at")),
        "login": int_or_none(row.get("login")),
        "case_number": int_or_none(row.get("id")),
        "name": text(row.get("name")),
        "source": first_text(account.get("source"), parse_source_from_title(row.get("title") or context.get("title"))),
        "first_trigger_at": text(row.get("first_trigger_at")),
        "rule_name": text(row.get("rule_name")),
    }


def normalize_db_row(row: dict[str, Any]) -> dict[str, Any]:
    context = json_object(row.get("ai_context_json"))
    account = context.get("account") if isinstance(context.get("account"), dict) else {}
    return {
        "last_trigger_at": text(row.get("last_trigger_at")),
        "login": int_or_none(row.get("login")),
        "case_number": int_or_none(row.get("case_number")),
        "name": text(row.get("name")),
        "source": first_text(account.get("source"), parse_source_from_title(row.get("title") or context.get("title"))),
        "first_trigger_at": text(row.get("first_trigger_at")),
        "rule_name": text(row.get("rule_name")),
    }


def compare_rows(api_by_id: dict[Any, dict[str, Any]], db_by_id: dict[Any, dict[str, Any]]) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for case_id in sorted(set(api_by_id) | set(db_by_id), reverse=True):
        api_row = api_by_id.get(case_id)
        db_row = db_by_id.get(case_id)
        if api_row is None or db_row is None:
            diffs.append(
                {
                    "case_id": case_id,
                    "field": "__row__",
                    "api": "missing" if api_row is None else "present",
                    "db": "missing" if db_row is None else "present",
                    "message": "row missing from one side",
                }
            )
            continue
        for field in COMPARE_FIELDS:
            api_value = api_row.get(field)
            db_value = db_row.get(field)
            if api_value == db_value:
                continue
            diffs.append(
                {
                    "case_id": case_id,
                    "field": field,
                    "api": api_value,
                    "db": db_value,
                    "message": "field mismatch",
                }
            )
    return diffs


def compare_case_results(
    status: str,
    api_by_id: dict[Any, dict[str, Any]],
    db_by_id: dict[Any, dict[str, Any]],
    diffs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    diff_counts: dict[Any, int] = {}
    diffs_by_case: dict[Any, list[dict[str, Any]]] = {}
    row_missing: set[Any] = set()
    for diff in diffs:
        case_id = diff.get("case_id")
        diff_counts[case_id] = diff_counts.get(case_id, 0) + 1
        diffs_by_case.setdefault(case_id, []).append(diff)
        if diff.get("field") == "__row__":
            row_missing.add(case_id)

    rows: list[dict[str, Any]] = []
    for case_id in sorted(set(api_by_id) | set(db_by_id), reverse=True):
        api_row = api_by_id.get(case_id)
        db_row = db_by_id.get(case_id)
        field_results = compare_case_fields(api_row, db_row)
        failed_fields = [field for field in field_results if field["result"] != "PASS"]
        row_diff_count = diff_counts.get(case_id, 0)
        diff_count = len(failed_fields)
        if not failed_fields:
            message = "通过"
        elif case_id in row_missing:
            message = "API / DB 缺失一侧数据"
        else:
            message = f"{diff_count} 个字段不一致"
        rows.append(
            {
                "status": status,
                "case_id": case_id,
                "result": "PASS" if diff_count == 0 else "FAIL",
                "diff_count": diff_count,
                "row_diff_count": row_diff_count,
                "diff_fields": [field["field"] for field in failed_fields],
                "fields": field_results,
                "diffs": diffs_by_case.get(case_id, []),
                "message": message,
            }
        )
    return rows


def compare_case_fields(api_row: dict[str, Any] | None, db_row: dict[str, Any] | None) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    for field in COMPARE_FIELDS:
        api_value = api_row.get(field) if api_row else None
        db_value = db_row.get(field) if db_row else None
        matched = api_row is not None and db_row is not None and api_value == db_value
        if matched:
            message = "通过"
        elif api_row is None:
            message = "API 缺失"
        elif db_row is None:
            message = "DB 缺失"
        else:
            message = "field mismatch"
        fields.append(
            {
                "field": field,
                "api": api_value,
                "db": db_value,
                "result": "PASS" if matched else "FAIL",
                "message": message,
            }
        )
    return fields


def stable_json(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def first_text(*values: Any) -> str:
    for value in values:
        result = text(value).strip()
        if result:
            return result
    return ""


def parse_source_from_title(value: Any) -> str:
    raw = text(value)
    if "MT4 LIVE" in raw:
        return "MT4 LIVE"
    if "MT5 LIVE" in raw:
        return "MT5 LIVE"
    return ""


def int_or_none(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    return int(value)


def _validate_statuses(statuses: tuple[str, ...]) -> None:
    invalid = [status for status in statuses if status not in STATUSES]
    if invalid:
        raise ValueError(f"Unsupported Safu Alter status: {invalid}")


def _validate_db_config() -> None:
    if not settings.safu_test_db_host or not settings.safu_test_db_user or not settings.safu_test_db_password:
        raise ValueError(
            "Safu Alter DB config missing. Required env: "
            "SAFU_TEST_DB_HOST, SAFU_TEST_DB_USER, SAFU_TEST_DB_PASSWORD."
        )
