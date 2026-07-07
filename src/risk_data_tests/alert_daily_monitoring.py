from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pandas as pd
import requests

from risk_data_tests.config import ROOT_DIR, AlertDailyMonitoringSettings, get_alert_daily_monitoring_settings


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
    "id",
    "name",
    "first_trigger_at",
    "rule_name",
    "trigger_count",
    "status",
    "mt",
    "case_key",
    "entity_type",
    "group_name",
    "book",
    "level",
    "rule_id",
    "rule_code",
    "ai_context_json",
]

SQL = """
select
    to_char(c.last_trigger_at at time zone 'Etc/GMT-3', 'YYYY-MM-DD HH24:MI:SS') as last_trigger_at,
    c.login as login,
    c.id as id,
    c.name as name,
    to_char(c.first_trigger_at at time zone 'Etc/GMT-3', 'YYYY-MM-DD HH24:MI:SS') as first_trigger_at,
    coalesce(r.name, c.title, c.rule_id::text) as rule_name,
    c.trigger_count as trigger_count,
    c.status as status,
    c.mt as mt,
    c.case_key as case_key,
    c.entity_type as entity_type,
    c.group_name as group_name,
    c.book as book,
    c.level as level,
    c.rule_id as rule_id,
    r.code as rule_code,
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


@dataclass(frozen=True)
class StatusCompareResult:
    status: str
    api_count: int
    db_count: int
    diff_count: int
    diff_path: Path

    @property
    def passed(self) -> bool:
        return self.diff_count == 0


def main() -> None:
    args = parse_args()
    settings = get_alert_daily_monitoring_settings()
    statuses = tuple(args.statuses or STATUSES)
    output_dir = ROOT_DIR / "reports" / f"alert-daily-monitoring-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[StatusCompareResult] = []
    for status in statuses:
      result = compare_status(
          settings=settings,
          status=status,
          output_dir=output_dir,
          page_size=args.page_size or settings.page_size,
          all_pages=not args.first_page_only,
      )
      results.append(result)

    report_path = write_report(output_dir, results, settings)
    print(f"Alert Daily Monitoring report: {report_path}")
    for result in results:
        outcome = "PASS" if result.passed else "FAIL"
        print(
            f"{outcome} {result.status}: api={result.api_count}, "
            f"db={result.db_count}, diff={result.diff_count}, diff={result.diff_path}"
        )

    if any(not result.passed for result in results):
        raise SystemExit(1)


def compare_status(
    settings: AlertDailyMonitoringSettings,
    status: str,
    output_dir: Path,
    page_size: int,
    all_pages: bool,
) -> StatusCompareResult:
    api_rows = fetch_api_cases(settings=settings, status=status, page_size=page_size, all_pages=all_pages)
    db_rows = fetch_db_cases(settings=settings, status=status)
    api_df = normalize_api_rows(api_rows)
    db_df = normalize_db_rows(db_rows)

    api_path = output_dir / f"{status}-api.csv"
    db_path = output_dir / f"{status}-db.csv"
    diff_path = output_dir / f"{status}-diff.csv"
    api_df.to_csv(api_path, index=False, encoding="utf-8-sig")
    db_df.to_csv(db_path, index=False, encoding="utf-8-sig")

    diff_df = compare_case_frames(api_df, db_df)
    diff_df.to_csv(diff_path, index=False, encoding="utf-8-sig")
    return StatusCompareResult(
        status=status,
        api_count=len(api_df),
        db_count=len(db_df),
        diff_count=len(diff_df),
        diff_path=diff_path,
    )


def fetch_api_cases(
    settings: AlertDailyMonitoringSettings,
    status: str,
    page_size: int,
    all_pages: bool,
) -> list[dict[str, Any]]:
    headers = auth_headers_from_storage(settings.storage_state)
    rows: list[dict[str, Any]] = []
    page = 1
    while True:
        query = urlencode({"page": page, "page_size": page_size, "status": status})
        url = f"{settings.base_url}{API_PATH}?{query}"
        payload = get_api_json(settings=settings, url=url, headers=headers)
        if payload.get("code") not in {200, "200"}:
            raise RuntimeError(f"Safurisk API returned code={payload.get('code')}: {payload.get('message')}")
        page_rows = extract_api_list(payload)
        rows.extend(page_rows)
        if not all_pages or len(page_rows) < page_size:
            return rows
        page += 1


def fetch_db_cases(settings: AlertDailyMonitoringSettings, status: str) -> list[dict[str, Any]]:
    if not settings.has_db_credentials:
        raise RuntimeError(
            "Missing Safu test DB env. Required: SAFU_TEST_DB_HOST, "
            "SAFU_TEST_DB_USER, SAFU_TEST_DB_PASSWORD."
        )

    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password,
        row_factory=dict_row,
        connect_timeout=20,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(SQL, (status,))
            return [dict(row) for row in cursor.fetchall()]


def normalize_api_rows(rows: list[dict[str, Any]]) -> pd.DataFrame:
    normalized = []
    for row in rows:
        normalized.append(
            {
                "last_trigger_at": text(row.get("last_trigger_at")),
                "login": int_or_none(row.get("login")),
                "id": int_or_none(row.get("id")),
                "name": text(row.get("name")),
                "first_trigger_at": text(row.get("first_trigger_at")),
                "rule_name": text(row.get("rule_name")),
                "trigger_count": int_or_none(row.get("trigger_count")),
                "status": text(row.get("status")),
                "mt": int_or_none(row.get("mt")),
                "case_key": text(row.get("case_key")),
                "entity_type": text(row.get("entity_type")),
                "group_name": text(row.get("group_name")),
                "book": text(row.get("book")),
                "level": int_or_none(row.get("level")),
                "rule_id": int_or_none(row.get("rule_id")),
                "rule_code": text(row.get("rule_code")),
                "ai_context_json": stable_json(row.get("ai_context_json")),
            }
        )
    return frame(normalized)


def normalize_db_rows(rows: list[dict[str, Any]]) -> pd.DataFrame:
    normalized = []
    for row in rows:
        normalized.append(
            {
                "last_trigger_at": text(row.get("last_trigger_at")),
                "login": int_or_none(row.get("login")),
                "id": int_or_none(row.get("id")),
                "name": text(row.get("name")),
                "first_trigger_at": text(row.get("first_trigger_at")),
                "rule_name": text(row.get("rule_name")),
                "trigger_count": int_or_none(row.get("trigger_count")),
                "status": text(row.get("status")),
                "mt": int_or_none(row.get("mt")),
                "case_key": text(row.get("case_key")),
                "entity_type": text(row.get("entity_type")),
                "group_name": text(row.get("group_name")),
                "book": text(row.get("book")),
                "level": int_or_none(row.get("level")),
                "rule_id": int_or_none(row.get("rule_id")),
                "rule_code": text(row.get("rule_code")),
                "ai_context_json": stable_json(row.get("ai_context_json")),
            }
        )
    return frame(normalized)


def compare_case_frames(api_df: pd.DataFrame, db_df: pd.DataFrame) -> pd.DataFrame:
    key = "id"
    merged = api_df.merge(db_df, how="outer", on=key, suffixes=("_api", "_db"), indicator=True)
    diffs: list[dict[str, Any]] = []
    for _, row in merged.iterrows():
        case_id = row.get(key)
        if row["_merge"] != "both":
            diffs.append(
                {
                    "case_id": case_id,
                    "field": "__row__",
                    "api": row["_merge"] if row["_merge"] == "left_only" else None,
                    "db": row["_merge"] if row["_merge"] == "right_only" else None,
                    "message": "row missing from one side",
                }
            )
            continue
        for field_name in COMPARE_FIELDS:
            if field_name == key:
                continue
            api_value = row.get(f"{field_name}_api")
            db_value = row.get(f"{field_name}_db")
            if values_equal(api_value, db_value):
                continue
            diffs.append(
                {
                    "case_id": case_id,
                    "field": field_name,
                    "api": api_value,
                    "db": db_value,
                    "message": "field mismatch",
                }
            )
    return pd.DataFrame(diffs, columns=["case_id", "field", "api", "db", "message"])


def write_report(output_dir: Path, results: list[StatusCompareResult], settings: AlertDailyMonitoringSettings) -> Path:
    report_path = output_dir / "report.md"
    total_diff = sum(result.diff_count for result in results)
    lines = [
        "# Alert Daily Monitoring 自动化测试报告",
        "",
        f"- 执行时间: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- HTTP: `{settings.base_url}{API_PATH}`",
        f"- DB: `{settings.db_host or '-'}:{settings.db_port}/{settings.db_name}`",
        f"- 结果: `{'PASS' if total_diff == 0 else 'FAIL'}`",
        "",
        "| Status | API Rows | DB Rows | Diff Rows | Result | Diff File |",
        "|---|---:|---:|---:|---|---|",
    ]
    for result in results:
        lines.append(
            f"| `{result.status}` | {result.api_count} | {result.db_count} | {result.diff_count} | "
            f"{'PASS' if result.passed else 'FAIL'} | `{result.diff_path.name}` |"
        )
    lines.extend(
        [
            "",
            "## 校验字段",
            "",
            ", ".join(f"`{field}`" for field in COMPARE_FIELDS),
            "",
            "## 判定规则",
            "",
            "- API 和 DB 以 `id` 作为 case 主键对齐。",
            "- 任一侧缺失 case 判定为失败。",
            "- 字段值标准化后不一致判定为失败。",
            "- `ai_context_json` 会按 JSON key 排序后再比较，避免 key 顺序造成误报。",
        ]
    )
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def auth_headers_from_storage(storage_path: Path) -> dict[str, str]:
    if not storage_path.exists():
        raise RuntimeError(f"Safurisk storage state does not exist: {storage_path}")
    data = json.loads(storage_path.read_text(encoding="utf-8"))
    local_storage = {}
    for origin in data.get("origins", []):
        for item in origin.get("localStorage", []):
            name = item.get("name")
            if name:
                local_storage[str(name)] = str(item.get("value") or "")

    token = local_storage.get(AUTH_TOKEN_KEY)
    if not token:
        raise RuntimeError(f"Safurisk auth token was not found in storage state: {storage_path}")

    headers = {
        "accept": "application/json, text/plain, */*",
        "authorization": token if token.lower().startswith("bearer ") else f"Bearer {token}",
        "content-type": "application/json",
        "referer": "https://mercury-test.mohicanstech.com/alert/daily-monitoring",
        "user-agent": "RiskDataTests/alert-daily-monitoring",
    }
    fingerprint = local_storage.get(FINGERPRINT_KEY)
    if fingerprint:
        headers["x-device-fingerprint"] = fingerprint
    return headers


def get_api_json(settings: AlertDailyMonitoringSettings, url: str, headers: dict[str, str]) -> dict[str, Any]:
    response = requests.get(url, headers=headers, timeout=45)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") in TOKEN_EXPIRED_CODES:
        if refresh_safurisk_token(settings):
            refreshed_headers = auth_headers_from_storage(settings.storage_state)
            response = requests.get(url, headers=refreshed_headers, timeout=45)
            response.raise_for_status()
            payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Safurisk API response is not a JSON object")
    return payload


def refresh_safurisk_token(settings: AlertDailyMonitoringSettings) -> bool:
    storage = load_storage_state(settings.storage_state)
    local_storage = local_storage_for_origin(storage, settings.base_url)
    refresh_token = local_storage.get(REFRESH_TOKEN_KEY)
    if not refresh_token:
        return False

    fingerprint = local_storage.get(FINGERPRINT_KEY)
    headers = {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "origin": settings.base_url,
        "referer": f"{settings.base_url}/alert/daily-monitoring",
        "user-agent": "RiskDataTests/alert-daily-monitoring",
    }
    if fingerprint:
        headers["x-device-fingerprint"] = fingerprint

    response = requests.post(
        f"{settings.base_url}/api/auth/refresh",
        json={"refreshToken": refresh_token},
        headers=headers,
        timeout=45,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("code") not in {200, "200"}:
        return False
    auth_data = payload.get("data")
    if not isinstance(auth_data, dict):
        return False

    if auth_data.get("token"):
        local_storage[AUTH_TOKEN_KEY] = str(auth_data["token"])
    if auth_data.get("refreshToken"):
        local_storage[REFRESH_TOKEN_KEY] = str(auth_data["refreshToken"])
    if auth_data.get("user") is not None:
        local_storage[AUTH_USER_KEY] = json.dumps(auth_data["user"], ensure_ascii=False)
    write_local_storage_for_origin(storage, settings.base_url, local_storage)
    settings.storage_state.write_text(json.dumps(storage, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def load_storage_state(storage_path: Path) -> dict[str, Any]:
    if not storage_path.exists():
        raise RuntimeError(f"Safurisk storage state does not exist: {storage_path}")
    return json.loads(storage_path.read_text(encoding="utf-8"))


def local_storage_for_origin(storage: dict[str, Any], base_url: str) -> dict[str, str]:
    origin = origin_from_url(base_url)
    for item in storage.get("origins", []):
        if item.get("origin") != origin:
            continue
        return {
            str(entry.get("name")): str(entry.get("value") or "")
            for entry in item.get("localStorage", [])
            if entry.get("name")
        }
    return {}


def write_local_storage_for_origin(storage: dict[str, Any], base_url: str, values: dict[str, str]) -> None:
    origin = origin_from_url(base_url)
    origins = storage.setdefault("origins", [])
    target = next((item for item in origins if item.get("origin") == origin), None)
    if target is None:
        target = {"origin": origin, "localStorage": []}
        origins.append(target)
    target["localStorage"] = [{"name": name, "value": value} for name, value in values.items()]


def origin_from_url(url: str) -> str:
    scheme, rest = url.split("://", 1)
    host = rest.split("/", 1)[0]
    return f"{scheme}://{host}"


def extract_api_list(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data") or {}
    rows = data.get("list") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Safurisk API response data.list is not a list")
    return [row for row in rows if isinstance(row, dict)]


def frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=COMPARE_FIELDS).sort_values(
        by=["last_trigger_at", "id"],
        ascending=[False, False],
        na_position="last",
    )


def stable_json(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def int_or_none(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    return int(value)


def values_equal(left: Any, right: Any) -> bool:
    if pd.isna(left) and pd.isna(right):
        return True
    return left == right


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare Safurisk alert/daily-monitoring API cases with Safu test DB rows."
    )
    parser.add_argument("--statuses", nargs="+", choices=STATUSES, help="Statuses to compare.")
    parser.add_argument("--page-size", type=int, help="Safurisk API page size.")
    parser.add_argument(
        "--first-page-only",
        action="store_true",
        help="Only compare page=1 instead of fetching every page.",
    )
    return parser.parse_args()


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
