from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Any
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from app.core.config import settings
from app.services.auth_state import BrowserStorageState


API_PATH = "/api/home/top-bottom-traders/export"
AUTH_TOKEN_KEY = "AUTH_AhF5PuH9Z"
AUTH_USER_KEY = "USER_N6W6EDBZ"
REFRESH_TOKEN_KEY = "refresh_token"
FINGERPRINT_KEY = "YnJvd3Nlcl9maW5nZXJwcmludA=="
TOKEN_EXPIRED_CODES = {10002, "10002"}
DEFAULT_LIMIT = 100


async def run_active_traders_compare(limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    _validate_db_config()
    limit = max(1, min(int(limit or DEFAULT_LIMIT), 500))

    started = datetime.utcnow()
    started_clock = perf_counter()
    api_rows = await fetch_active_traders(limit)
    db_result = fetch_db_accounts(api_rows)
    crm_accounts = fetch_crm_accounts(api_rows)
    db_result["crm_accounts"] = crm_accounts
    rows = build_result_rows(api_rows, db_result)
    failed = [row for row in rows if row["result"] != "PASS"]
    finished = datetime.utcnow()

    result = {
        "run_id": f"active_traders_{uuid4().hex[:16]}",
        "module": "今日活跃用户",
        "status": "PASS" if not failed else "FAIL",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": int((perf_counter() - started_clock) * 1000),
        "api_url": f"{settings.safurisk_test_base_url}{API_PATH}",
        "request": {
            "type": "all",
            "limit": limit,
            "group_by": ["login", "group", "name"],
        },
        "data_source": "Safu 接口 / Safu DB / CRM DB",
        "total_rows": len(rows),
        "pass_rows": len(rows) - len(failed),
        "fail_rows": len(failed),
        "group_count": len({row["api_group"] for row in rows if row["api_group"]}),
        "mt_server_count": len(
            {
                server
                for row in rows
                for server in (row.get("candidate_mt_servers") or [])
                if server is not None
            }
        ),
        "rows": rows,
        "failures": failed[:200],
    }
    return result


async def fetch_active_traders(limit: int) -> list[dict[str, Any]]:
    params = [
        ("type", "all"),
        ("limit", str(limit)),
        ("groupBy", "login"),
        ("groupBy", "group"),
        ("groupBy", "name"),
    ]
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        response = await client.get(
            f"{settings.safurisk_test_base_url}{API_PATH}",
            params=params,
            headers=auth_headers(),
        )
        response.raise_for_status()
        if _looks_like_json(response):
            payload = response.json()
            if isinstance(payload, dict) and payload.get("code") in TOKEN_EXPIRED_CODES:
                if await refresh_safurisk_token(client):
                    response = await client.get(
                        f"{settings.safurisk_test_base_url}{API_PATH}",
                        params=params,
                        headers=auth_headers(),
                    )
                    response.raise_for_status()
            elif isinstance(payload, dict) and payload.get("code") not in {None, 0, 200, "0", "200"}:
                raise ValueError(f"Safurisk API returned code={payload.get('code')}: {payload.get('message') or payload.get('msg')}")
        return parse_csv_response(response.text)


def parse_csv_response(content: str) -> list[dict[str, Any]]:
    cleaned = content.strip("\ufeff\r\n ")
    if not cleaned:
        return []
    reader = csv.DictReader(io.StringIO(cleaned))
    rows = []
    for index, row in enumerate(reader, start=1):
        login = int_or_none(row.get("login"))
        group_name = text(row.get("group"))
        if login is None or not group_name:
            continue
        rows.append(
            {
                "index": index,
                "login": login,
                "name": text(row.get("name")),
                "group": group_name,
                "company_pnl": number_or_none(row.get("Company P&L")),
                "unrealised_eod": number_or_none(row.get("unrealisedEod")),
                "realised_eod": number_or_none(row.get("realisedEod")),
                "market_volume_usd": number_or_none(row.get("marketVolumeUsd")),
                "unrealised_mt": number_or_none(row.get("unrealisedMt")),
                "realised_mt": number_or_none(row.get("realisedMt")),
            }
        )
    return rows


def fetch_db_accounts(api_rows: list[dict[str, Any]]) -> dict[str, Any]:
    group_names = sorted({str(row["group"]) for row in api_rows if row.get("group")})
    result = {
        "groups": {},
        "accounts": {},
        "users": {},
        "missing_account_tables": set(),
        "missing_user_tables": set(),
    }
    if not group_names:
        return result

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
            cursor.execute(
                """
                select group_name, mt_server
                from base_group
                where group_name = any(%s)
                """,
                (group_names,),
            )
            groups: dict[str, list[int]] = {}
            for row in cursor.fetchall():
                group_name = str(row["group_name"])
                mt_server = int(row["mt_server"])
                groups.setdefault(group_name, [])
                if mt_server not in groups[group_name]:
                    groups[group_name].append(mt_server)
            for servers in groups.values():
                servers.sort()
            result["groups"] = groups

            mt_servers = sorted({server for servers in groups.values() for server in servers if server is not None})
            existing_tables = existing_account_tables(cursor, mt_servers)
            existing_user_tables = existing_user_tables_for_servers(cursor, mt_servers)
            logins_by_server: dict[int, set[int]] = {server: set() for server in mt_servers}
            for row in api_rows:
                login = row.get("login")
                if login is None:
                    continue
                for server in groups.get(str(row.get("group")), []):
                    logins_by_server.setdefault(server, set()).add(int(login))

            accounts: dict[tuple[int, int], dict[str, Any]] = {}
            for server, logins in logins_by_server.items():
                table_name = f"base_accounts_{server}"
                if table_name not in existing_tables:
                    result["missing_account_tables"].add(server)
                    continue
                if not logins:
                    continue
                query = sql.SQL("select login, profit, leverage from {} where login = any(%s)").format(sql.Identifier(table_name))
                cursor.execute(query, (list(logins),))
                for account in cursor.fetchall():
                    accounts[(server, int(account["login"]))] = {
                        "profit": decimal_to_float(account.get("profit")),
                        "leverage": account.get("leverage"),
                    }
            result["accounts"] = accounts

            users: dict[tuple[int, int], dict[str, Any]] = {}
            for server, logins in logins_by_server.items():
                table_name = f"base_users_{server}"
                if table_name not in existing_user_tables:
                    result["missing_user_tables"].add(server)
                    continue
                if not logins:
                    continue
                query = sql.SQL(
                    """
                    select
                        login,
                        name,
                        "group",
                        leverage,
                        regdate,
                        last_trade_date,
                        country
                    from {}
                    where login = any(%s)
                    """
                ).format(sql.Identifier(table_name))
                cursor.execute(query, (list(logins),))
                for user in cursor.fetchall():
                    users[(server, int(user["login"]))] = {
                        "name": text(user.get("name")),
                        "group": text(user.get("group")),
                        "leverage": user.get("leverage"),
                        "register_date": iso_datetime(user.get("regdate")),
                        "last_trade_date": iso_datetime(user.get("last_trade_date")),
                        "country": text(user.get("country")),
                    }
            result["users"] = users
    return result


def fetch_crm_accounts(api_rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    logins = sorted({int(row["login"]) for row in api_rows if row.get("login") is not None})
    if not logins:
        return {}

    accounts: dict[int, dict[str, Any]] = {}
    with psycopg.connect(
        host=settings.crm_db_host,
        port=settings.crm_db_port,
        dbname=settings.crm_db_name,
        user=settings.crm_db_user,
        password=settings.crm_db_password,
        row_factory=dict_row,
        connect_timeout=20,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                select
                    ma.account_id,
                    ma.account_name,
                    ma.deposit_group,
                    ma.leverage,
                    ma.created_at as register,
                    ma.profit,
                    ma.mt_server_id,
                    ma.mt_group,
                    mg.name as mt_group_name,
                    mg.all_name as mt_group_all_name
                from mt_account ma
                left join mt_group mg
                  on mg.id = ma.mt_group
                where ma.account_id = any(%s)
                """,
                (logins,),
            )
            for row in cursor.fetchall():
                login = int(row["account_id"])
                accounts[login] = {
                    "account_id": login,
                    "account_name": text(row.get("account_name")),
                    "deposit_group": row.get("deposit_group"),
                    "leverage": row.get("leverage"),
                    "register": epoch_to_datetime(row.get("register")),
                    "profit": decimal_to_float(row.get("profit")),
                    "mt_server_id": row.get("mt_server_id"),
                    "mt_group": row.get("mt_group"),
                    "mt_group_name": text(row.get("mt_group_name")),
                    "mt_group_all_name": text(row.get("mt_group_all_name")),
                }
    return accounts


def existing_account_tables(cursor: Any, mt_servers: list[int]) -> set[str]:
    if not mt_servers:
        return set()
    table_names = [f"base_accounts_{server}" for server in mt_servers]
    cursor.execute(
        """
        select table_name
        from information_schema.tables
        where table_schema = 'public'
          and table_name = any(%s)
        """,
        (table_names,),
    )
    return {str(row["table_name"]) for row in cursor.fetchall()}


def existing_user_tables_for_servers(cursor: Any, mt_servers: list[int]) -> set[str]:
    if not mt_servers:
        return set()
    table_names = [f"base_users_{server}" for server in mt_servers]
    cursor.execute(
        """
        select table_name
        from information_schema.tables
        where table_schema = 'public'
          and table_name = any(%s)
        """,
        (table_names,),
    )
    return {str(row["table_name"]) for row in cursor.fetchall()}


def build_result_rows(api_rows: list[dict[str, Any]], db_result: dict[str, Any]) -> list[dict[str, Any]]:
    groups: dict[str, list[int]] = db_result.get("groups") or {}
    accounts: dict[tuple[int, int], dict[str, Any]] = db_result.get("accounts") or {}
    users: dict[tuple[int, int], dict[str, Any]] = db_result.get("users") or {}
    crm_accounts: dict[int, dict[str, Any]] = db_result.get("crm_accounts") or {}
    missing_account_tables: set[int] = db_result.get("missing_account_tables") or set()
    missing_user_tables: set[int] = db_result.get("missing_user_tables") or set()
    rows = []
    for item in api_rows:
        group_name = str(item["group"])
        login = int(item["login"])
        candidate_servers = groups.get(group_name, [])
        account_server = first_matching_server(candidate_servers, login, accounts)
        user_server = first_matching_user_server(candidate_servers, login, users, preferred_server=account_server)
        mt_server = account_server or user_server or (candidate_servers[0] if candidate_servers else None)
        account_found = account_server is not None
        account_info = accounts.get((account_server, login), {}) if account_server is not None else {}
        user_info = users.get((user_server, login), {}) if user_server is not None else {}
        user_found = bool(user_info)
        base_result, base_message = row_result(
            group_name,
            login,
            candidate_servers,
            account_server,
            user_server,
            account_found,
            user_found,
            missing_account_tables,
            missing_user_tables,
        )
        crm_info = crm_accounts.get(login)
        crm_result, crm_message, compare_diffs = crm_compare_result(login, account_info, user_info, crm_info)
        result = "PASS" if base_result == "PASS" and crm_result == "PASS" else "FAIL"
        message = "；".join([part for part in [base_message if base_result != "PASS" else "", crm_message if crm_result != "PASS" else ""] if part]) or "通过"
        rows.append(
            {
                "key": f"{item['index']}:{login}:{group_name}",
                "index": item["index"],
                "login": login,
                "api_name": item.get("name") or "",
                "api_group": group_name,
                "mt_server": mt_server,
                "candidate_mt_servers": candidate_servers,
                "account_mt_server": account_server,
                "user_mt_server": user_server,
                "checked_account_tables": [f"base_accounts_{server}" for server in candidate_servers],
                "checked_user_tables": [f"base_users_{server}" for server in candidate_servers],
                "account_table": f"base_accounts_{account_server}" if account_server is not None else candidate_table_label("base_accounts", candidate_servers),
                "account_found": account_found,
                "user_table": f"base_users_{user_server}" if user_server is not None else candidate_table_label("base_users", candidate_servers),
                "user_found": user_found,
                "safu_account_name": user_info.get("name") or "",
                "safu_group": user_info.get("group") or "",
                "safu_account_leverage": account_info.get("leverage"),
                "safu_profit": account_info.get("profit"),
                "leverage": user_info.get("leverage"),
                "register_date": user_info.get("register_date"),
                "last_trade_date": user_info.get("last_trade_date"),
                "country": user_info.get("country") or "",
                "crm_found": crm_info is not None,
                "crm_account_name": crm_info.get("account_name") if crm_info else "",
                "crm_deposit_group": crm_info.get("deposit_group") if crm_info else None,
                "crm_leverage": crm_info.get("leverage") if crm_info else None,
                "crm_register": crm_info.get("register") if crm_info else None,
                "crm_profit": crm_info.get("profit") if crm_info else None,
                "crm_mt_server_id": crm_info.get("mt_server_id") if crm_info else None,
                "crm_mt_group_name": crm_info.get("mt_group_name") if crm_info else "",
                "compare_diffs": compare_diffs,
                "company_pnl": item.get("company_pnl"),
                "unrealised_eod": item.get("unrealised_eod"),
                "realised_eod": item.get("realised_eod"),
                "market_volume_usd": item.get("market_volume_usd"),
                "unrealised_mt": item.get("unrealised_mt"),
                "realised_mt": item.get("realised_mt"),
                "result": result,
                "message": message,
            }
        )
    return rows


def crm_compare_result(
    login: int,
    account_info: dict[str, Any],
    user_info: dict[str, Any],
    crm_info: dict[str, Any] | None,
) -> tuple[str, str, list[dict[str, Any]]]:
    if crm_info is None:
        return "FAIL", f"CRM mt_account 未找到 account_id={login}", []

    diffs: list[dict[str, Any]] = []

    add_diff_if_changed(diffs, "account_id", login, crm_info.get("account_id"), value_equal)
    add_diff_if_changed(diffs, "account_name", user_info.get("name"), crm_info.get("account_name"), text_equal)
    add_diff_if_changed(diffs, "mt_group", user_info.get("group"), crm_info.get("mt_group_name"), text_equal)
    add_diff_if_changed(diffs, "leverage", user_info.get("leverage"), crm_info.get("leverage"), numeric_equal)
    add_diff_if_changed(diffs, "register", user_info.get("register_date"), crm_info.get("register"), text_equal)
    add_diff_if_changed(diffs, "profit", account_info.get("profit"), crm_info.get("profit"), numeric_equal)

    if diffs:
        details = "；".join(
            f"{diff['field']} Safu={format_diff_value(diff['safu'])}, CRM={format_diff_value(diff['crm'])}"
            for diff in diffs
        )
        return "FAIL", f"Safu/CRM 字段不一致：{details}", diffs
    return "PASS", "通过", diffs


def add_diff_if_changed(
    diffs: list[dict[str, Any]],
    field: str,
    safu_value: Any,
    crm_value: Any,
    equal: Any,
) -> None:
    if not equal(safu_value, crm_value):
        diffs.append(
            {
                "field": field,
                "safu": serialize_value(safu_value),
                "crm": serialize_value(crm_value),
            }
        )


def value_equal(left: Any, right: Any) -> bool:
    return left == right


def text_equal(left: Any, right: Any) -> bool:
    return text(left) == text(right)


def numeric_equal(left: Any, right: Any) -> bool:
    left_number = number_or_none(left)
    right_number = number_or_none(right)
    if left_number is None or right_number is None:
        return left_number is right_number
    return abs(left_number - right_number) < 0.00001


def first_matching_server(candidate_servers: list[int], login: int, matches: dict[tuple[int, int], Any]) -> int | None:
    for server in candidate_servers:
        if matches.get((server, login)):
            return server
    return None


def first_matching_user_server(
    candidate_servers: list[int],
    login: int,
    users: dict[tuple[int, int], dict[str, Any]],
    *,
    preferred_server: int | None,
) -> int | None:
    if preferred_server is not None and users.get((preferred_server, login)):
        return preferred_server
    for server in candidate_servers:
        if users.get((server, login)):
            return server
    return None


def candidate_table_label(prefix: str, candidate_servers: list[int]) -> str:
    return " / ".join(f"{prefix}_{server}" for server in candidate_servers)


def row_result(
    group_name: str,
    login: int,
    candidate_servers: list[int],
    account_server: int | None,
    user_server: int | None,
    account_found: bool,
    user_found: bool,
    missing_account_tables: set[int],
    missing_user_tables: set[int],
) -> tuple[str, str]:
    if not candidate_servers:
        return "FAIL", f"base_group 未找到 group={group_name}"

    messages: list[str] = []
    existing_account_servers = [server for server in candidate_servers if server not in missing_account_tables]
    existing_user_servers = [server for server in candidate_servers if server not in missing_user_tables]

    if not account_found:
        if not existing_account_servers:
            messages.append(f"未找到账号表 {candidate_table_label('base_accounts', candidate_servers)}")
        else:
            messages.append(f"{candidate_table_label('base_accounts', existing_account_servers)} 均未找到 login={login}")
    if not user_found:
        if not existing_user_servers:
            messages.append(f"未找到用户表 {candidate_table_label('base_users', candidate_servers)}")
        else:
            messages.append(f"{candidate_table_label('base_users', existing_user_servers)} 均未找到 login={login}")
    elif not account_found and user_server is not None:
        messages.append(f"用户详情已在 base_users_{user_server} 找到")

    if messages:
        return "FAIL", "；".join(messages)
    if account_server != user_server:
        return "FAIL", f"账号在 base_accounts_{account_server}，用户详情在 base_users_{user_server}，mt_server 不一致"
    return "PASS", "通过"


def auth_headers() -> dict[str, str]:
    storage = BrowserStorageState(settings.safurisk_test_storage_state_path)
    local_storage = storage.local_storage_for_origin(settings.safurisk_test_base_url)
    token = local_storage.get(AUTH_TOKEN_KEY)
    if not token:
        raise ValueError(f"Safurisk test auth token not found: {settings.safurisk_test_storage_state_path}")
    headers = {
        "accept": "text/csv, application/json, text/plain, */*",
        "authorization": token if token.lower().startswith("bearer ") else f"Bearer {token}",
        "referer": f"{settings.safurisk_test_base_url}/dashboard/overview",
        "user-agent": "RiskDataMonitor/ActiveTraders",
    }
    fingerprint = local_storage.get(FINGERPRINT_KEY)
    if fingerprint:
        headers["x-device-fingerprint"] = fingerprint
    return headers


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
        "referer": f"{settings.safurisk_test_base_url}/dashboard/overview",
        "user-agent": "RiskDataMonitor/ActiveTraders",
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


def _looks_like_json(response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    content = response.content.lstrip()
    return "application/json" in content_type or content.startswith((b"{", b"["))


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def int_or_none(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def number_or_none(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def iso_datetime(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ", timespec="seconds")
    return str(value)


def epoch_to_datetime(value: Any) -> str | None:
    if value in {None, ""}:
        return None
    try:
        return (datetime.utcfromtimestamp(int(value)) + timedelta(hours=3)).isoformat(sep=" ", timespec="seconds")
    except (TypeError, ValueError, OSError):
        return str(value)


def decimal_to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return number_or_none(value)


def serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ", timespec="seconds")
    return value


def format_diff_value(value: Any) -> str:
    if value is None or value == "":
        return "-"
    return str(value)


def _validate_db_config() -> None:
    if not settings.safu_test_db_host or not settings.safu_test_db_user or not settings.safu_test_db_password:
        raise ValueError(
            "Active Traders DB config missing. Required env: "
            "SAFU_TEST_DB_HOST, SAFU_TEST_DB_USER, SAFU_TEST_DB_PASSWORD."
        )
    if not settings.crm_db_host or not settings.crm_db_user or not settings.crm_db_password:
        raise ValueError(
            "Active Traders CRM DB config missing. Required env: "
            "CRM_DB_HOST, CRM_DB_USER, CRM_DB_PASSWORD."
        )
