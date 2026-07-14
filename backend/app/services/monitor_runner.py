from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime
from time import perf_counter
from typing import Any

import httpx
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import ComparisonDetail, Finding, Incident, Monitor, MonitorRun, new_id
from app.domain.time_decay_symbols import normalize_time_decay_symbol_category
from app.engines.comparator import CompareDetail, compare_keyed_records, compare_time_series
from app.engines.normalizer import normalize_riskhub_time_decay, normalize_safurisk_time_decay
from app.services.artifacts import write_json_artifact
from app.services.auth_state import BrowserStorageState
from app.services.automation import run_automations_for_run
from app.services.http_client import ApiClient
from app.services.incidents import upsert_incident
from app.services.target_resolver import (
    NO_TRADE_SYMBOL_PLACEHOLDER,
    NO_TRADE_SYMBOL_SKIP_REASON,
    TargetResolution,
    resolve_monitor_targets,
    run_dimension_summary,
    target_dimensions,
    target_dimension_stats,
)

DEFAULT_TIME_DECAY_TARGET_CONCURRENCY = 4
RISKHUB_NO_EXACT_SERIES_ERROR = "riskhub response has no exact series for"
RISKHUB_NO_EXACT_SERIES_NOTICE = "执行错误：riskhub response has no exact series for"


class SafuriskSymbolUnavailableError(ValueError):
    def __init__(self, symbol: str, login: str, start_date: str, end_date: str) -> None:
        self.symbol = symbol
        self.login = login
        self.start_date = start_date
        self.end_date = end_date
        self.notice = f"{symbol} is not available"
        super().__init__(
            f"Safurisk symbol {symbol} is not available for login={login} "
            f"between {start_date} and {end_date}"
        )


async def run_monitor(
    db: Session,
    monitor: Monitor,
    trigger: str = "manual",
    start_date: str | None = None,
    end_date: str | None = None,
    position_mode: str | None = None,
    manual_logins: list[str] | None = None,
    overview_source: str | None = None,
    target_source_page: str | None = None,
    overview_symbol_category: str | None = None,
    overview_symbols: list[str] | None = None,
    target_limit: int | None = None,
    target_offset: int | None = None,
) -> MonitorRun:
    manual_date_range = _normalize_manual_date_range(start_date, end_date)
    normalized_position_mode = _normalize_position_mode(position_mode)
    normalized_overview_source = _normalize_overview_source(overview_source)
    normalized_target_source_page = _normalize_target_source_page(target_source_page)
    normalized_overview_symbol_category = _normalize_overview_symbol_category(overview_symbol_category)
    normalized_overview_symbols = _normalize_overview_symbols(overview_symbols)
    normalized_target_limit = _normalize_target_limit(target_limit)
    normalized_target_offset = _normalize_target_offset(target_offset)
    manual_login_specs = _normalize_manual_login_specs(manual_logins, normalized_position_mode)
    target_resolution = _filter_target_resolution_by_position(
        resolve_monitor_targets(
            monitor,
            date_range_override=manual_date_range,
            runtime_include_logins=manual_login_specs,
            runtime_overview_source=normalized_overview_source,
            runtime_target_source_page=normalized_target_source_page,
            runtime_overview_symbol_category=normalized_overview_symbol_category,
            runtime_overview_symbols=normalized_overview_symbols,
            runtime_target_limit=normalized_target_limit,
            runtime_target_offset=normalized_target_offset,
        ),
        normalized_position_mode,
    )
    targets = target_resolution.targets
    run = MonitorRun(
        id=new_id("run"),
        monitor_id=monitor.id,
        status="RUNNING",
        trigger=_safe_trigger(trigger),
        started_at=datetime.utcnow(),
        total_targets=len(targets),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    started_clock = perf_counter()
    target_summaries: list[dict[str, Any]] = []
    all_details: list[CompareDetail] = []

    try:
        if not targets:
            raise ValueError(_no_targets_error_message(target_resolution.warnings))

        target_results = await run_targets(monitor=monitor, run=run, targets=targets)
        for target, (target_summary, details) in zip(targets, target_results):
            target_summaries.append(target_summary)
            all_details.extend(details)
            save_comparison_details(db, run, monitor, target, details)
            save_findings(db, run, monitor, target, details)

        status = aggregate_status([item["status"] for item in target_summaries])
        run.status = status
        run.pass_targets = sum(1 for item in target_summaries if item["status"] == "PASS")
        run.warn_targets = sum(1 for item in target_summaries if item["status"] == "WARN")
        run.fail_targets = sum(1 for item in target_summaries if item["status"] == "FAIL")
        run.error_targets = sum(1 for item in target_summaries if item["status"] == "ERROR")
        run.max_abs_diff = _max_or_none(
            item.get("max_abs_diff") for item in target_summaries if item.get("max_abs_diff") is not None
        )
        run.abnormal_points = sum(int(item.get("abnormal_points") or 0) for item in target_summaries)
        run.missing_points = sum(int(item.get("missing_points") or 0) for item in target_summaries)
        run.summary = {
            "targets": target_summaries,
            "target_resolution": _runtime_target_resolution_summary(
                monitor=monitor,
                target_resolution=target_resolution,
                manual_date_range=manual_date_range,
                normalized_position_mode=normalized_position_mode,
                manual_login_specs=manual_login_specs,
                normalized_overview_source=normalized_overview_source,
                normalized_target_source_page=normalized_target_source_page,
                normalized_overview_symbol_category=normalized_overview_symbol_category,
                normalized_overview_symbols=normalized_overview_symbols,
                normalized_target_limit=normalized_target_limit,
                normalized_target_offset=normalized_target_offset,
            ),
            "dimension_summary": run_dimension_summary(target_summaries),
            "details_count": len(all_details),
        }
        monitor.status = status
        monitor.updated_at = datetime.utcnow()
    except Exception as exc:
        run.status = "ERROR"
        run.error_message = str(exc)
        run.summary = {
            **(run.summary or {}),
            "targets": target_summaries,
            "target_resolution": _runtime_target_resolution_summary(
                monitor=monitor,
                target_resolution=target_resolution,
                manual_date_range=manual_date_range,
                normalized_position_mode=normalized_position_mode,
                manual_login_specs=manual_login_specs,
                normalized_overview_source=normalized_overview_source,
                normalized_target_source_page=normalized_target_source_page,
                normalized_overview_symbol_category=normalized_overview_symbol_category,
                normalized_overview_symbols=normalized_overview_symbols,
                normalized_target_limit=normalized_target_limit,
                normalized_target_offset=normalized_target_offset,
            ),
            "dimension_summary": run_dimension_summary(target_summaries),
            "details_count": len(all_details),
        }
        monitor.status = "ERROR"
    finally:
        run.finished_at = datetime.utcnow()
        run.duration_ms = int((perf_counter() - started_clock) * 1000)
        db.add(run)
        db.add(monitor)
        db.commit()
        db.refresh(run)
        run_automations_for_run(db, run, monitor)

    return run


def _runtime_target_resolution_summary(
    *,
    monitor: Monitor,
    target_resolution: Any,
    manual_date_range: dict[str, str] | None,
    normalized_position_mode: str | None,
    manual_login_specs: list[dict[str, Any]],
    normalized_overview_source: str | None,
    normalized_target_source_page: str,
    normalized_overview_symbol_category: str | None,
    normalized_overview_symbols: list[str],
    normalized_target_limit: int | None,
    normalized_target_offset: int | None,
) -> dict[str, Any]:
    return {
        "stats": target_resolution.stats,
        "warnings": target_resolution.warnings,
        "source_count": len((target_resolution.source_config or {}).get("sources") or []),
        "strategy": (target_resolution.source_config or {}).get("strategy", "legacy_inline"),
        "target_concurrency": _target_concurrency(monitor),
        "manual_date_range": manual_date_range,
        "position_mode": normalized_position_mode,
        "manual_logins": [item["login"] for item in manual_login_specs],
        "overview_source": normalized_overview_source,
        "target_source_page": normalized_target_source_page,
        "overview_symbol_category": normalized_overview_symbol_category,
        "overview_symbols": normalized_overview_symbols,
        "target_limit": normalized_target_limit,
        "target_offset": normalized_target_offset,
    }


def _no_targets_error_message(warnings: list[str]) -> str:
    joined = "；".join(str(warning) for warning in warnings if warning)
    lowered = joined.lower()
    if "authentication token has expired" in lowered or "登录态无效" in joined or "login" in lowered and "expired" in lowered:
        return f"Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/。{joined}"
    if joined:
        return f"未解析到可执行的 Time Decay login，请检查取数页面、Source、取值数量和查询日期。{joined}"
    return "未解析到可执行的 Time Decay login，请检查取数页面、Source、取值数量和查询日期。"


def _safe_trigger(trigger: str) -> str:
    value = (trigger or "manual").strip() or "manual"
    return value[:32]


def _normalize_manual_date_range(start_date: str | None, end_date: str | None) -> dict[str, str] | None:
    if not start_date and not end_date:
        return None
    if not start_date or not end_date:
        raise ValueError("日期范围不完整，请同时选择开始日期和结束日期")

    try:
        start = datetime.strptime(str(start_date), "%Y-%m-%d").date()
        end = datetime.strptime(str(end_date), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("日期格式错误，请使用 YYYY-MM-DD") from exc

    if start > end:
        raise ValueError("开始日期不能晚于结束日期")

    return {"start_date": start.isoformat(), "end_date": end.isoformat()}


def _normalize_position_mode(position_mode: str | None) -> str | None:
    if not position_mode:
        return None
    value = str(position_mode).strip().lower().replace("_", "&")
    aliases = {
        "close": "close",
        "open": "open",
        "close&open": "close&open",
        "open&close": "close&open",
        "close-open": "close&open",
        "open-close": "close&open",
        "all": None,
    }
    if value not in aliases:
        raise ValueError("position_mode 仅支持 close、open、close&open")
    return aliases[value]


def _normalize_overview_source(overview_source: str | None) -> str | None:
    if not overview_source:
        return None
    value = str(overview_source).strip()
    if not value:
        return None
    normalized = value.replace(" ", "").replace("_", "").replace("-", "").upper()
    aliases = {
        "ALL": None,
        "MT5LIVE": "MT5Live",
        "MT5": "MT5Live",
        "MT4LIVE": "MT4Live",
        "MT4": "MT4Live",
    }
    if normalized not in aliases:
        raise ValueError("overview_source 仅支持 MT5Live、MT4Live")
    return aliases[normalized]


def _normalize_target_source_page(target_source_page: str | None) -> str:
    if not target_source_page:
        return "watch-list"
    value = str(target_source_page).strip()
    if not value:
        return "watch-list"
    normalized = value.rstrip("/").lower()
    aliases = {
        "watch-list": "watch-list",
        "watchlist": "watch-list",
        "https://safurisk.com/watch-list": "watch-list",
        "/watch-list": "watch-list",
        "trade-reports": "trade-reports",
        "tradereports": "trade-reports",
        "trade_reports": "trade-reports",
        "https://safurisk.com/reports/trade-reports": "trade-reports",
        "/reports/trade-reports": "trade-reports",
        "overview": "overview",
        "safu-overview": "overview",
        "safurisk-overview": "overview",
        "https://safurisk.com": "overview",
        "https://safurisk.com/": "overview",
        "/": "overview",
        "client-financials": "client-financials",
        "clientfinancials": "client-financials",
        "https://safurisk.com/dashboard/client-financials": "client-financials",
        "/dashboard/client-financials": "client-financials",
    }
    if normalized not in aliases:
        raise ValueError("target_source_page 仅支持 trade-reports、overview、watch-list、client-financials")
    return aliases[normalized]


def _normalize_overview_symbol_category(category: str | None) -> str | None:
    normalized = normalize_time_decay_symbol_category(category)
    if category and normalized is None:
        raise ValueError("Symbol筛选仅支持全部分类、指数、外汇、贵金属、加密货币、股票、能源、其他、不筛选")
    return normalized


def _normalize_target_limit(target_limit: int | None) -> int | None:
    if target_limit is None:
        return None
    try:
        value = int(target_limit)
    except (TypeError, ValueError):
        raise ValueError("target_limit 仅支持 1-500 的整数") from None
    if value < 1 or value > 500:
        raise ValueError("target_limit 仅支持 1-500 的整数")
    return value


def _normalize_target_offset(target_offset: int | None) -> int | None:
    if target_offset is None:
        return None
    try:
        value = int(target_offset)
    except (TypeError, ValueError):
        raise ValueError("target_offset 仅支持 0-1000 的整数") from None
    if value < 0 or value > 1000:
        raise ValueError("target_offset 仅支持 0-1000 的整数")
    return value


def _normalize_overview_symbols(symbols: list[str] | None) -> list[str]:
    if not symbols:
        return []
    normalized: list[str] = []
    seen: set[str] = set()
    for item in symbols:
        value = str(item or "").strip()
        if not value:
            continue
        key = value.upper()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(value)
    if len(normalized) > 200:
        raise ValueError("Symbol 筛选最多支持 200 个")
    return normalized


def _normalize_manual_login_specs(
    manual_logins: list[str] | None,
    position_mode: str | None,
) -> list[dict[str, Any]]:
    if not manual_logins:
        return []

    seen: set[str] = set()
    specs: list[dict[str, Any]] = []
    for raw_login in manual_logins:
        login = str(raw_login or "").strip()
        if not login:
            continue
        if not login.isdigit():
            raise ValueError(f"手动添加 login 只支持数字：{login}")
        if login in seen:
            continue
        seen.add(login)
        spec: dict[str, Any] = {
            "login": login,
            "reason": "manual runtime Time Decay coverage",
        }
        if position_mode:
            spec["position_modes"] = [position_mode]
        specs.append(spec)

    return specs


def _filter_target_resolution_by_position(
    target_resolution: TargetResolution,
    position_mode: str | None,
) -> TargetResolution:
    if not position_mode:
        return target_resolution
    targets = [target for target in target_resolution.targets if str(target.get("position") or "") == position_mode]
    stats = target_dimension_stats(targets)
    stats["by_target_source_mode"] = _count_by_dimension_value(targets, "target_source_mode")
    stats["resolved_sources"] = target_resolution.stats.get("resolved_sources", [])
    stats["enabled_source_count"] = target_resolution.stats.get("enabled_source_count", 0)
    stats["position_mode"] = position_mode
    return replace(target_resolution, targets=targets, stats=stats)


def _count_by_dimension_value(targets: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in targets:
        dimensions = target_dimensions(target)
        value = str(dimensions.get(key) or target.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


async def run_target(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
) -> tuple[dict[str, Any], list[CompareDetail]]:
    rule_type = str((monitor.compare_rule or {}).get("type") or monitor.monitor_type)
    if rule_type == "keyed_balance_reconciliation":
        return await run_keyed_balance_target(monitor=monitor, run=run, target=target)
    return await run_time_series_target(monitor=monitor, run=run, target=target)


async def run_targets(
    monitor: Monitor,
    run: MonitorRun,
    targets: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], list[CompareDetail]]]:
    concurrency = _target_concurrency(monitor)
    if concurrency <= 1 or len(targets) <= 1:
        return [await run_target(monitor=monitor, run=run, target=target) for target in targets]

    semaphore = asyncio.Semaphore(concurrency)

    async def worker(target: dict[str, Any]) -> tuple[dict[str, Any], list[CompareDetail]]:
        async with semaphore:
            return await run_target(monitor=monitor, run=run, target=target)

    return await asyncio.gather(*(worker(target) for target in targets))


def _target_concurrency(monitor: Monitor) -> int:
    config = ((monitor.schema_definition or {}).get("target_resolution") or {})
    raw_value = config.get("target_concurrency") or config.get("concurrency") or DEFAULT_TIME_DECAY_TARGET_CONCURRENCY
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        value = DEFAULT_TIME_DECAY_TARGET_CONCURRENCY
    return max(1, min(value, DEFAULT_TIME_DECAY_TARGET_CONCURRENCY))


async def run_time_series_target(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    dimensions = target_dimensions(target)
    if target.get("skip_time_decay"):
        return _target_skipped_pass(monitor=monitor, run=run, target=target, dimensions=dimensions)

    try:
        safurisk_response, riskhub_response = await asyncio.gather(
            fetch_safurisk(target),
            fetch_riskhub(target),
        )
        selected_symbol_count = safurisk_response.get("_selected_symbol_count")

        safurisk_path = write_json_artifact(
            run.id,
            target_id,
            "safurisk_response.redacted.json",
            safurisk_response,
        )
        riskhub_path = write_json_artifact(
            run.id,
            target_id,
            "riskhub_response.redacted.json",
            riskhub_response,
        )

        left = normalize_safurisk_time_decay(safurisk_response, target)
        right = normalize_riskhub_time_decay(riskhub_response, target)
        selected_symbol_close_count = left.source_count
        safurisk_symbol_count = selected_symbol_count if selected_symbol_count is not None else left.source_count
        safurisk_symbol_close_count = selected_symbol_close_count
        riskhub_symbol_count = right.source_count
        result = compare_time_series(left, right, monitor.compare_rule)
        summary = {
            **result.summary,
            "status": result.status,
            "dimensions": dimensions,
            "start_date": target.get("start_date"),
            "end_date": target.get("end_date"),
            "login": target.get("login"),
            "symbol": target.get("symbol"),
            "position": target.get("position"),
            "position_label": target.get("position_label"),
            "selected_symbol_close_count": selected_symbol_close_count,
            "selected_symbol_count": selected_symbol_count,
            "safurisk_symbol_count": safurisk_symbol_count,
            "safurisk_symbol_close_count": safurisk_symbol_close_count,
            "riskhub_symbol_count": riskhub_symbol_count,
            "safurisk_mt": target.get("safurisk_mt"),
            "riskhub_server_id": target.get("riskhub_server_id"),
            "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
            "riskhub_action": target.get("riskhub", {}).get("action"),
            "search_conditions": {
                "login": target.get("login"),
                "symbol": target.get("symbol"),
                "position": target.get("position"),
                "position_label": target.get("position_label"),
                "safurisk_mt": target.get("safurisk_mt"),
                "riskhub_server_id": target.get("riskhub_server_id"),
                "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
                "riskhub_action": target.get("riskhub", {}).get("action"),
                "start_date": target.get("start_date"),
                "end_date": target.get("end_date"),
                "selected_symbol_close_count": selected_symbol_close_count,
                "selected_symbol_count": selected_symbol_count,
                "safurisk_symbol_count": safurisk_symbol_count,
                "safurisk_symbol_close_count": safurisk_symbol_close_count,
                "riskhub_symbol_count": riskhub_symbol_count,
                "window": (monitor.compare_rule or {}).get("window"),
                "thresholds": (monitor.compare_rule or {}).get("thresholds"),
            },
            "account_source": dimensions.get("account_source"),
            "account_group": dimensions.get("account_group"),
            "priority": dimensions.get("priority"),
            "safurisk_artifact": safurisk_path,
            "riskhub_artifact": riskhub_path,
        }
        write_json_artifact(run.id, target_id, "summary.json", summary)
        write_json_artifact(run.id, target_id, "details.json", [detail.__dict__ for detail in result.details])
        return summary, result.details
    except SafuriskSymbolUnavailableError as exc:
        return _target_symbol_unavailable_pass(
            monitor=monitor,
            run=run,
            target=target,
            dimensions=dimensions,
            exc=exc,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        error_type = "auth_error" if status in {401, 403} else "api_error"
        return _target_error(
            target=target,
            error_type=error_type,
            message=_http_status_error_message(exc),
        )
    except Exception as exc:
        message = str(exc)
        if is_riskhub_no_exact_series_error(message):
            return _target_riskhub_no_exact_series_pass(
                monitor=monitor,
                run=run,
                target=target,
                dimensions=dimensions,
                message=message,
            )
        return _target_error(target=target, error_type="run_error", message=message)


async def run_keyed_balance_target(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    dimensions = target_dimensions(target)
    try:
        datasets = target.get("datasets") or {}
        left_records = list(datasets.get("left_records") or [])
        right_records = list(datasets.get("right_records") or [])
        if not left_records and not right_records:
            left_records, right_records = demo_wallet_records(target)

        left_path = write_json_artifact(run.id, target_id, "left_records.redacted.json", left_records)
        right_path = write_json_artifact(run.id, target_id, "right_records.redacted.json", right_records)
        result = compare_keyed_records(left_records, right_records, monitor.compare_rule, target_id)
        summary = {
            **result.summary,
            "status": result.status,
            "dimensions": dimensions,
            "account_id": dimensions.get("account_id"),
            "currency": dimensions.get("currency"),
            "wallet_type": dimensions.get("wallet_type"),
            "account_source": dimensions.get("account_source"),
            "account_group": dimensions.get("account_group"),
            "priority": dimensions.get("priority"),
            "left_artifact": left_path,
            "right_artifact": right_path,
        }
        write_json_artifact(run.id, target_id, "summary.json", summary)
        write_json_artifact(run.id, target_id, "details.json", [detail.__dict__ for detail in result.details])
        return summary, result.details
    except Exception as exc:
        return _target_error(target=target, error_type="run_error", message=str(exc))


def demo_wallet_records(target: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    account_id = str(target.get("account_id") or "unknown")
    business_time = str(target.get("business_time") or "2026-06-26T00:00:00Z")
    wallet_type = str(target.get("wallet_type") or "spot")
    currencies = target.get("currencies") or ["USDT", "GBP", "EUR"]
    left_records: list[dict[str, Any]] = []
    right_records: list[dict[str, Any]] = []

    for index, currency in enumerate(currencies):
        base_available = float(target.get("base_balance") or 1000) + index * 137.25
        frozen = round(index * 3.5, 6)
        total = round(base_available + frozen, 6)
        left_record = {
            "account_id": account_id,
            "currency": str(currency),
            "wallet_type": wallet_type,
            "business_time": business_time,
            "available": round(base_available, 6),
            "frozen": frozen,
            "total": total,
        }
        right_record = dict(left_record)
        drift = float((target.get("drifts") or {}).get(str(currency), 0))
        right_record["available"] = round(float(right_record["available"]) + drift, 6)
        right_record["total"] = round(float(right_record["available"]) + float(right_record["frozen"]), 6)
        left_records.append(left_record)
        if str(currency) not in set(target.get("missing_in_right") or []):
            right_records.append(right_record)

    for extra_currency in target.get("extra_right_currencies") or []:
        right_records.append(
            {
                "account_id": account_id,
                "currency": str(extra_currency),
                "wallet_type": wallet_type,
                "business_time": business_time,
                "available": 50.0,
                "frozen": 0.0,
                "total": 50.0,
            }
        )
    return left_records, right_records


async def fetch_safurisk(target: dict[str, Any]) -> dict[str, Any]:
    storage = BrowserStorageState(settings.safurisk_storage_state_path)
    client = ApiClient(
        base_url=settings.safurisk_base_url,
        web_origin=settings.safurisk_base_url,
        storage_state=storage,
    )
    symbol_position = _safurisk_symbol_position(target)
    symbols = await fetch_safurisk_symbols(client, target, position=symbol_position)
    _validate_safurisk_symbol(symbols, target)
    selected_symbol_count = _selected_symbol_count(symbols, target)
    payload = {
        "mt": int(target["safurisk_mt"]),
        "login": int(target["login"]),
        "startDate": f"{target['start_date']} 00:00:00",
        "endDate": f"{target['end_date']} 23:59:59",
        "analysisType": int(target["safurisk"]["analysis_type"]),
        "products": [target["symbol"]],
        "direction": int(target["safurisk"]["direction"]),
        "orderType": int(target["safurisk"]["order_type"]),
    }
    response = await client.post("/api/reports/client-financials/time-decay", payload)
    response["_request_payload"] = payload
    if isinstance(symbols.get("data"), list):
        response["_symbols"] = symbols["data"]
    if selected_symbol_count is not None:
        response["_selected_symbol_count"] = selected_symbol_count
    return response


async def fetch_safurisk_symbols(
    client: ApiClient,
    target: dict[str, Any],
    position: str | None = None,
) -> dict[str, Any]:
    if target.get("safurisk", {}).get("validate_symbols", True) is False:
        return {"code": 200, "data": []}
    symbol_position = position or _safurisk_symbol_position(target)
    if symbol_position == "close" and target.get("selected_symbol_close_count") is not None:
        return {
            "code": 200,
            "data": [
                {
                    "symbol": target.get("symbol"),
                    "count": target.get("selected_symbol_close_count"),
                }
            ],
        }
    return await client.get(
        "/api/reports/client-financials/time-decay/symbols",
        {
            "mt": int(target["safurisk_mt"]),
            "login": int(target["login"]),
            "startDate": target["start_date"],
            "endDate": target["end_date"],
            "position": symbol_position,
        },
    )


def _validate_safurisk_symbol(symbols_response: dict[str, Any], target: dict[str, Any]) -> None:
    code = symbols_response.get("code")
    if code not in {None, 0, 200, "0", "200"}:
        message = symbols_response.get("message") or symbols_response.get("msg") or "unknown error"
        raise ValueError(f"Safurisk symbols API business error code={code}: {message}")
    symbols = symbols_response.get("data")
    if not isinstance(symbols, list) or not symbols:
        return
    wanted = str(target["symbol"]).upper()
    available = {str(item.get("symbol")).upper() for item in symbols if isinstance(item, dict)}
    if wanted not in available:
        raise SafuriskSymbolUnavailableError(
            symbol=wanted,
            login=str(target["login"]),
            start_date=str(target["start_date"]),
            end_date=str(target["end_date"]),
        )


def _selected_symbol_count(symbols_response: dict[str, Any], target: dict[str, Any]) -> int | None:
    symbols = symbols_response.get("data")
    if not isinstance(symbols, list):
        return None
    wanted = str(target.get("symbol") or "").upper()
    for item in symbols:
        if not isinstance(item, dict):
            continue
        if str(item.get("symbol") or "").upper() != wanted:
            continue
        try:
            return int(item.get("count"))
        except (TypeError, ValueError):
            return None
    return None


def _safurisk_symbol_position(target: dict[str, Any]) -> str:
    return str((target.get("safurisk") or {}).get("position") or target.get("position") or "close")


async def fetch_riskhub(target: dict[str, Any]) -> dict[str, Any]:
    storage = BrowserStorageState(settings.riskhub_storage_state_path)
    client = ApiClient(
        base_url=settings.riskhub_api_base_url,
        web_origin=settings.riskhub_web_base_url,
        storage_state=storage,
    )
    params = {
        "start_date": target["start_date"],
        "end_date": target["end_date"],
        "login_server": f"{target['login']},{target['riskhub_server_id']}",
        "symbol": target["symbol"],
        "mode": target["riskhub"]["mode"],
        "action": target["riskhub"]["action"],
        "cmd": target["riskhub"]["cmd"],
        "time_decay_min": target["riskhub"]["time_decay_min"],
        "time_decay_max": target["riskhub"]["time_decay_max"],
        "time_ranges": "",
    }
    response = await client.get("/api/v1/time-decay/chart", params)
    response["_request_params"] = params
    return response


def _target_skipped_pass(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
    dimensions: dict[str, Any],
) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    reason = str(target.get("skip_reason") or dimensions.get("skip_reason") or NO_TRADE_SYMBOL_SKIP_REASON)
    target_symbol = target.get("symbol")
    summary_symbol = None if target_symbol == NO_TRADE_SYMBOL_PLACEHOLDER else target_symbol
    summary_dimensions = dict(dimensions)
    if target.get("symbol") == NO_TRADE_SYMBOL_PLACEHOLDER:
        summary_dimensions.pop("symbol", None)
    summary_dimensions["skip_reason"] = reason
    summary_dimensions["overview_symbol_missing"] = True

    summary = {
        "target_id": target_id,
        "login": target.get("login"),
        "symbol": summary_symbol,
        "target_symbol": target.get("symbol"),
        "start_date": target.get("start_date"),
        "end_date": target.get("end_date"),
        "position": target.get("position"),
        "position_label": target.get("position_label"),
        "safurisk_mt": target.get("safurisk_mt"),
        "riskhub_server_id": target.get("riskhub_server_id"),
        "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
        "riskhub_action": target.get("riskhub", {}).get("action"),
        "status": "PASS",
        "skip_time_decay": True,
        "skip_reason": reason,
        "no_trade_symbol": True,
        "max_abs_diff": None,
        "avg_abs_diff": None,
        "p95_abs_diff": None,
        "compared_points": 0,
        "common_points": 0,
        "missing_points": 0,
        "abnormal_points": 0,
        "count_mismatch": False,
        "dimensions": summary_dimensions,
        "search_conditions": {
            "login": target.get("login"),
            "symbol": summary_symbol,
            "position": target.get("position"),
            "position_label": target.get("position_label"),
            "safurisk_mt": target.get("safurisk_mt"),
            "riskhub_server_id": target.get("riskhub_server_id"),
            "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
            "riskhub_action": target.get("riskhub", {}).get("action"),
            "start_date": target.get("start_date"),
            "end_date": target.get("end_date"),
            "window": (monitor.compare_rule or {}).get("window"),
            "thresholds": (monitor.compare_rule or {}).get("thresholds"),
        },
        "account_source": summary_dimensions.get("account_source"),
        "account_group": summary_dimensions.get("account_group"),
        "priority": summary_dimensions.get("priority"),
    }
    write_json_artifact(run.id, target_id, "summary.json", summary)
    write_json_artifact(run.id, target_id, "details.json", [])
    return summary, []


def _target_symbol_unavailable_pass(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
    dimensions: dict[str, Any],
    exc: SafuriskSymbolUnavailableError,
) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    summary_dimensions = dict(dimensions)
    summary_dimensions["symbol_unavailable"] = True
    summary_dimensions["notice"] = exc.notice

    summary = {
        "target_id": target_id,
        "login": target.get("login"),
        "symbol": target.get("symbol"),
        "start_date": target.get("start_date"),
        "end_date": target.get("end_date"),
        "position": target.get("position"),
        "position_label": target.get("position_label"),
        "safurisk_mt": target.get("safurisk_mt"),
        "riskhub_server_id": target.get("riskhub_server_id"),
        "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
        "riskhub_action": target.get("riskhub", {}).get("action"),
        "status": "PASS",
        "notice": exc.notice,
        "symbol_unavailable": True,
        "unavailable_symbol": exc.symbol,
        "max_abs_diff": None,
        "avg_abs_diff": None,
        "p95_abs_diff": None,
        "compared_points": 0,
        "common_points": 0,
        "missing_points": 0,
        "abnormal_points": 0,
        "count_mismatch": False,
        "dimensions": summary_dimensions,
        "search_conditions": {
            "login": target.get("login"),
            "symbol": target.get("symbol"),
            "position": target.get("position"),
            "position_label": target.get("position_label"),
            "safurisk_mt": target.get("safurisk_mt"),
            "riskhub_server_id": target.get("riskhub_server_id"),
            "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
            "riskhub_action": target.get("riskhub", {}).get("action"),
            "start_date": target.get("start_date"),
            "end_date": target.get("end_date"),
            "window": (monitor.compare_rule or {}).get("window"),
            "thresholds": (monitor.compare_rule or {}).get("thresholds"),
        },
        "account_source": summary_dimensions.get("account_source"),
        "account_group": summary_dimensions.get("account_group"),
        "priority": summary_dimensions.get("priority"),
    }
    write_json_artifact(run.id, target_id, "summary.json", summary)
    write_json_artifact(run.id, target_id, "details.json", [])
    return summary, []


def _target_riskhub_no_exact_series_pass(
    monitor: Monitor,
    run: MonitorRun,
    target: dict[str, Any],
    dimensions: dict[str, Any],
    message: str,
) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    summary_dimensions = dict(dimensions)
    summary_dimensions["notice"] = RISKHUB_NO_EXACT_SERIES_NOTICE
    summary_dimensions["riskhub_no_exact_series"] = True
    summary_dimensions["riskhub_raw_error"] = message

    summary = {
        "target_id": target_id,
        "login": target.get("login"),
        "symbol": target.get("symbol"),
        "start_date": target.get("start_date"),
        "end_date": target.get("end_date"),
        "position": target.get("position"),
        "position_label": target.get("position_label"),
        "safurisk_mt": target.get("safurisk_mt"),
        "riskhub_server_id": target.get("riskhub_server_id"),
        "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
        "riskhub_action": target.get("riskhub", {}).get("action"),
        "status": "PASS",
        "notice": RISKHUB_NO_EXACT_SERIES_NOTICE,
        "riskhub_no_exact_series": True,
        "riskhub_raw_error": message,
        "max_abs_diff": None,
        "avg_abs_diff": None,
        "p95_abs_diff": None,
        "compared_points": 0,
        "common_points": 0,
        "missing_points": 0,
        "abnormal_points": 0,
        "count_mismatch": False,
        "dimensions": summary_dimensions,
        "search_conditions": {
            "login": target.get("login"),
            "symbol": target.get("symbol"),
            "position": target.get("position"),
            "position_label": target.get("position_label"),
            "safurisk_mt": target.get("safurisk_mt"),
            "riskhub_server_id": target.get("riskhub_server_id"),
            "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
            "riskhub_action": target.get("riskhub", {}).get("action"),
            "start_date": target.get("start_date"),
            "end_date": target.get("end_date"),
            "window": (monitor.compare_rule or {}).get("window"),
            "thresholds": (monitor.compare_rule or {}).get("thresholds"),
        },
        "account_source": summary_dimensions.get("account_source"),
        "account_group": summary_dimensions.get("account_group"),
        "priority": summary_dimensions.get("priority"),
    }
    write_json_artifact(run.id, target_id, "summary.json", summary)
    write_json_artifact(run.id, target_id, "details.json", [])
    return summary, []


def _target_error(target: dict[str, Any], error_type: str, message: str) -> tuple[dict[str, Any], list[CompareDetail]]:
    target_id = str(target["target_id"])
    dimensions = target_dimensions(target)
    return (
        {
            "target_id": target_id,
            "login": target.get("login"),
            "symbol": target.get("symbol"),
            "start_date": target.get("start_date"),
            "end_date": target.get("end_date"),
            "position": target.get("position"),
            "position_label": target.get("position_label"),
            "safurisk_mt": target.get("safurisk_mt"),
            "riskhub_server_id": target.get("riskhub_server_id"),
            "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
            "riskhub_action": target.get("riskhub", {}).get("action"),
            "status": "ERROR",
            "error_type": error_type,
            "error_message": message,
            "dimensions": dimensions,
            "search_conditions": {
                "login": target.get("login"),
                "symbol": target.get("symbol"),
                "position": target.get("position"),
                "position_label": target.get("position_label"),
                "safurisk_mt": target.get("safurisk_mt"),
                "riskhub_server_id": target.get("riskhub_server_id"),
                "safurisk_order_type": target.get("safurisk", {}).get("order_type"),
                "riskhub_action": target.get("riskhub", {}).get("action"),
                "start_date": target.get("start_date"),
                "end_date": target.get("end_date"),
            },
            "account_source": dimensions.get("account_source"),
            "account_group": dimensions.get("account_group"),
            "priority": dimensions.get("priority"),
        },
        [
            CompareDetail(
                target_id=target_id,
                time=-999999,
                left_value=None,
                right_value=None,
                diff=None,
                abs_diff=None,
                status=error_type,
                severity="P1",
                flags=[error_type],
            )
        ],
    )


def is_riskhub_no_exact_series_error(message: str) -> bool:
    return RISKHUB_NO_EXACT_SERIES_ERROR in str(message or "").lower()


def _http_status_error_message(exc: httpx.HTTPStatusError) -> str:
    status = exc.response.status_code
    body = exc.response.text[:300]
    request_url = str(exc.request.url)
    if status in {401, 403} and "sigmarisk.com.au" in request_url:
        return (
            "RiskHub 登录态无效或已过期，请重新登录 RiskHub 并刷新 .auth/riskhub.json。"
            f"原始错误：HTTP {status}: {body}"
        )
    if status in {401, 403} and "safurisk.com" in request_url:
        return (
            "Safurisk 登录态无效或已过期，请刷新 .auth/safurisk-prod.json。"
            f"原始错误：HTTP {status}: {body}"
        )
    return f"HTTP {status}: {body}"


def save_findings(
    db: Session,
    run: MonitorRun,
    monitor: Monitor,
    target: dict[str, Any],
    details: list[CompareDetail],
) -> None:
    for detail in details:
        if detail.status == "normal":
            continue
        title = finding_title(detail)
        db.add(
            Finding(
                id=new_id("finding"),
                run_id=run.id,
                monitor_id=monitor.id,
                target_id=str(target["target_id"]),
                severity=detail.severity,
                status="open",
                finding_type=detail.status,
                title=title,
                message=f"{target['target_id']} {title}",
                time_value=None if detail.time == -999999 else detail.time,
                left_value=detail.left_value,
                right_value=detail.right_value,
                diff=detail.diff,
                abs_diff=detail.abs_diff,
                flags=detail.flags,
                metadata_json={
                    "login": target.get("login"),
                    "symbol": target.get("symbol"),
                    "safurisk_mt": target.get("safurisk_mt"),
                    "riskhub_server_id": target.get("riskhub_server_id"),
                    "dimensions": target_dimensions(target),
                },
            )
        )
    db.commit()


def save_comparison_details(
    db: Session,
    run: MonitorRun,
    monitor: Monitor,
    target: dict[str, Any],
    details: list[CompareDetail],
) -> None:
    for detail in details:
        db.add(
            ComparisonDetail(
                id=new_id("detail"),
                run_id=run.id,
                monitor_id=monitor.id,
                target_id=str(target["target_id"]),
                time_value=None if detail.time == -999999 else detail.time,
                left_value=detail.left_value,
                right_value=detail.right_value,
                diff=detail.diff,
                abs_diff=detail.abs_diff,
                status=detail.status,
                severity=detail.severity,
                flags=detail.flags,
            )
        )
    db.commit()


def finding_title(detail: CompareDetail) -> str:
    if detail.status == "abnormal":
        context = _detail_context(detail)
        prefix = f"{context} " if context else ""
        if detail.time == -999999:
            return f"{prefix}abs diff {detail.abs_diff:.4f} exceeds threshold"
        return f"time={detail.time} {prefix}abs diff {detail.abs_diff:.4f} exceeds threshold"
    if detail.status.startswith("missing"):
        context = _detail_context(detail)
        prefix = f"{context} " if context else ""
        if detail.time == -999999:
            return f"{prefix}{detail.status}"
        return f"time={detail.time} {prefix}{detail.status}"
    if detail.status == "count_mismatch":
        return "trade count mismatch"
    return detail.status


def _detail_context(detail: CompareDetail) -> str:
    useful_flags = [flag for flag in detail.flags if flag.startswith("field:") or flag.startswith("key:")]
    return " ".join(useful_flags)


def create_incident_if_needed(db: Session, run: MonitorRun, monitor: Monitor) -> None:
    if run.status == "PASS":
        return
    severity = "P2" if run.status == "FAIL" else "P3"
    if run.status == "ERROR":
        severity = "P1"
    upsert_incident(
        db,
        monitor_id=monitor.id,
        run_id=run.id,
        target_id=None,
        severity=severity,
        title=f"{monitor.title} {run.status}",
        message=(
            f"targets={run.total_targets}, fail={run.fail_targets}, warn={run.warn_targets}, "
            f"error={run.error_targets}, max_abs_diff={run.max_abs_diff}"
        ),
        dedup_key=f"{monitor.id}:{run.status}",
    )


def create_run_error_incident(db: Session, run: MonitorRun, monitor: Monitor, error_message: str) -> None:
    upsert_incident(
        db,
        monitor_id=monitor.id,
        run_id=run.id,
        target_id=None,
        severity="P1",
        title=f"{monitor.title} run error",
        message=error_message,
        dedup_key=f"{monitor.id}:run_error",
    )


def aggregate_status(statuses: list[str]) -> str:
    if statuses and all(status == "ERROR" for status in statuses):
        return "ERROR"
    if any(status in {"FAIL", "ERROR"} for status in statuses):
        return "FAIL"
    if any(status == "WARN" for status in statuses):
        return "WARN"
    return "PASS"


def _max_or_none(values: Any) -> float | None:
    values = list(values)
    return max(values) if values else None


def latest_run_for_monitor(db: Session, monitor_id: str) -> MonitorRun | None:
    return (
        db.query(MonitorRun)
        .filter(MonitorRun.monitor_id == monitor_id)
        .order_by(desc(MonitorRun.started_at))
        .first()
    )
