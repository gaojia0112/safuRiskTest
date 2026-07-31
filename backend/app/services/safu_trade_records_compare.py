from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from time import perf_counter, sleep
from typing import Any
from uuid import uuid4

import httpx
import pymysql
from dateutil.relativedelta import relativedelta
from pymysql.cursors import DictCursor

from app.core.config import settings
from app.services.safu_alter_compare import TOKEN_EXPIRED_CODES, auth_headers, fetch_api_cases, refresh_safurisk_token

logger = logging.getLogger(__name__)


def mysql_query_with_retry(
    *,
    query: str,
    params: tuple | list | None = None,
    fetch: str = "all",
    max_retries: int = 3,
    retry_delay: float = 2.0,
    **connect_kwargs: Any,
) -> list[dict] | dict | None:
    """Execute a MySQL query with automatic retry on connection loss.

    Wraps pymysql.connect() with retry logic to handle transient network
    errors such as:
      "Can not read response from server. Expected to read 4 bytes,
       read 0 bytes before connection was unexpectedly lost."
    This is common when connecting to a remote MySQL server across an
    unstable cross-border network.
    """
    connect_kwargs.setdefault("write_timeout", 30)
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            with pymysql.connect(**connect_kwargs) as connection:
                with connection.cursor() as cursor:
                    cursor.execute(query, params or ())
                    if fetch == "one":
                        return cursor.fetchone()
                    return cursor.fetchall()
        except (pymysql.OperationalError, pymysql.InterfaceError) as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "MySQL query failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt,
                    max_retries,
                    retry_delay * attempt,
                    e,
                )
                sleep(retry_delay * attempt)
            else:
                logger.error(
                    "MySQL query failed after %d attempts: %s",
                    max_retries,
                    e,
                )
    raise last_error  # type: ignore[misc]


TARGET_STATUS = "monitoring"
SUPPORTED_MT = {41, 51}
TRADES_API_PATH = "/api/reports/client-financials/trades/getTradesByLogin"
NUMBER_TOLERANCE = 0.0001
MONEY_TOLERANCE = 0.01


MT4_TRADES_SQL = """
select
    TICKET,
    LOGIN,
    SYMBOL,
    VOLUME / 100 as VOLUME_LOTS,
    OPEN_TIME,
    OPEN_PRICE,
    SL,
    TP,
    CLOSE_TIME,
    CLOSE_PRICE,
    REASON,
    COMMISSION,
    SWAPS,
    PROFIT,
    COMMENT
from MT4_TRADES
where LOGIN in ({placeholders})
  and CLOSE_TIME > %s
  and CLOSE_TIME >= DATE_SUB(NOW(), INTERVAL 1 MONTH)
order by LOGIN asc, CLOSE_TIME desc, TICKET desc
"""

MT5_ORDERS_HISTORY_SQL = """
select
    `Order` as TICKET,
    Login as LOGIN,
    TimeSetup as OPEN_TIME,
    `Type` as ORDER_TYPE,
    Symbol as SYMBOL,
    VolumeCurrent as VOLUME_LOTS,
    PriceOrder as OPEN_PRICE,
    PriceSL as SL,
    PriceTP as TP,
    TimeDoneMsc as CLOSE_TIME,
    Reason as REASON,
    Comment as COMMENT
from mt5_orders_history
where Login in ({placeholders})
  and TimeDoneMsc >= DATE_SUB(NOW(), INTERVAL 1 MONTH)
order by Login asc, TimeDoneMsc desc, `Order` desc
"""


async def run_safu_trade_records_compare(status: str = TARGET_STATUS) -> dict[str, Any]:
    if status != TARGET_STATUS:
        raise ValueError("平仓交易记录对比当前只支持 monitoring")

    started = datetime.utcnow()
    started_clock = perf_counter()
    cutoff = datetime.utcnow() - relativedelta(months=1)
    api_cases = await fetch_api_cases(status)
    normalized_cases = [normalize_case(row) for row in api_cases]
    target_cases = [case for case in normalized_cases if is_supported_trade_case(case)]
    skipped_unsupported = len(api_cases) - len(target_cases)
    accounts = build_account_targets(target_cases)
    _validate_mt_db_config(accounts)
    api_trades_by_account = await fetch_safu_trades_by_account(accounts, cutoff)
    db_trades_by_account = fetch_db_trades_by_account(accounts)
    rows = [
        build_account_result(
            account,
            api_trades_by_account.get(account_key(account), []),
            db_trades_by_account.get(account_key(account), []),
        )
        for account in accounts
    ]
    failed_rows = [row for row in rows if row["result"] != "PASS"]
    finished = datetime.utcnow()

    return {
        "run_id": f"safu_trade_records_{uuid4().hex[:16]}",
        "module": "Safu Alter · 平仓交易记录对比",
        "status": "PASS" if not failed_rows else "FAIL",
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": int((perf_counter() - started_clock) * 1000),
        "api_url": f"{settings.safurisk_test_base_url}{TRADES_API_PATH}",
        "status_filter": status,
        "source_filter": "MT4 LIVE / MT5 LIVE",
        "db_source": "MT4_TRADES / mt5_orders_history",
        "trade_window": {
            "close_time_from": cutoff.isoformat(sep=" "),
            "close_time_condition": "MT4.CLOSE_TIME / MT5.TimeDoneMsc >= DATE_SUB(NOW(), INTERVAL 1 MONTH)",
            "api_start_date": cutoff.date().isoformat(),
            "api_end_date": datetime.utcnow().date().isoformat(),
        },
        "total_api_cases": len(api_cases),
        "target_cases": len(target_cases),
        "target_accounts": len(accounts),
        "skipped_non_mt4": skipped_unsupported,
        "skipped_unsupported_mt": skipped_unsupported,
        "pass_rows": len(rows) - len(failed_rows),
        "fail_rows": len(failed_rows),
        "total_api_trade_rows": sum(len(trades) for trades in api_trades_by_account.values()),
        "total_trade_rows": sum(len(trades) for trades in db_trades_by_account.values()),
        "rows": rows,
        "failures": failed_rows[:200],
    }


def normalize_case(row: dict[str, Any]) -> dict[str, Any]:
    context = row.get("ai_context_json") if isinstance(row.get("ai_context_json"), dict) else {}
    account = context.get("account") if isinstance(context.get("account"), dict) else {}
    order = context.get("order") if isinstance(context.get("order"), dict) else {}
    metrics = context.get("metrics") if isinstance(context.get("metrics"), dict) else {}
    metric_results = context.get("metric_results") if isinstance(context.get("metric_results"), dict) else {}
    symbol = first_text(account.get("symbol"), order.get("symbol"), account.get("core_sym"), order.get("core_sym"))
    source = first_text(account.get("source"), parse_source_from_title(row.get("title") or context.get("title")))
    return {
        "case_id": int_or_none(row.get("id")),
        "mt": int_or_none(row.get("mt") or account.get("mt")),
        "login": int_or_none(row.get("login") or account.get("login")),
        "source": source,
        "symbol": symbol,
        "order_no": first_text(order.get("order_no"), order.get("ticket")),
        "rule_code": first_text(row.get("rule_code"), (context.get("rule") or {}).get("code") if isinstance(context.get("rule"), dict) else None),
        "rule_name": first_text(row.get("rule_name"), (context.get("rule") or {}).get("name") if isinstance(context.get("rule"), dict) else None),
        "title": text(row.get("title") or context.get("title")),
        "case_key": text(row.get("case_key") or context.get("case_key")),
        "last_trigger_at": text(row.get("last_trigger_at")),
        "trigger_count": int_or_none(row.get("trigger_count")),
        "api_close_lots": number_or_none(metrics.get("close_lots")),
        "api_position_lots": number_or_none(metrics.get("position_lots")),
        "api_avg_hold_minutes": number_or_none(metrics.get("avg_hold_time")),
        "metric_results": metric_results,
        "summary": text(context.get("summary")),
    }


def build_account_targets(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    accounts: dict[str, dict[str, Any]] = {}
    for case in cases:
        login = case.get("login")
        mt = case.get("mt")
        source = case.get("source")
        if login is None or mt is None or not source:
            continue
        key = f"{login}:{mt}:{source}"
        if key not in accounts:
            accounts[key] = {
                "key": key,
                "login": int(login),
                "mt": int(mt),
                "source": source,
                "case_ids": [],
                "symbols": [],
                "rule_names": [],
                "last_trigger_at": "",
            }
        account = accounts[key]
        if case.get("case_id") is not None:
            account["case_ids"].append(case["case_id"])
        if case.get("symbol") and case["symbol"] not in account["symbols"]:
            account["symbols"].append(case["symbol"])
        if case.get("rule_name") and case["rule_name"] not in account["rule_names"]:
            account["rule_names"].append(case["rule_name"])
        if text(case.get("last_trigger_at")) > text(account.get("last_trigger_at")):
            account["last_trigger_at"] = text(case.get("last_trigger_at"))
    return list(accounts.values())


def is_supported_trade_case(case: dict[str, Any]) -> bool:
    mt = int_or_none(case.get("mt"))
    return mt in SUPPORTED_MT


def account_key(account: dict[str, Any]) -> str:
    return f"{account.get('login')}:{account.get('mt')}:{account.get('source')}"


async def fetch_safu_trades_by_account(accounts: list[dict[str, Any]], cutoff: datetime) -> dict[str, list[dict[str, Any]]]:
    if not accounts:
        return {}
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        pairs = await asyncio.gather(*(fetch_safu_trades_for_account(client, account, cutoff) for account in accounts))
    return dict(pairs)


async def fetch_safu_trades_for_account(
    client: httpx.AsyncClient,
    account: dict[str, Any],
    cutoff: datetime,
) -> tuple[str, list[dict[str, Any]]]:
    base_body = {
        "login": account["login"],
        "mt": str(account["mt"]),
        "symbol": [],
        "type": "",
        "side": "",
        "holdingTime": "all",
        "pageSize": 100,
        "position": "close",
        "sort": {},
        "startDate": cutoff.date().isoformat(),
        "endDate": datetime.utcnow().date().isoformat(),
    }
    trades: list[dict[str, Any]] = []
    cursor: str | None = None
    for _page in range(20):
        body = dict(base_body)
        if cursor:
            body["cursor"] = cursor
        payload = await post_safu_trades(client, account, body)
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        rows = data.get("trades") if isinstance(data, dict) else []
        if not isinstance(rows, list):
            raise ValueError("Safurisk trades API response data.trades is not a list")
        trades.extend(normalize_safu_trade(row) for row in rows if isinstance(row, dict))
        pagination = data.get("pagination") if isinstance(data, dict) and isinstance(data.get("pagination"), dict) else {}
        cursor = pagination.get("nextCursor")
        if not pagination.get("hasMore") or not cursor:
            break
    return account_key(account), [trade for trade in trades if trade_in_window(trade, cutoff)]


async def post_safu_trades(client: httpx.AsyncClient, account: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    headers = auth_headers()
    headers.update(
        {
            "origin": settings.safurisk_test_base_url,
            "referer": f"{settings.safurisk_test_base_url}/dashboard/account-details?login={account['login']}&mt={account['mt']}",
            "user-agent": "RiskDataMonitor/SafuTradeRecords",
        }
    )
    response = await client.post(f"{settings.safurisk_test_base_url}{TRADES_API_PATH}", json=body, headers=headers)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") in TOKEN_EXPIRED_CODES and await refresh_safurisk_token(client):
        headers = auth_headers()
        headers.update(
            {
                "origin": settings.safurisk_test_base_url,
                "referer": f"{settings.safurisk_test_base_url}/dashboard/account-details?login={account['login']}&mt={account['mt']}",
                "user-agent": "RiskDataMonitor/SafuTradeRecords",
            }
        )
        response = await client.post(f"{settings.safurisk_test_base_url}{TRADES_API_PATH}", json=body, headers=headers)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict) or payload.get("code") not in {200, "200"}:
        raise ValueError(
            f"Safurisk trades API returned code={payload.get('code') if isinstance(payload, dict) else None}: "
            f"{payload.get('message') if isinstance(payload, dict) else payload}"
        )
    return payload


def fetch_db_trades_by_account(accounts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    mt4_logins = {int(account["login"]) for account in accounts if int_or_none(account.get("mt")) == 41 and account.get("login") is not None}
    mt5_logins = {int(account["login"]) for account in accounts if int_or_none(account.get("mt")) == 51 and account.get("login") is not None}
    mt4_trades = fetch_mt4_trades(mt4_logins)
    mt5_trades = fetch_mt5_trades(mt5_logins)
    result: dict[str, list[dict[str, Any]]] = {}
    for account in accounts:
        mt = int_or_none(account.get("mt"))
        login = int_or_none(account.get("login"))
        if login is None:
            continue
        if mt == 41:
            result[account_key(account)] = mt4_trades.get(login, [])
        elif mt == 51:
            result[account_key(account)] = mt5_trades.get(login, [])
    return result


def fetch_mt4_trades(logins: set[int]) -> dict[int, list[dict[str, Any]]]:
    if not logins:
        return {}
    login_list = sorted(logins)
    placeholders = ", ".join(["%s"] * len(login_list))
    query = MT4_TRADES_SQL.format(placeholders=placeholders)
    params = [*login_list, "1970-01-01 00:00:00"]
    rows = mysql_query_with_retry(
        query=query,
        params=params,
        host=settings.mt_db_host,
        port=settings.mt_db_port,
        user=settings.mt_db_user,
        password=settings.mt_db_password,
        database=settings.mt4_db_name,
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=20,
        read_timeout=60,
    )
    rows = [normalize_mt4_trade(row) for row in rows]
    return group_trades_by_login(rows)


def fetch_mt5_trades(logins: set[int]) -> dict[int, list[dict[str, Any]]]:
    if not logins:
        return {}
    login_list = sorted(logins)
    placeholders = ", ".join(["%s"] * len(login_list))
    query = MT5_ORDERS_HISTORY_SQL.format(placeholders=placeholders)
    rows = mysql_query_with_retry(
        query=query,
        params=login_list,
        host=mt5_db_host(),
        port=mt5_db_port(),
        user=mt5_db_user(),
        password=mt5_db_password(),
        database=mt5_db_name(),
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=20,
        read_timeout=60,
    )
    rows = [normalize_mt5_trade(row) for row in rows]
    return group_trades_by_login(rows)


def group_trades_by_login(rows: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        login = row.get("login")
        if login is not None:
            grouped[int(login)].append(row)
    return dict(grouped)


def normalize_mt4_trade(row: dict[str, Any]) -> dict[str, Any]:
    open_time = row.get("OPEN_TIME")
    close_time = row.get("CLOSE_TIME")
    hold_minutes = None
    if isinstance(open_time, datetime) and isinstance(close_time, datetime):
        hold_minutes = round((close_time - open_time).total_seconds() / 60, 4)
    return {
        "ticket": int_or_none(row.get("TICKET")),
        "login": int_or_none(row.get("LOGIN")),
        "symbol": text(row.get("SYMBOL")),
        "volume_lots": number_or_none(row.get("VOLUME_LOTS")),
        "open_time": iso_datetime(open_time),
        "open_price": number_or_none(row.get("OPEN_PRICE")),
        "sl": number_or_none(row.get("SL")),
        "tp": number_or_none(row.get("TP")),
        "close_time": iso_datetime(close_time),
        "close_price": number_or_none(row.get("CLOSE_PRICE")),
        "reason": int_or_none(row.get("REASON")),
        "commission": number_or_none(row.get("COMMISSION")),
        "swaps": number_or_none(row.get("SWAPS")),
        "profit": number_or_none(row.get("PROFIT")),
        "comment": text(row.get("COMMENT")),
        "hold_minutes": hold_minutes,
        "db_source": "MT4_TRADES",
    }


def normalize_mt5_trade(row: dict[str, Any]) -> dict[str, Any]:
    open_time = row.get("OPEN_TIME")
    close_time = row.get("CLOSE_TIME")
    hold_minutes = None
    if isinstance(open_time, datetime) and isinstance(close_time, datetime):
        hold_minutes = round((close_time - open_time).total_seconds() / 60, 4)
    return {
        "ticket": int_or_none(row.get("TICKET")),
        "login": int_or_none(row.get("LOGIN")),
        "symbol": text(row.get("SYMBOL")),
        "volume_lots": number_or_none(row.get("VOLUME_LOTS")),
        "open_time": iso_datetime(open_time),
        "open_price": number_or_none(row.get("OPEN_PRICE")),
        "sl": number_or_none(row.get("SL")),
        "tp": number_or_none(row.get("TP")),
        "close_time": iso_datetime(close_time),
        "close_price": None,
        "reason": int_or_none(row.get("REASON")),
        "commission": None,
        "swaps": None,
        "profit": None,
        "comment": text(row.get("COMMENT")),
        "hold_minutes": hold_minutes,
        "order_type": int_or_none(row.get("ORDER_TYPE")),
        "db_source": "mt5_orders_history",
    }


def normalize_safu_trade(row: dict[str, Any]) -> dict[str, Any]:
    entry_time = parse_datetime(row.get("entryDateTime"))
    exit_time = parse_datetime(row.get("exitDateTime"))
    return {
        "ticket": int_or_none(row.get("trade")),
        "trade": text(row.get("trade")),
        "login": int_or_none(row.get("login")),
        "symbol": text(row.get("symbol")),
        "volume_lots": number_or_none(row.get("volume")),
        "open_time": iso_datetime(entry_time),
        "open_price": number_or_none(row.get("entryPrice")),
        "sl": number_or_none(row.get("sl")),
        "tp": number_or_none(row.get("tp")),
        "close_time": iso_datetime(exit_time),
        "close_price": number_or_none(row.get("exitPrice")),
        "reason": text(row.get("reason")),
        "commission": number_or_none(row.get("commission")),
        "swaps": number_or_none(row.get("swaps")),
        "profit": number_or_none(row.get("profit")),
        "comment": text(row.get("remark")),
        "hold_seconds": number_or_none(row.get("holdingTime")),
    }


def trade_in_window(trade: dict[str, Any], cutoff: datetime) -> bool:
    close_time = parse_datetime(trade.get("close_time"))
    return close_time is not None and close_time >= cutoff


def build_account_result(account: dict[str, Any], api_trades: list[dict[str, Any]], db_trades: list[dict[str, Any]]) -> dict[str, Any]:
    api_by_ticket = {trade["ticket"]: trade for trade in api_trades if trade.get("ticket") is not None}
    db_by_ticket = {trade["ticket"]: trade for trade in db_trades if trade.get("ticket") is not None}
    trade_rows = []
    compare_diffs = []
    db_source = trade_db_source(account)

    for ticket in sorted(set(api_by_ticket) | set(db_by_ticket), reverse=True):
        api_trade = api_by_ticket.get(ticket)
        db_trade = db_by_ticket.get(ticket)
        trade_diffs = compare_trade(ticket, api_trade, db_trade, db_source)
        if trade_diffs:
            compare_diffs.extend(trade_diffs)
        trade_rows.append(
            {
                "trade": ticket,
                "result": "PASS" if not trade_diffs else "FAIL",
                "api": api_trade,
                "db": db_trade,
                "diffs": trade_diffs,
            }
        )

    result = "PASS" if not compare_diffs else "FAIL"
    matched_count = len(set(api_by_ticket) & set(db_by_ticket))
    return {
        "key": account["key"],
        "case_id": account["case_ids"][0] if account["case_ids"] else None,
        "case_ids": account["case_ids"],
        "login": account["login"],
        "mt": account["mt"],
        "source": account["source"],
        "db_source": db_source,
        "symbol": ", ".join(account["symbols"]),
        "symbols": account["symbols"],
        "order_no": "",
        "rule_code": "",
        "rule_name": ", ".join(account["rule_names"]),
        "title": "",
        "case_key": "",
        "last_trigger_at": account["last_trigger_at"],
        "trigger_count": None,
        "api_close_lots": None,
        "api_position_lots": None,
        "api_avg_hold_minutes": None,
        "api_trade_count": len(api_trades),
        "db_trade_count": len(db_trades),
        "matched_trade_count": matched_count,
        "missing_db_count": len(set(api_by_ticket) - set(db_by_ticket)),
        "missing_api_count": len(set(db_by_ticket) - set(api_by_ticket)),
        "db_symbol_trade_count": len(db_trades),
        "db_symbol_lots": round(sum(float(trade.get("volume_lots") or 0) for trade in db_trades), 6),
        "db_ticket_lots": None,
        "db_avg_hold_minutes": average_hold_minutes(db_trades),
        "result": result,
        "message": "通过" if result == "PASS" else f"{len(compare_diffs)} 条差异",
        "compare_diffs": compare_diffs[:300],
        "trades": trade_rows[:300],
        "summary": f"Safu trades {len(api_trades)} / DB trades {len(db_trades)} / matched {matched_count}",
    }


def compare_trade(
    ticket: int,
    api_trade: dict[str, Any] | None,
    db_trade: dict[str, Any] | None,
    db_source: str,
) -> list[dict[str, Any]]:
    if api_trade is None:
        return [diff("trade", "missing", ticket, f"Safu 接口未返回该 {db_source} ticket", ticket)]
    if db_trade is None:
        return [diff("trade", ticket, "missing", f"{db_source} 未找到该 Safu trade", ticket)]

    diffs: list[dict[str, Any]] = []
    compare_text(diffs, ticket, "login", api_trade.get("login"), db_trade.get("login"), db_source)
    compare_text(diffs, ticket, "symbol", api_trade.get("symbol"), db_trade.get("symbol"), db_source)
    compare_number(diffs, ticket, "volume", api_trade.get("volume_lots"), db_trade.get("volume_lots"), NUMBER_TOLERANCE, db_source)
    compare_datetime_value(diffs, ticket, "entryDateTime", api_trade.get("open_time"), db_trade.get("open_time"), db_source)
    compare_number(diffs, ticket, "entryPrice", api_trade.get("open_price"), db_trade.get("open_price"), NUMBER_TOLERANCE, db_source)
    compare_number(diffs, ticket, "sl", api_trade.get("sl"), db_trade.get("sl"), NUMBER_TOLERANCE, db_source)
    compare_number(diffs, ticket, "tp", api_trade.get("tp"), db_trade.get("tp"), NUMBER_TOLERANCE, db_source)
    compare_datetime_value(diffs, ticket, "exitDateTime", api_trade.get("close_time"), db_trade.get("close_time"), db_source)
    if db_source == "MT4_TRADES":
        compare_number(diffs, ticket, "exitPrice", api_trade.get("close_price"), db_trade.get("close_price"), NUMBER_TOLERANCE, db_source)
    compare_text(diffs, ticket, "reason", api_trade.get("reason"), mt_reason_text(db_trade.get("reason")), db_source)
    if db_source == "MT4_TRADES":
        compare_number(diffs, ticket, "commission", api_trade.get("commission"), db_trade.get("commission"), MONEY_TOLERANCE, db_source)
        compare_number(diffs, ticket, "swaps", api_trade.get("swaps"), db_trade.get("swaps"), MONEY_TOLERANCE, db_source)
        compare_number(diffs, ticket, "profit", api_trade.get("profit"), db_trade.get("profit"), MONEY_TOLERANCE, db_source)
    compare_text(diffs, ticket, "remark", api_trade.get("comment"), db_trade.get("comment"), db_source)
    return diffs


def compare_text(diffs: list[dict[str, Any]], ticket: int, field: str, api_value: Any, db_value: Any, db_source: str = "DB") -> None:
    if text(api_value).strip() != text(db_value).strip():
        diffs.append(diff(field, api_value, db_value, f"接口字段与 {db_source} 不一致", ticket))


def compare_datetime_value(
    diffs: list[dict[str, Any]],
    ticket: int,
    field: str,
    api_value: Any,
    db_value: Any,
    db_source: str = "DB",
) -> None:
    api_dt = parse_datetime(api_value)
    db_dt = parse_datetime(db_value)
    if api_dt != db_dt:
        diffs.append(diff(field, api_value, db_value, f"接口时间与 {db_source} 不一致", ticket))


def compare_number(
    diffs: list[dict[str, Any]],
    ticket: int,
    field: str,
    api_value: Any,
    db_value: Any,
    tolerance: float,
    db_source: str = "DB",
) -> None:
    api_number = number_or_none(api_value)
    db_number = number_or_none(db_value)
    if api_number is None and db_number is None:
        return
    if api_number is None or db_number is None or abs(api_number - db_number) > tolerance:
        diffs.append(diff(field, api_value, db_value, f"接口数值与 {db_source} 不一致", ticket))


def diff(field: str, api: Any, db: Any, message: str, trade: int | None = None) -> dict[str, Any]:
    return {"trade": trade, "field": field, "api": api, "db": db, "message": message}


def average_hold_minutes(trades: list[dict[str, Any]]) -> float | None:
    values = [float(trade["hold_minutes"]) for trade in trades if trade.get("hold_minutes") is not None]
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def parse_source_from_title(value: Any) -> str:
    raw = text(value)
    if "MT4 LIVE" in raw:
        return "MT4 LIVE"
    if "MT5 LIVE" in raw:
        return "MT5 LIVE"
    return ""


def trade_db_source(account: dict[str, Any]) -> str:
    mt = int_or_none(account.get("mt"))
    if mt == 51:
        return "mt5_orders_history"
    return "MT4_TRADES"


def mt_reason_text(value: Any) -> str:
    reason = int_or_none(value)
    mapping = {
        0: "Client",
        1: "Expert",
        2: "Dealer",
        3: "Signal",
        4: "Gateway",
        5: "Mobile",
        6: "Web",
        7: "API",
    }
    return mapping.get(reason, text(value))


def mt5_db_host() -> str:
    return settings.mysql_mt5_1_host or settings.mt_db_host or ""


def mt5_db_port() -> int:
    return settings.mysql_mt5_1_port or settings.mt_db_port


def mt5_db_name() -> str:
    return settings.mysql_mt5_1_db or settings.mt5_db_name


def mt5_db_user() -> str:
    return settings.mysql_mt5_1_user or settings.mt_db_user or ""


def mt5_db_password() -> str:
    return settings.mysql_mt5_1_password or settings.mt_db_password or ""


def same_symbol(left: Any, right: Any) -> bool:
    return text(left).strip().lower() == text(right).strip().lower()


def first_text(*values: Any) -> str:
    for value in values:
        result = text(value).strip()
        if result:
            return result
    return ""


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def int_or_none(value: Any) -> int | None:
    if value in {None, ""}:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def number_or_none(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def iso_datetime(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if value in {None, ""}:
        return None
    return str(value)


def parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(microsecond=0)
    raw = text(value).strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw[:26], fmt).replace(microsecond=0)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw).replace(microsecond=0)
    except ValueError:
        return None


def _validate_mt_db_config(accounts: list[dict[str, Any]]) -> None:
    required_mts = {int(account["mt"]) for account in accounts if account.get("mt") is not None}
    if 41 in required_mts and (not settings.mt_db_host or not settings.mt_db_user or not settings.mt_db_password):
        raise ValueError("MT4 DB config missing. Required env: MT_DB_HOST, MT_DB_USER, MT_DB_PASSWORD.")
    if 51 in required_mts and (not mt5_db_host() or not mt5_db_user() or not mt5_db_password()):
        raise ValueError(
            "MT5 DB config missing. Required env: MYSQL_MT5_1_HOST, MYSQL_MT5_1_USER, MYSQL_MT5_1_PASSWORD "
            "or fallback MT_DB_HOST, MT_DB_USER, MT_DB_PASSWORD."
        )
