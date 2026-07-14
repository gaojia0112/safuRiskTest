from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.config import settings
from app.db.models import Monitor
from app.domain.time_decay_symbols import (
    CATEGORY_ALL,
    CATEGORY_NONE,
    TIME_DECAY_SYMBOL_CATEGORIES,
    normalize_time_decay_symbol_category,
    time_decay_symbol_category,
    time_decay_symbols_for_category,
)
from app.services.auth_state import BrowserStorageState
from app.services.http_client import (
    SAFURISK_AUTH_TOKEN_KEY,
    SAFURISK_AUTH_USER_KEY,
    SAFURISK_REFRESH_TOKEN_KEY,
    TOKEN_EXPIRED_CODES,
)


BUSINESS_DATE_TZ = ZoneInfo("Asia/Shanghai")
_PLAYWRIGHT_THREAD_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="client-financials-playwright")


@dataclass(frozen=True)
class TargetResolution:
    targets: list[dict[str, Any]]
    source_config: dict[str, Any]
    stats: dict[str, Any]
    warnings: list[str]


DIMENSION_KEYS = [
    "login",
    "account_id",
    "symbol",
    "currency",
    "wallet_type",
    "business_time",
    "safurisk_mt",
    "riskhub_server_id",
    "account_group",
    "account_source",
    "source_system",
    "priority",
    "region",
    "platform",
    "business_unit",
    "source_rank",
    "symbol_rank",
    "symbol_category",
    "target_source_mode",
    "net_lots",
    "long_lots",
    "short_lots",
    "selected_symbol_close_count",
    "selected_symbol_count",
    "safurisk_symbol_count",
    "safurisk_symbol_close_count",
    "riskhub_symbol_count",
    "position",
    "position_label",
    "safurisk_order_type",
    "riskhub_action",
]


_RISKHUB_SERVER_ID_CACHE: dict[str, int] = {}
NO_TRADE_SYMBOL_PLACEHOLDER = "__NO_SYMBOL__"
NO_TRADE_SYMBOL_SKIP_REASON = "此用户当前无交易symbol"
SAFURISK_TIME_DECAY_SYMBOLS_PATH = "/api/reports/client-financials/time-decay/symbols"
TIME_DECAY_POSITION_MODES = [
    {
        "position": "close",
        "label": "close",
        "safurisk_order_type": 2,
        "safurisk_position": "close",
        "riskhub_action": 0,
        "riskhub_position": "close",
    },
    {
        "position": "open",
        "label": "open",
        "safurisk_order_type": 1,
        "safurisk_position": "open",
        "riskhub_action": 1,
        "riskhub_position": "open",
    },
    {
        "position": "close&open",
        "label": "close&open",
        "safurisk_order_type": 0,
        "safurisk_position": "close&open",
        "riskhub_action": "0,1",
        "riskhub_position": "close&open",
    },
]


def resolve_monitor_targets(
    monitor: Monitor,
    date_range_override: dict[str, str] | None = None,
    runtime_include_logins: list[dict[str, Any]] | None = None,
    runtime_overview_source: str | None = None,
    runtime_target_source_page: str | None = None,
    runtime_overview_symbol_category: str | None = None,
    runtime_overview_symbols: list[str] | None = None,
    runtime_target_limit: int | None = None,
    runtime_target_offset: int | None = None,
) -> TargetResolution:
    schema = monitor.schema_definition or {}
    config = schema.get("target_resolution") or {}
    warnings: list[str] = []
    resolved: list[dict[str, Any]] = []

    sources = config.get("sources") or []
    enabled_sources = [source for source in sources if source.get("enabled", True)]
    selected_source_page = runtime_target_source_page or "watch-list"
    enabled_sources = [
        source for source in enabled_sources
        if _source_matches_runtime_page(source, selected_source_page)
    ]
    defaults = config.get("defaults") or {}
    target_key = config.get("target_key") or []

    resolved_sources: list[dict[str, Any]] = []
    for source in enabled_sources:
        source_type = str(source.get("type") or "static")
        source_id = str(source.get("id") or source_type)
        if source_type in {"static", "inline"}:
            raw_targets = source.get("targets") or []
            source_mode = "configured_targets"
        elif source_type == "safurisk_client_financials_api":
            source = _with_runtime_overview_source(source, runtime_overview_source)
            source = _with_runtime_target_limit(source, runtime_target_limit)
            source = _with_runtime_target_offset(source, runtime_target_offset)
            raw_targets, source_mode = _resolve_safurisk_client_financials_targets(
                source=source,
                warnings=warnings,
            )
        elif source_type == "safurisk_overview_api":
            source = _with_runtime_target_source_page(source, selected_source_page)
            source = _with_runtime_trade_report_date_range(source, date_range_override)
            source = _with_runtime_include_logins(source, runtime_include_logins)
            source = _with_runtime_overview_source(source, runtime_overview_source)
            source = _with_runtime_overview_symbol_category(source, runtime_overview_symbol_category)
            source = _with_runtime_overview_symbols(source, runtime_overview_symbols)
            source = _with_runtime_target_limit(source, runtime_target_limit)
            source = _with_runtime_target_offset(source, runtime_target_offset)
            raw_targets, source_mode = _resolve_safurisk_overview_targets(
                source=source,
                warnings=warnings,
            )
        else:
            warnings.append(
                f"target source {source_id} uses {source_type}, resolver is designed but not implemented yet"
            )
            continue

        source_id = str(source.get("id") or source_id)
        source_limit = _positive_int(source.get("target_limit") or source.get("limit"))
        if source_limit is not None and source_type != "safurisk_overview_api":
            raw_targets = raw_targets[:source_limit]
        resolved_sources.append(
            {
                "id": source_id,
                "type": source_type,
                "mode": source_mode,
                "configured_limit": source_limit,
                "resolved_targets": len(raw_targets),
                "page_url": source.get("page_url"),
                "description": source.get("description"),
            }
        )
        for raw_target in raw_targets:
            target = _normalize_target(raw_target, defaults, source_id, source_type, target_key)
            if target is not None:
                resolved.append(target)

    if not resolved and monitor.targets and not enabled_sources:
        for raw_target in monitor.targets or []:
            target = _normalize_target(
                raw_target,
                defaults,
                source_id="monitor.targets",
                source_type="legacy_inline",
                target_key=target_key,
            )
            if target is not None:
                resolved.append(target)

    if date_range_override:
        _apply_manual_date_range_override(resolved, date_range_override)

    resolved = _expand_safurisk_time_decay_symbols(resolved, warnings)
    resolved = _expand_time_decay_positions(resolved)
    deduped = _dedupe_targets(resolved)
    stats = target_dimension_stats(deduped)
    stats["by_target_source_mode"] = _count_by_dimension(deduped, "target_source_mode")
    stats["resolved_sources"] = resolved_sources
    stats["enabled_source_count"] = len(enabled_sources)
    return TargetResolution(
        targets=deduped,
        source_config=config,
        stats=stats,
        warnings=warnings,
    )


def _with_runtime_include_logins(
    source: dict[str, Any],
    runtime_include_logins: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    if not runtime_include_logins:
        return source

    merged = dict(source)
    configured_items = list(source.get("include_logins") or source.get("extra_logins") or [])
    configured_specs = _included_overview_login_specs({"include_logins": configured_items})
    for item in runtime_include_logins:
        if not isinstance(item, dict):
            continue
        login = _string_value(item.get("login"))
        if not login:
            continue
        configured_specs[login] = {
            **configured_specs.get(login, {}),
            **item,
            "runtime": True,
        }
    merged["include_logins"] = list(configured_specs.values())
    return merged


def _with_runtime_overview_source(source: dict[str, Any], runtime_overview_source: str | None) -> dict[str, Any]:
    if not runtime_overview_source:
        return source
    merged = dict(source)
    merged["overview_source_filter"] = runtime_overview_source
    return merged


def _with_runtime_overview_symbols(source: dict[str, Any], runtime_overview_symbols: list[str] | None) -> dict[str, Any]:
    symbols = _overview_symbol_filters({"overview_symbol_filters": runtime_overview_symbols or []})
    if not symbols:
        return source
    merged = dict(source)
    merged["overview_symbol_filters"] = symbols
    merged["overview_symbol_filter_category"] = "custom"
    merged["dedupe_symbol_targets_by_symbol"] = True
    return merged


def _with_runtime_overview_symbol_category(source: dict[str, Any], runtime_category: str | None) -> dict[str, Any]:
    category = normalize_time_decay_symbol_category(runtime_category)
    if not category or category == CATEGORY_NONE:
        return source
    symbols = time_decay_symbols_for_category(category)
    if not symbols:
        return source
    merged = dict(source)
    merged["overview_symbol_filters"] = symbols
    merged["overview_symbol_filter_category"] = category
    merged["dedupe_symbol_targets_by_symbol"] = True
    safurisk_config = dict(merged.get("safurisk") or {})
    safurisk_config["validate_symbols"] = False
    merged["safurisk"] = safurisk_config
    return merged


def _with_runtime_target_source_page(source: dict[str, Any], runtime_target_source_page: str) -> dict[str, Any]:
    if runtime_target_source_page not in {"overview", "trade-reports"}:
        return source
    merged = dict(source)
    if runtime_target_source_page == "trade-reports":
        merged.update(
            {
                "id": "safurisk_trade_reports_symbol_top_n",
                "description": "从 Safurisk Trade Reports 页面按 Symbol 查询 login/source 明细，再按现有 Time Decay 逻辑执行对比。",
                "page_url": "https://safurisk.com/reports/trade-reports",
                "endpoint_path": "/api/reports/trade-reports/list",
                "export_enabled": False,
                "resolver_mode": "live_trade_reports_symbol_filter",
                "request_params": {"page": 1},
                "page_size_param": "pageSize",
                "source_param": "source",
                "source_request_values": {"MT4Live": 41, "MT5Live": 51},
                "preserve_order": True,
                "sort_field": "closeTime",
                "account_group": "trade_reports_symbol_filter",
            }
        )
    else:
        merged.update(
            {
                "id": "safurisk_overview_symbol_top_n",
                "description": "从 Safurisk Overview 页面按 Symbol Filters 查询 login/source 明细，再按现有 Time Decay 逻辑执行对比。",
                "page_url": "https://safurisk.com/",
                "endpoint_path": "/api/home/overview",
                "export_endpoint_path": "/api/home/overview/export",
                "resolver_mode": "live_overview_net_lots_desc",
                "request_params": {"page": 1, "groupBy": ["login", "group", "name"]},
                "page_size_param": "pageSize",
                "source_param": "source",
                "source_request_values": {"MT4Live": 41, "MT5Live": 51},
                "preserve_order": False,
                "sort_field": "netLots",
                "account_group": "overview_symbol_filter",
            }
        )
    return merged


def _with_runtime_trade_report_date_range(source: dict[str, Any], date_range_override: dict[str, str] | None) -> dict[str, Any]:
    if "/api/reports/trade-reports/list" not in str(source.get("endpoint_path") or ""):
        return source
    if not date_range_override:
        return source
    start_date = str(date_range_override.get("start_date") or "").strip()
    end_date = str(date_range_override.get("end_date") or "").strip()
    if not start_date or not end_date:
        return source
    merged = dict(source)
    request_params = dict(source.get("request_params") or {})
    request_params["closeTimeStart"] = f"{start_date} 00:00:00"
    request_params["closeTimeEnd"] = f"{end_date} 23:59:59"
    merged["request_params"] = request_params
    return merged


def _source_matches_runtime_page(source: dict[str, Any], runtime_target_source_page: str) -> bool:
    source_id = str(source.get("id") or "").lower()
    page_url = str(source.get("page_url") or "").rstrip("/").lower()
    if runtime_target_source_page == "overview":
        return source.get("type") == "safurisk_overview_api"
    if runtime_target_source_page == "trade-reports":
        return source.get("type") == "safurisk_overview_api"
    if runtime_target_source_page == "watch-list":
        return "watchlist" in source_id or page_url.endswith("/watch-list")
    if runtime_target_source_page == "client-financials":
        return "client_financials" in source_id or "client-financials" in page_url
    return False


def _with_runtime_target_limit(source: dict[str, Any], runtime_target_limit: int | None) -> dict[str, Any]:
    if runtime_target_limit is None:
        return source
    merged = dict(source)
    merged["target_limit"] = runtime_target_limit
    target_selection = dict(source.get("target_selection") or {})
    target_selection["limit"] = runtime_target_limit
    merged["target_selection"] = target_selection
    return merged


def _with_runtime_target_offset(source: dict[str, Any], runtime_target_offset: int | None) -> dict[str, Any]:
    if runtime_target_offset is None:
        return source
    merged = dict(source)
    merged["target_offset"] = runtime_target_offset
    target_selection = dict(source.get("target_selection") or {})
    target_selection["offset"] = runtime_target_offset
    merged["target_selection"] = target_selection
    return merged


def target_dimension_stats(targets: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "total": len(targets),
        "by_symbol": _count_by(targets, "symbol"),
        "by_currency": _count_by(targets, "currency"),
        "by_wallet_type": _count_by(targets, "wallet_type"),
        "by_safurisk_mt": _count_by(targets, "safurisk_mt"),
        "by_riskhub_server_id": _count_by(targets, "riskhub_server_id"),
        "by_account_group": _count_by_dimension(targets, "account_group"),
        "by_account_source": _count_by_dimension(targets, "account_source"),
        "by_source_system": _count_by_dimension(targets, "source_system"),
        "by_priority": _count_by_dimension(targets, "priority"),
        "dimension_keys": DIMENSION_KEYS,
    }


def run_dimension_summary(target_summaries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "total_targets": len(target_summaries),
        "by_status": _count_summary_by(target_summaries, "status"),
        "by_symbol": _count_summary_dimension(target_summaries, "symbol"),
        "by_currency": _count_summary_dimension(target_summaries, "currency"),
        "by_wallet_type": _count_summary_dimension(target_summaries, "wallet_type"),
        "by_safurisk_mt": _count_summary_dimension(target_summaries, "safurisk_mt"),
        "by_riskhub_server_id": _count_summary_dimension(target_summaries, "riskhub_server_id"),
        "by_account_group": _count_summary_dimension(target_summaries, "account_group"),
        "by_account_source": _count_summary_dimension(target_summaries, "account_source"),
        "by_source_system": _count_summary_dimension(target_summaries, "source_system"),
        "by_priority": _count_summary_dimension(target_summaries, "priority"),
        "top_max_abs_diff": _top_targets(target_summaries, "max_abs_diff"),
        "top_missing_points": _top_targets(target_summaries, "missing_points"),
        "top_abnormal_points": _top_targets(target_summaries, "abnormal_points"),
    }


def target_dimensions(target: dict[str, Any]) -> dict[str, Any]:
    dimensions = dict(target.get("dimensions") or {})
    for key in DIMENSION_KEYS:
        if key in target and key not in dimensions:
            dimensions[key] = target[key]
    dimensions.setdefault("account_group", "default")
    dimensions.setdefault("account_source", target.get("account_source") or "unknown")
    dimensions.setdefault("priority", "normal")
    return {key: value for key, value in dimensions.items() if value is not None}


def _expand_safurisk_time_decay_symbols(
    targets: list[dict[str, Any]],
    warnings: list[str],
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, str, str], list[dict[str, Any]]] = {}
    group_order: list[tuple[str, str, str, str, str]] = []
    passthrough: list[dict[str, Any]] = []

    for target in targets:
        if not _should_expand_safurisk_symbols(target):
            passthrough.append(target)
            continue
        key = _safurisk_symbol_group_key(target)
        if key not in groups:
            groups[key] = []
            group_order.append(key)
        groups[key].append(target)

    if not groups:
        return targets

    client = _SafuriskSyncClient(
        base_url=settings.safurisk_base_url,
        storage_state=BrowserStorageState(settings.safurisk_storage_state_path),
    )
    expanded: list[dict[str, Any]] = []
    for key in group_order:
        group = groups[key]
        base_target = group[0]
        try:
            symbol_rows = _fetch_safurisk_symbol_rows(client, base_target)
        except Exception as exc:
            warnings.append(
                f"target source safurisk_overview_api failed to expand symbols "
                f"for login={base_target.get('login')}: {exc}"
            )
            expanded.extend(group)
            continue

        if not symbol_rows:
            if _requires_symbol_expansion(base_target):
                expanded.append(_target_for_missing_symbols(base_target))
            else:
                expanded.extend(group)
            continue

        existing_by_symbol = {
            str(target.get("symbol") or "").upper(): target
            for target in group
            if target.get("symbol") and target.get("symbol") != NO_TRADE_SYMBOL_PLACEHOLDER
        }
        seen_symbols: set[str] = set()
        resolved_symbol_rows = []
        for item in symbol_rows:
            symbol = _first_string_value(item, ["symbol", "name", "coreSym", "core_sym"])
            symbol_key = symbol.upper()
            if not symbol or symbol_key in seen_symbols:
                continue
            seen_symbols.add(symbol_key)
            resolved_symbol_rows.append((symbol, _symbol_close_count(item)))

        if not resolved_symbol_rows:
            if _requires_symbol_expansion(base_target):
                expanded.append(_target_for_missing_symbols(base_target))
            else:
                expanded.extend(group)
            continue

        total = len(resolved_symbol_rows)
        for index, (symbol, close_count) in enumerate(resolved_symbol_rows, start=1):
            source_target = existing_by_symbol.get(symbol.upper()) or base_target
            expanded.append(_target_for_expanded_symbol(source_target, symbol, close_count, index, total))

    return expanded + passthrough


def _should_expand_safurisk_symbols(target: dict[str, Any]) -> bool:
    source = target.get("target_source") or {}
    if source.get("type") not in {"safurisk_overview_api", "safurisk_client_financials_api"}:
        return False
    if not target.get("login") or not target.get("safurisk_mt"):
        return False
    if not target.get("start_date") or not target.get("end_date"):
        return False
    safurisk_config = target.get("safurisk") or {}
    return safurisk_config.get("validate_symbols", True) is not False


def _safurisk_symbol_group_key(target: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        str(target.get("login") or ""),
        str(target.get("safurisk_mt") or ""),
        str(target.get("start_date") or ""),
        str(target.get("end_date") or ""),
        str((target.get("safurisk") or {}).get("position") or target.get("position") or "close"),
    )


def _fetch_safurisk_symbol_rows(client: _SafuriskSyncClient, target: dict[str, Any]) -> list[dict[str, Any]]:
    payload = client.get_json(
        SAFURISK_TIME_DECAY_SYMBOLS_PATH,
        params={
            "mt": int(target["safurisk_mt"]),
            "login": int(target["login"]),
            "startDate": target["start_date"],
            "endDate": target["end_date"],
            "position": (target.get("safurisk") or {}).get("position") or target.get("position") or "close",
        },
    )
    _raise_for_safurisk_business_error(payload, "Safurisk Time Decay symbols API")
    rows = payload.get("data")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _target_for_expanded_symbol(
    base_target: dict[str, Any],
    symbol: str,
    close_count: int | None,
    symbol_rank: int,
    symbol_total: int,
) -> dict[str, Any]:
    target = deepcopy(base_target)
    login = target.get("login")
    safurisk_mt = target.get("safurisk_mt")
    riskhub_server_id = target.get("riskhub_server_id")
    target["target_id"] = f"time_decay_{login}_{safurisk_mt}_{riskhub_server_id}_{symbol}"
    target["symbol"] = symbol
    target["skip_time_decay"] = False
    target["skip_reason"] = None
    target["overview_symbol_missing"] = False
    target["symbol_rank"] = symbol_rank
    target["symbol_total"] = symbol_total
    target["expanded_from_symbols_api"] = True
    if close_count is not None:
        target["selected_symbol_close_count"] = close_count

    dimensions = dict(target.get("dimensions") or {})
    dimensions.pop("skip_reason", None)
    dimensions["symbol"] = symbol
    dimensions["overview_symbol"] = symbol
    dimensions["overview_symbol_missing"] = False
    dimensions["symbol_rank"] = symbol_rank
    dimensions["symbol_total"] = symbol_total
    dimensions["symbol_source"] = "safurisk_time_decay_symbols"
    if close_count is not None:
        dimensions["selected_symbol_close_count"] = close_count
    target["dimensions"] = target_dimensions({**target, "dimensions": dimensions})
    return target


def _target_for_missing_symbols(base_target: dict[str, Any]) -> dict[str, Any]:
    target = deepcopy(base_target)
    login = target.get("login")
    safurisk_mt = target.get("safurisk_mt")
    riskhub_server_id = target.get("riskhub_server_id")
    target["target_id"] = f"time_decay_{login}_{safurisk_mt}_{riskhub_server_id}_{NO_TRADE_SYMBOL_PLACEHOLDER}"
    target["symbol"] = NO_TRADE_SYMBOL_PLACEHOLDER
    target["skip_time_decay"] = True
    target["skip_reason"] = NO_TRADE_SYMBOL_SKIP_REASON
    target["overview_symbol_missing"] = True
    target["symbol_rank"] = 1
    target["symbol_total"] = 0

    dimensions = dict(target.get("dimensions") or {})
    dimensions["symbol"] = NO_TRADE_SYMBOL_PLACEHOLDER
    dimensions["overview_symbol_missing"] = True
    dimensions["skip_reason"] = NO_TRADE_SYMBOL_SKIP_REASON
    dimensions["symbol_rank"] = 1
    dimensions["symbol_total"] = 0
    dimensions["symbol_source"] = "safurisk_time_decay_symbols"
    target["dimensions"] = target_dimensions({**target, "dimensions": dimensions})
    return target


def _expand_time_decay_positions(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    expanded: list[dict[str, Any]] = []
    for target in targets:
        if not _should_expand_time_decay_positions(target):
            expanded.append(target)
            continue
        allowed_modes = _position_modes_from_value(target.get("position_modes"))
        for mode in TIME_DECAY_POSITION_MODES:
            if allowed_modes and str(mode["position"]) not in allowed_modes:
                continue
            expanded.append(_target_for_position_mode(target, mode))
    return expanded


def _should_expand_time_decay_positions(target: dict[str, Any]) -> bool:
    if target.get("skip_time_decay"):
        return {"login", "symbol", "safurisk_mt", "riskhub_server_id"}.issubset(target)
    return {"login", "symbol", "safurisk_mt", "riskhub_server_id"}.issubset(target)


def _requires_symbol_expansion(target: dict[str, Any]) -> bool:
    return bool(target.get("requires_symbol_expansion") or (target.get("dimensions") or {}).get("requires_symbol_expansion"))


def _target_for_position_mode(base_target: dict[str, Any], mode: dict[str, Any]) -> dict[str, Any]:
    target = deepcopy(base_target)
    position = str(mode["position"])
    target["position"] = position
    target["position_label"] = str(mode["label"])
    target["position_mode"] = position
    target["target_id"] = f"{base_target['target_id']}_{_target_id_part(position)}"

    target.setdefault("safurisk", {})
    target["safurisk"]["order_type"] = int(mode["safurisk_order_type"])
    target["safurisk"]["position"] = str(mode["safurisk_position"])

    target.setdefault("riskhub", {})
    target["riskhub"]["action"] = mode["riskhub_action"]
    target["riskhub"]["position"] = str(mode["riskhub_position"])

    dimensions = dict(target.get("dimensions") or {})
    dimensions["position"] = position
    dimensions["position_label"] = str(mode["label"])
    dimensions["safurisk_order_type"] = int(mode["safurisk_order_type"])
    dimensions["riskhub_action"] = str(mode["riskhub_action"])
    target["dimensions"] = target_dimensions({**target, "dimensions": dimensions})
    return target


def _target_id_part(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(value or "unknown")).strip("_").lower() or "unknown"


def _included_overview_login_specs(source: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw_items = source.get("include_logins") or source.get("extra_logins") or []
    specs: dict[str, dict[str, Any]] = {}
    for item in raw_items:
        if isinstance(item, dict):
            login = _string_value(item.get("login"))
            spec = dict(item)
        else:
            login = _string_value(item)
            spec = {"login": login}
        if not login:
            continue
        specs[login] = spec
    return specs


def _apply_included_overview_login_spec(row: dict[str, Any], spec: dict[str, Any]) -> None:
    position_modes = _position_modes_from_value(spec.get("position_modes") or spec.get("positions"))
    if position_modes:
        row["__position_modes"] = position_modes
    if spec.get("symbol") and not _first_string_value(row, ["symbol", "coreSym", "core_sym"]):
        row["symbol"] = spec["symbol"]
    if spec.get("safurisk_mt") and not _positive_int(_first_present(row, ["mt", "mtServer", "safurisk_mt", "server_id"])):
        row["mt"] = spec["safurisk_mt"]


def _position_modes_from_value(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    values = value if isinstance(value, list) else [value]
    modes: list[str] = []
    for item in values:
        text = str(item or "").strip().lower().replace("_", "&")
        aliases = {
            "close": "close",
            "open": "open",
            "close&open": "close&open",
            "open&close": "close&open",
            "close-open": "close&open",
            "open-close": "close&open",
        }
        mode = aliases.get(text)
        if mode and mode not in modes:
            modes.append(mode)
    return modes


def _symbol_close_count(item: dict[str, Any]) -> int | None:
    for key in ("count", "close_count", "closeCount", "total", "value"):
        value = _positive_int(item.get(key))
        if value is not None:
            return value
    return None


def _resolve_safurisk_overview_targets(
    source: dict[str, Any],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], str]:
    source_id = str(source.get("id") or "safurisk_overview_api")
    mode = str(source.get("resolver_mode") or "live_overview_net_lots_desc")
    source_label = _safurisk_target_source_label(source)
    try:
        rows = _fetch_safurisk_overview_rows(source)
    except Exception as exc:
        warnings.append(f"target source {source_id} failed to load {source_label} rows: {exc}")
        return [], "live_overview_error"

    if not rows:
        warnings.append(f"target source {source_id} returned no {source_label} rows")
        return [], "live_overview_empty"

    overview_source_filter = _overview_source_filter(source)
    if overview_source_filter:
        rows = [row for row in rows if _overview_source_matches(row.get("source"), overview_source_filter)]
        if not rows:
            warnings.append(f"target source {source_id} returned no {source_label} rows for source={overview_source_filter}")
            return [], "live_overview_empty"

    overview_symbol_filters = _overview_symbol_filters(source)
    symbol_target_mode = bool(
        (source.get("dedupe_symbol_targets_by_symbol") or source.get("dedupe_symbol_targets_by_login"))
        and overview_symbol_filters
    )
    rows = [dict(row, __row_index=index) for index, row in enumerate(rows)]
    preserve_order = bool(source.get("preserve_order"))
    sort_field = str(source.get("sort_field") or "netLots")
    sorted_rows = rows if preserve_order else sorted(rows, key=lambda row: _number_value(row.get(sort_field)), reverse=True)
    target_limit = _positive_int(source.get("target_limit") or source.get("limit"))
    target_offset = _non_negative_int(source.get("target_offset") or source.get("offset")) or 0

    selected_logins: list[str] = []
    selected_login_set: set[str] = set()
    rows_for_selected_logins: list[dict[str, Any]]
    if symbol_target_mode:
        rows_for_selected_logins = _select_symbol_filter_target_rows(
            sorted_rows,
            target_limit=target_limit,
            target_offset=target_offset,
            balance_categories=source.get("overview_symbol_filter_category") == CATEGORY_ALL,
        )
        selected_logins = [
            _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            for row in rows_for_selected_logins
        ]
        selected_login_set = {login for login in selected_logins if login}
    else:
        skipped_logins = 0
        for row in sorted_rows:
            if target_limit is not None and len(selected_logins) >= target_limit:
                break
            login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            if not login or login in selected_login_set:
                continue
            if skipped_logins < target_offset:
                skipped_logins += 1
                continue
            selected_logins.append(login)
            selected_login_set.add(login)

    included_login_specs = _included_overview_login_specs(source)
    extra_included_login_set: set[str] = set()
    for login, spec in included_login_specs.items():
        if login in selected_login_set:
            continue
        selected_logins.append(login)
        selected_login_set.add(login)
        extra_included_login_set.add(login)

    login_rank = {login: index + 1 for index, login in enumerate(selected_logins)}
    found_logins: set[str] = set()
    if not symbol_target_mode:
        rows_for_selected_logins = []
        for row in sorted_rows:
            login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            if login not in selected_login_set:
                continue
            found_logins.add(login)
            row_copy = dict(row)
            if login in extra_included_login_set:
                _apply_included_overview_login_spec(row_copy, included_login_specs.get(login) or {})
            rows_for_selected_logins.append(row_copy)
    else:
        found_logins = {
            _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            for row in rows_for_selected_logins
        }
    for login in selected_logins:
        if login in found_logins or login not in included_login_specs:
            continue
        spec = included_login_specs[login]
        synthetic_row = {
            "login": login,
            "symbol": spec.get("symbol") or source.get("default_symbol") or "GBPUSD",
            "mt": spec.get("safurisk_mt") or source.get("safurisk_mt"),
            "netLots": spec.get("net_lots") or 0,
            "source": "manual_include_logins",
        }
        _apply_included_overview_login_spec(synthetic_row, spec)
        rows_for_selected_logins.append(synthetic_row)
    if symbol_target_mode:
        pass
    elif preserve_order:
        rows_for_selected_logins.sort(
            key=lambda row: (
                login_rank.get(_string_value(_first_present(row, ["login", "account_login", "mt_login"])), 0),
                _positive_int(row.get("__row_index")) or 0,
            )
        )
    else:
        rows_for_selected_logins.sort(
            key=lambda row: (
                login_rank.get(_string_value(_first_present(row, ["login", "account_login", "mt_login"])), 0),
                -_number_value(row.get(sort_field)),
                _first_string_value(row, ["symbol", "coreSym", "core_sym"]).upper(),
            )
        )

    seen_login_symbols: set[tuple[str, str]] = set()
    seen_symbol_targets: set[str] = set()
    targets: list[dict[str, Any]] = []
    for row in rows_for_selected_logins:
        login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
        symbol = _first_string_value(row, ["symbol", "coreSym", "core_sym"])
        symbol_key = _canonical_symbol_filter_value(symbol) if symbol else NO_TRADE_SYMBOL_PLACEHOLDER
        if symbol_target_mode:
            if symbol_key in seen_symbol_targets:
                continue
            seen_symbol_targets.add(symbol_key)
        if row.get("__symbol_missing"):
            targets.append(
                _missing_symbol_filter_target(
                    row=row,
                    source=source,
                    index=len(targets),
                    position_modes=_position_modes_from_value(row.get("__position_modes")),
                )
            )
            continue
        safurisk_mt = _positive_int(_first_present(row, ["mt", "mtServer", "safurisk_mt", "server_id"])) or _positive_int(
            source.get("safurisk_mt")
        )
        riskhub_server_id = _riskhub_server_id_for_mt(source, safurisk_mt) or _riskhub_server_id_for_login(source, login)
        if not symbol_target_mode and (login, symbol_key) in seen_login_symbols:
            continue
        seen_login_symbols.add((login, symbol_key))
        skip_time_decay = not symbol
        resolved_symbol = symbol or str(source.get("no_symbol_placeholder") or NO_TRADE_SYMBOL_PLACEHOLDER)
        if safurisk_mt is None or riskhub_server_id is None:
            warnings.append(
                f"target source {source_id} skipped login={login}: missing Safurisk/RiskHub server mapping"
            )
            continue

        net_lots = _number_value(row.get(sort_field))
        long_lots = _number_value(row.get("longLots"))
        short_lots = _number_value(row.get("shortLots"))
        skip_reason = NO_TRADE_SYMBOL_SKIP_REASON if skip_time_decay else None
        position_modes = _position_modes_from_value(row.get("__position_modes"))
        symbol_category = _overview_symbol_category_for_row(row, symbol)
        safurisk_config = dict(source.get("safurisk") or {})
        targets.append(
            _with_overview_source(
                {
                    "target_id": f"time_decay_{login}_{safurisk_mt}_{riskhub_server_id}_{resolved_symbol}",
                    "login": login,
                    "safurisk_mt": safurisk_mt,
                    "riskhub_server_id": riskhub_server_id,
                    "symbol": resolved_symbol,
                    "source": row.get("source"),
                    "skip_time_decay": skip_time_decay,
                    "skip_reason": skip_reason,
                    "overview_symbol_missing": skip_time_decay,
                    "symbol_category": symbol_category,
                    "net_lots": net_lots,
                    "long_lots": long_lots,
                    "short_lots": short_lots,
                    **({"safurisk": safurisk_config} if safurisk_config else {}),
                    **({"position_modes": position_modes} if position_modes else {}),
                    "source_rank": login_rank.get(login),
                    "symbol_rank": sum(1 for item in targets if item.get("login") == login) + 1,
                    "overview_row_id": row.get("id"),
                    "overview_row": {
                        key: row.get(key)
                        for key in [
                            "id",
                            "login",
                            "symbol",
                            "coreSym",
                            "mt",
                            "mtServer",
                            "netLots",
                            "longLots",
                            "shortLots",
                            "source",
                            "server",
                            "book",
                            "group",
                            "coreGroup",
                            "country",
                            "__symbol_filter",
                            "__symbol_category",
                        ]
                        if key in row
                    },
                    "dimensions": {
                        "net_lots": net_lots,
                        "long_lots": long_lots,
                        "short_lots": short_lots,
                        "overview_symbol": symbol or None,
                        "overview_source": row.get("source"),
                        "skip_reason": skip_reason,
                        "overview_symbol_missing": skip_time_decay or None,
                        "symbol_category": symbol_category,
                        "source_rank": login_rank.get(login),
                        "symbol_rank": sum(1 for item in targets if item.get("login") == login) + 1,
                        "overview_source_filter": overview_source_filter,
                        "overview_symbol_filter": row.get("__symbol_filter"),
                    },
                },
                source=source,
                index=len(targets),
            )
        )

    if not targets:
        warnings.append(f"target source {source_id} had {source_label} rows but no rows could be mapped to targets")
        return [], "live_overview_unmapped"
    return targets, mode


def _missing_symbol_filter_target(
    *,
    row: dict[str, Any],
    source: dict[str, Any],
    index: int,
    position_modes: list[str],
) -> dict[str, Any]:
    symbol = _first_string_value(row, ["symbol", "coreSym", "core_sym"]) or str(row.get("__symbol_filter") or NO_TRADE_SYMBOL_PLACEHOLDER)
    symbol_category = _overview_symbol_category_for_row(row, symbol)
    skip_reason = str(row.get("__skip_reason") or f"Trade Reports未找到 {symbol} 可用login")
    target = {
        "target_id": f"time_decay_missing_{_canonical_symbol_filter_value(symbol)}",
        "login": "-",
        "safurisk_mt": 0,
        "riskhub_server_id": 0,
        "symbol": symbol,
        "source": row.get("source") or "trade_reports",
        "skip_time_decay": True,
        "skip_reason": skip_reason,
        "overview_symbol_missing": True,
        "symbol_category": symbol_category,
        "symbol_rank": index + 1,
        "symbol_total": 0,
        **({"position_modes": position_modes} if position_modes else {}),
        "overview_row": {
            "symbol": symbol,
            "__symbol_filter": row.get("__symbol_filter"),
            "__symbol_category": row.get("__symbol_category"),
            "__symbol_missing": True,
        },
        "dimensions": {
            "symbol": symbol,
            "overview_symbol": symbol,
            "overview_symbol_filter": row.get("__symbol_filter"),
            "overview_symbol_missing": True,
            "symbol_category": symbol_category,
            "skip_reason": skip_reason,
            "symbol_source": "trade_reports_symbol_filter",
        },
    }
    return _with_overview_source(target, source=source, index=index)


def _category_balanced_overview_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    used_row_ids: set[int] = set()
    used_logins: set[str] = set()
    for category in TIME_DECAY_SYMBOL_CATEGORIES:
        for index, row in enumerate(rows):
            if index in used_row_ids:
                continue
            login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            if not login or login in used_logins:
                continue
            symbol = _first_string_value(row, ["symbol", "coreSym", "core_sym"])
            if _overview_symbol_category_for_row(row, symbol) != category:
                continue
            selected.append(row)
            used_row_ids.add(index)
            used_logins.add(login)
            break
    selected.extend(row for index, row in enumerate(rows) if index not in used_row_ids)
    return selected


def _select_symbol_filter_target_rows(
    rows: list[dict[str, Any]],
    *,
    target_limit: int | None,
    target_offset: int,
    balance_categories: bool,
) -> list[dict[str, Any]]:
    ordered_rows = _category_balanced_overview_rows(rows) if balance_categories else rows
    selected: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    skipped_symbols = 0
    for row in ordered_rows:
        symbol = _first_string_value(row, ["symbol", "coreSym", "core_sym"])
        symbol_key = _canonical_symbol_filter_value(symbol)
        if not symbol_key or symbol_key in seen_symbols:
            continue
        seen_symbols.add(symbol_key)
        if skipped_symbols < target_offset:
            skipped_symbols += 1
            continue
        selected.append(dict(row))
        if target_limit is not None and len(selected) >= target_limit:
            break
    return selected


def _fetch_safurisk_overview_rows(source: dict[str, Any]) -> list[dict[str, Any]]:
    client = _SafuriskSyncClient(
        base_url=settings.safurisk_base_url,
        storage_state=BrowserStorageState(settings.safurisk_storage_state_path),
    )
    base_params = dict(source.get("request_params") or {})
    if "groupBy" not in base_params and source.get("group_by") is not None:
        base_params["groupBy"] = source.get("group_by")
    target_limit = _positive_int(source.get("target_limit") or source.get("limit"))
    target_offset = _non_negative_int(source.get("target_offset") or source.get("offset")) or 0
    overview_symbol_filters = _overview_symbol_filters(source)
    page_size_param = str(source.get("page_size_param") or "")
    if target_limit is not None and page_size_param:
        if overview_symbol_filters:
            symbol_page_size = _positive_int(source.get("symbol_fetch_page_size")) or min(max(target_limit + target_offset, 10), 50)
            base_params[page_size_param] = symbol_page_size
        else:
            base_params[page_size_param] = target_limit + target_offset
    if overview_symbol_filters:
        return _fetch_safurisk_overview_rows_for_symbols(
            client=client,
            source=source,
            base_params=base_params,
            symbols=overview_symbol_filters,
            target_limit=target_limit,
            target_offset=target_offset,
        )
    overview_source_filter = _overview_source_filter(source)
    if overview_source_filter:
        source_param = str(source.get("source_param") or "source")
        filtered_params = {**base_params, source_param: _overview_source_request_value(source, overview_source_filter)}
        try:
            return _fetch_safurisk_overview_rows_with_params(client, source, filtered_params)
        except Exception:
            return _fetch_safurisk_overview_rows_with_params(client, source, base_params)

    return _fetch_safurisk_overview_rows_with_params(client, source, base_params)


def _fetch_safurisk_overview_rows_for_symbols(
    *,
    client: _SafuriskSyncClient,
    source: dict[str, Any],
    base_params: dict[str, Any],
    symbols: list[str],
    target_limit: int | None,
    target_offset: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    failures: list[str] = []
    seen_rows: set[tuple[str, str, str, str, str]] = set()
    for symbol in symbols:
        symbol_rows: list[dict[str, Any]] = []
        symbol_errors: list[str] = []
        for params in _overview_symbol_param_variants(source, base_params, symbol):
            try:
                fetched_rows = _fetch_safurisk_overview_rows_with_params(client, source, params)
            except Exception as exc:
                symbol_errors.append(str(exc))
                continue
            matched_rows = [
                row for row in fetched_rows
                if _overview_row_matches_symbol_filter(row, symbol)
            ]
            if matched_rows:
                symbol_rows = matched_rows
                break
            symbol_errors.append(f"{symbol} returned rows but none matched Symbol filter")
        if not symbol_rows:
            failures.append(f"{symbol}: {'; '.join(symbol_errors[-2:]) if symbol_errors else 'no rows'}")
            rows.append(_missing_symbol_filter_row(source, symbol))
            continue
        for row in symbol_rows:
            row_copy = dict(row)
            row_copy["__symbol_filter"] = symbol
            row_copy["__symbol_category"] = _overview_symbol_category_for_filter(source, symbol)
            dedupe_key = (
                _string_value(_first_present(row_copy, ["login", "account_login", "mt_login"])),
                _first_string_value(row_copy, ["symbol", "coreSym", "core_sym"]).upper(),
                _string_value(_first_present(row_copy, ["mt", "mtServer", "safurisk_mt", "server_id"])),
                _string_value(row_copy.get("source")),
                symbol.upper(),
            )
            if dedupe_key in seen_rows:
                continue
            seen_rows.add(dedupe_key)
            rows.append(row_copy)
    if rows:
        return rows
    detail = "；".join(failures[:8])
    if len(failures) > 8:
        detail = f"{detail}；另有 {len(failures) - 8} 个 Symbol 无数据"
    raise ValueError(f"all Symbol filters returned no {_safurisk_target_source_label(source)} rows: {detail}")


def _safurisk_target_source_label(source: dict[str, Any]) -> str:
    endpoint_path = str(source.get("endpoint_path") or "")
    if "trade-reports" in endpoint_path:
        return "Safurisk Trade Reports"
    return "Safurisk Overview"


def _missing_symbol_filter_row(source: dict[str, Any], symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "__symbol_filter": symbol,
        "__symbol_category": _overview_symbol_category_for_filter(source, symbol),
        "__symbol_missing": True,
        "__skip_reason": f"Trade Reports未找到 {symbol} 可用login",
    }


def _overview_symbol_param_variants(
    source: dict[str, Any],
    base_params: dict[str, Any],
    symbol: str,
) -> list[dict[str, Any]]:
    overview_source_filter = _overview_source_filter(source)
    param_candidates = _overview_symbol_param_candidates(source)
    variants: list[dict[str, Any]] = []
    for symbol_param in param_candidates:
        params = {**base_params, symbol_param: symbol}
        if overview_source_filter:
            source_param = str(source.get("source_param") or "source")
            variants.append({**params, source_param: _overview_source_request_value(source, overview_source_filter)})
        variants.append(params)
    return variants


def _fetch_safurisk_overview_rows_with_params(
    client: _SafuriskSyncClient,
    source: dict[str, Any],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    json_errors: list[str] = []
    source_label = _safurisk_target_source_label(source)
    try:
        payload = client.get_json(str(source.get("endpoint_path") or "/api/home/overview"), params=params)
        _raise_for_safurisk_business_error(payload, f"{source_label} API")
        rows = _extract_rows(payload)
        if rows:
            return rows
        json_errors.append("json API returned no rows")
    except Exception as exc:
        json_errors.append(str(exc))

    export_errors: list[str] = []
    if source.get("export_enabled", True):
        try:
            export_rows = _fetch_safurisk_overview_export_rows(client, source, params)
            if export_rows:
                return export_rows
            export_errors.append("export API returned no rows")
        except Exception as exc:
            export_errors.append(str(exc))

    raise ValueError(f"json failed: {'; '.join(json_errors)}; export failed: {'; '.join(export_errors)}")


def _overview_symbol_filters(source: dict[str, Any]) -> list[str]:
    values = source.get("overview_symbol_filters") or source.get("symbol_filters") or []
    if isinstance(values, str):
        values = re.split(r"[\s,;，；]+", values)
    if not isinstance(values, list):
        return []
    symbols: list[str] = []
    seen: set[str] = set()
    for item in values:
        symbol = str(item or "").strip()
        if not symbol:
            continue
        key = _canonical_symbol_filter_value(symbol)
        if key in seen:
            continue
        seen.add(key)
        symbols.append(symbol)
    return symbols


def _overview_symbol_param_candidates(source: dict[str, Any]) -> list[str]:
    configured = source.get("symbol_param") or source.get("symbol_filter_param")
    candidates = [configured, "symbol", "coreSym", "symbols"]
    result: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        value = str(candidate or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _overview_row_matches_symbol_filter(row: dict[str, Any], symbol: str) -> bool:
    expected = _canonical_symbol_filter_value(symbol)
    for key in ("symbol", "coreSym", "core_sym", "name", "product"):
        actual = _canonical_symbol_filter_value(row.get(key))
        if actual and actual == expected:
            return True
    return False


def _overview_symbol_category_for_row(row: dict[str, Any], symbol: str | None) -> str | None:
    explicit = str(row.get("__symbol_category") or "").strip()
    if explicit:
        return explicit
    filtered = str(row.get("__symbol_filter") or "").strip()
    return time_decay_symbol_category(filtered or symbol)


def _overview_symbol_category_for_filter(source: dict[str, Any], symbol: str) -> str | None:
    configured_category = str(source.get("overview_symbol_filter_category") or "").strip()
    if configured_category and configured_category not in {"custom", CATEGORY_ALL}:
        return configured_category
    return time_decay_symbol_category(symbol)


def _canonical_symbol_filter_value(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "").strip()).upper()


def _overview_source_filter(source: dict[str, Any]) -> str | None:
    return _canonical_overview_source(source.get("overview_source_filter") or source.get("source_filter"))


def _overview_source_request_value(source: dict[str, Any], canonical_source: str) -> Any:
    values = source.get("source_request_values") or {}
    if isinstance(values, dict):
        return values.get(canonical_source) or values.get(canonical_source.upper()) or canonical_source
    return canonical_source


def _canonical_overview_source(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = re.sub(r"[^A-Z0-9]+", "", text.upper())
    aliases = {
        "MT5LIVE": "MT5Live",
        "MT5": "MT5Live",
        "MT4LIVE": "MT4Live",
        "MT4": "MT4Live",
    }
    return aliases.get(normalized)


def _overview_source_matches(row_source: Any, expected_source: str) -> bool:
    return _canonical_overview_source(row_source) == expected_source


def _safurisk_mt_for_source_label(source_label: Any) -> int | None:
    canonical = _canonical_overview_source(source_label)
    if canonical == "MT4Live":
        return 41
    if canonical == "MT5Live":
        return 51
    return _positive_int(source_label)


def _fetch_safurisk_overview_export_rows(
    client: _SafuriskSyncClient,
    source: dict[str, Any],
    params: dict[str, Any],
) -> list[dict[str, Any]]:
    response = client.get_response(
        str(source.get("export_endpoint_path") or "/api/home/overview/export"),
        params=params,
        accept="text/csv, application/json, */*",
    )
    json_payload = _json_payload_from_response(response)
    if json_payload is not None:
        _raise_for_safurisk_business_error(json_payload, "Safurisk Overview export API")
        return _extract_rows(json_payload)

    content = response.content
    if not content:
        return []
    if content[:2] == b"PK":
        raise ValueError("Safurisk Overview export returned an Excel/zip file; CSV export is required")
    return _parse_overview_csv(_decode_text(content))


def _with_overview_source(
    raw_target: dict[str, Any],
    source: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    source_id = str(source.get("id") or "safurisk_overview_api")
    mode = str(source.get("resolver_mode") or "live_overview_net_lots_desc")
    defaults = {
        "account_source": source_id,
        "account_group": source.get("account_group") or "overview_net_lots_top_30",
        "priority": source.get("priority") or "normal",
        "source_system": "safurisk",
        "source_rank": index + 1,
        "target_source_mode": mode,
        "source_page_url": source.get("page_url"),
        "dimensions": {
            "source_rank": index + 1,
            "target_source_mode": mode,
            "source_page_url": source.get("page_url"),
            "source_system": "safurisk",
            "account_group": source.get("account_group") or "overview_net_lots_top_30",
        },
    }
    return _deep_merge(defaults, raw_target)


def _resolve_safurisk_client_financials_targets(
    source: dict[str, Any],
    warnings: list[str],
) -> tuple[list[dict[str, Any]], str]:
    source_id = str(source.get("id") or "safurisk_client_financials_api")
    mode = str(source.get("resolver_mode") or "live_client_financials_login_source")
    try:
        rows = _fetch_safurisk_client_financials_rows(source)
    except Exception as exc:
        warnings.append(f"target source {source_id} failed to load Safurisk Client Financials rows: {exc}")
        rows = []

    if rows:
        targets: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
            source_label = _canonical_overview_source(_first_present(row, ["source", "mtSource", "mt_source"])) or _first_string_value(
                row, ["source", "mtSource", "mt_source"]
            )
            if not login or not source_label:
                continue
            safurisk_mt = (
                _positive_int(_first_present(row, ["mt", "mtServer", "safurisk_mt", "server_id"]))
                or _safurisk_mt_for_source_label(source_label)
                or _positive_int(source.get("safurisk_mt"))
            )
            riskhub_server_id = _riskhub_server_id_for_mt(source, safurisk_mt) or _riskhub_server_id_for_login(source, login)
            if safurisk_mt is None or riskhub_server_id is None:
                warnings.append(
                    f"target source {source_id} skipped login={login}: missing Safurisk/RiskHub server mapping"
                )
                continue
            source_rank = index + 1
            targets.append(
                _with_client_financials_source(
                    {
                        "target_id": f"time_decay_{login}_{safurisk_mt}_{riskhub_server_id}_{source_label}",
                        "login": login,
                        "safurisk_mt": safurisk_mt,
                        "riskhub_server_id": riskhub_server_id,
                        "symbol": str(source.get("default_symbol") or "GBPUSD"),
                        "requires_symbol_expansion": True,
                        "source": source_label,
                        "source_rank": source_rank,
                        "overview_row": {
                            key: row.get(key)
                            for key in ["login", "source", "mt", "mtServer", "name", "group", "book"]
                            if key in row
                        },
                        "dimensions": {
                            "overview_source": source_label,
                            "source": source_label,
                            "source_rank": source_rank,
                            "requires_symbol_expansion": True,
                        },
                    },
                    source=source,
                    index=index,
                )
            )
        if targets:
            return targets, mode
        warnings.append(f"target source {source_id} returned rows but no rows had both login and source")

    raw_targets = list(source.get("targets") or [])
    if raw_targets:
        return [_with_client_financials_source(target, source, index) for index, target in enumerate(raw_targets)], str(
            source.get("resolver_mode") or "bootstrap_targets"
        )

    login_candidates = source.get("sample_logins") or source.get("bootstrap_logins") or []
    if login_candidates:
        targets = [
            _with_client_financials_source({"login": str(login)}, source, index)
            for index, login in enumerate(login_candidates)
        ]
        warnings.append(
            f"target source {source_id} is using bootstrap_logins; replace with live Client Financials API discovery after auth is refreshed"
        )
        return targets, str(source.get("resolver_mode") or "bootstrap_logins")

    warnings.append(
        f"target source {source_id} has no resolved Client Financials rows; configure targets/bootstrap_logins or enable live discovery"
    )
    return [], "unresolved"


def _fetch_safurisk_client_financials_rows(source: dict[str, Any]) -> list[dict[str, Any]]:
    target_limit = _positive_int(source.get("target_limit") or source.get("limit"))
    target_offset = _non_negative_int(source.get("target_offset") or source.get("offset")) or 0
    overview_source_filter = _overview_source_filter(source)

    rows = _fetch_safurisk_client_financials_rows_with_playwright(source)
    if overview_source_filter:
        rows = [row for row in rows if _overview_source_matches(row.get("source"), overview_source_filter)]
    if target_offset:
        rows = rows[target_offset:]
    if target_limit is not None:
        rows = rows[:target_limit]
    return rows


def _fetch_safurisk_client_financials_rows_with_playwright(source: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        import asyncio

        asyncio.get_running_loop()
    except RuntimeError:
        return _fetch_safurisk_client_financials_rows_with_playwright_sync(source)

    future = _PLAYWRIGHT_THREAD_POOL.submit(
        _fetch_safurisk_client_financials_rows_with_playwright_sync,
        deepcopy(source),
    )
    return future.result()


def _fetch_safurisk_client_financials_rows_with_playwright_sync(source: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("backend missing playwright dependency; rebuild backend image first") from exc

    page_url = str(source.get("page_url") or f"{settings.safurisk_base_url}/dashboard/client-financials")
    if page_url.startswith("/"):
        page_url = f"{settings.safurisk_base_url.rstrip('/')}{page_url}"

    download_dir = Path(settings.artifact_dir) / "target-sources"
    download_dir.mkdir(parents=True, exist_ok=True)
    overview_source_filter = _overview_source_filter(source)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        context_kwargs: dict[str, Any] = {
            "accept_downloads": True,
            "viewport": {"width": 1440, "height": 900},
        }
        storage_path = Path(settings.safurisk_storage_state_path)
        if storage_path.exists():
            context_kwargs["storage_state"] = str(storage_path)
        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.set_default_timeout(30_000)
        try:
            page.goto(page_url, wait_until="networkidle", timeout=60_000)
            page.wait_for_timeout(2500)
            if "/login" in page.url:
                raise RuntimeError("Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/")

            _ensure_client_financials_login_source_dimensions(page, strict=False)
            if overview_source_filter:
                _apply_client_financials_source_filter(page, overview_source_filter)

            download = _trigger_client_financials_export_download(page)
            suffix = Path(download.suggested_filename or "").suffix or ".xlsx"
            export_path = download_dir / f"client_financials_{datetime.now(BUSINESS_DATE_TZ).strftime('%Y%m%d_%H%M%S')}{suffix}"
            download.save_as(export_path)
            rows = _parse_client_financials_export_file(export_path)
        finally:
            context.close()
            browser.close()

    if not rows:
        raise RuntimeError("Client Financials 导出文件中没有读取到数据")

    usable_rows = []
    for row in rows:
        login = _string_value(_first_present(row, ["login", "account_login", "mt_login"]))
        source_label = _canonical_overview_source(_first_present(row, ["source", "mtSource", "mt_source"])) or _first_string_value(
            row, ["source", "mtSource", "mt_source"]
        )
        if not login or not source_label:
            continue
        usable_rows.append({**row, "login": login, "source": source_label})
    if not usable_rows:
        raise RuntimeError("Client Financials 导出文件缺少 login/source 字段，请确认页面维度包含 Login 和 Source")
    return usable_rows


def _ensure_client_financials_login_source_dimensions(page: Any, *, strict: bool = True) -> None:
    if _client_financials_table_has_header(page, "SOURCE"):
        return

    source_button = page.get_by_role("button", name=re.compile(r"^Source$", re.I)).first
    try:
        if source_button.is_visible(timeout=3000):
            source_button.click()
            page.wait_for_load_state("networkidle", timeout=30_000)
            page.wait_for_timeout(1500)
    except Exception:
        pass

    if strict and not _client_financials_table_has_header(page, "SOURCE"):
        raise RuntimeError("Client Financials 页面未能启用 Source 维度，请确认页面维度包含 login/source")


def _client_financials_table_has_header(page: Any, header: str) -> bool:
    try:
        headers = page.evaluate(
            """
            () => Array.from(document.querySelectorAll('[role=columnheader], .ag-header-cell, button'))
              .map((el) => (el.innerText || el.textContent || '').trim().toUpperCase())
              .filter(Boolean)
            """
        )
    except Exception:
        return False
    return header.upper() in headers


def _apply_client_financials_source_filter(page: Any, source_label: str) -> None:
    try:
        _ensure_client_financials_filters_open(page)
        source_select = page.locator('.McFilter-content .ant-select:has-text("Source")').first
        source_select.wait_for(state="visible", timeout=10_000)
        source_select.click()
        page.wait_for_timeout(300)
        option = page.get_by_text(source_label, exact=True).last
        option.wait_for(state="visible", timeout=10_000)
        option.click()
        page.keyboard.press("Escape")
        _submit_client_financials_filters(page)
    except Exception:
        return


def _ensure_client_financials_filters_open(page: Any) -> None:
    if page.locator(".McFilter-content:visible").count() > 0:
        return
    candidates = [
        page.locator(".mc-filter-visible-hover"),
        page.locator(".mc-filter-visible-btn"),
        page.locator('[class*="filter" i]').first,
    ]
    trigger = _first_visible_playwright_locator(candidates)
    if trigger is None:
        raise RuntimeError("Could not find Client Financials filters trigger")
    trigger.click()
    page.locator(".McFilter-content").wait_for(state="visible", timeout=10_000)


def _submit_client_financials_filters(page: Any) -> None:
    candidates = [
        page.get_by_role("button", name=re.compile(r"search|query|apply|submit|查询|搜索", re.I)),
        page.locator('button:has-text("Search")'),
        page.locator('button:has-text("Query")'),
        page.locator('button:has-text("查询")'),
        page.locator('button:has-text("搜索")'),
    ]
    submit = _first_visible_playwright_locator(candidates)
    if submit is None:
        return
    submit.click()
    page.wait_for_load_state("networkidle", timeout=30_000)
    page.wait_for_timeout(1500)


def _trigger_client_financials_export_download(page: Any) -> Any:
    candidates = [
        page.get_by_role("button", name=re.compile(r"export|download|excel|csv|导出|下载", re.I)),
        page.get_by_text(re.compile(r"export|download|excel|csv|导出|下载", re.I)),
        page.locator(
            'button:has-text("Export"), button:has-text("Download"), '
            'button:has-text("Excel"), button:has-text("CSV"), '
            'button:has-text("导出"), button:has-text("下载")'
        ),
    ]
    export_button = _first_visible_playwright_locator(candidates)
    if export_button is not None:
        try:
            with page.expect_download(timeout=20_000) as download_info:
                export_button.click()
            return download_info.value
        except Exception:
            pass

    try:
        with page.expect_download(timeout=20_000) as download_info:
            clicked = page.evaluate(
                """
                () => {
                  const viewportWidth = window.innerWidth;
                  const candidates = Array.from(document.querySelectorAll('div,button,a,span'))
                    .filter((el) => {
                      const rect = el.getBoundingClientRect();
                      const style = window.getComputedStyle(el);
                      return rect.width >= 14
                        && rect.width <= 42
                        && rect.height >= 14
                        && rect.height <= 42
                        && rect.x >= viewportWidth - 96
                        && rect.y >= 48
                        && rect.y <= 112
                        && style.visibility !== 'hidden'
                        && style.display !== 'none';
                    })
                    .sort((left, right) => left.getBoundingClientRect().x - right.getBoundingClientRect().x);
                  const exportIcon = candidates[candidates.length - 1];
                  if (!exportIcon) return false;
                  exportIcon.click();
                  return true;
                }
                """
            )
            if not clicked:
                raise RuntimeError("Could not find Client Financials export control")
        return download_info.value
    except Exception:
        pass

    menu_item = _first_visible_playwright_locator(
        [
            page.get_by_role("menuitem", name=re.compile(r"excel|csv|export|download|导出|下载", re.I)),
            page.get_by_text(re.compile(r"excel|csv|export|download|导出|下载", re.I)),
        ]
    )
    if menu_item is None:
        raise RuntimeError("Client Financials 页面没有找到可用的导出入口")
    with page.expect_download(timeout=30_000) as download_info:
        menu_item.click()
    return download_info.value


def _first_visible_playwright_locator(candidates: list[Any]) -> Any | None:
    for candidate in candidates:
        try:
            count = candidate.count()
        except Exception:
            continue
        for index in range(count):
            item = candidate.nth(index)
            try:
                if item.is_visible(timeout=500):
                    return item
            except Exception:
                continue
    return None


def _parse_client_financials_export_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    content = path.read_bytes()
    if suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for name in archive.namelist():
                if name.endswith("/") or name.startswith("__MACOSX/"):
                    continue
                rows = _parse_client_financials_export_bytes(name, archive.read(name))
                if rows:
                    return rows
        return []
    if suffix in {".xlsx", ".xlsm"} or content[:2] == b"PK":
        return _parse_excel_rows(path)
    return _parse_overview_csv(_decode_text(content))


def _parse_client_financials_export_bytes(name: str, content: bytes) -> list[dict[str, Any]]:
    suffix = Path(name).suffix.lower()
    if suffix in {".xlsx", ".xlsm"} or content[:2] == b"PK":
        return _parse_excel_rows(io.BytesIO(content))
    return _parse_overview_csv(_decode_text(content))


def _parse_excel_rows(path: Any) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        workbook.close()
    if not rows:
        return []

    header_index = _find_export_header_index(rows)
    if header_index is None:
        return []
    headers = [_overview_csv_key(str(value or "")) for value in rows[header_index]]
    parsed: list[dict[str, Any]] = []
    for row in rows[header_index + 1:]:
        item: dict[str, Any] = {}
        for index, header in enumerate(headers):
            if not header:
                continue
            value = row[index] if index < len(row) else None
            item[header] = value
        if any(value not in {None, ""} for value in item.values()):
            parsed.append(item)
    return parsed


def _find_export_header_index(rows: list[tuple[Any, ...]]) -> int | None:
    for index, row in enumerate(rows[:20]):
        normalized = {_overview_csv_key(str(value or "")) for value in row}
        if "login" in normalized and "source" in normalized:
            return index
    return None


def _with_client_financials_source(
    raw_target: dict[str, Any],
    source: dict[str, Any],
    index: int,
) -> dict[str, Any]:
    source_id = str(source.get("id") or "safurisk_client_financials_api")
    mode = str(source.get("resolver_mode") or "bootstrap_targets")
    defaults = {
        "account_source": source_id,
        "account_group": source.get("account_group") or "client_financials",
        "priority": source.get("priority") or "normal",
        "source_system": "safurisk",
        "source_rank": index + 1,
        "target_source_mode": mode,
        "source_page_url": source.get("page_url"),
        "dimensions": {
            "source_rank": index + 1,
            "target_source_mode": mode,
            "source_page_url": source.get("page_url"),
            "source_system": "safurisk",
        },
    }
    for key in ["safurisk_mt", "riskhub_server_id", "symbol"]:
        if source.get(key) is not None:
            defaults[key] = source.get(key)
    return _deep_merge(defaults, raw_target)


def _normalize_target(
    raw_target: dict[str, Any],
    defaults: dict[str, Any],
    source_id: str,
    source_type: str,
    target_key: list[str],
) -> dict[str, Any] | None:
    if raw_target.get("enabled", True) is False:
        return None

    target = _deep_merge(defaults, raw_target)
    if "login" in target:
        target["login"] = str(target["login"])
    if "account_id" in target:
        target["account_id"] = str(target["account_id"])
    if target.get("skip_time_decay"):
        target["symbol"] = _string_value(raw_target.get("symbol")) or NO_TRADE_SYMBOL_PLACEHOLDER
    elif "symbol" in target or "safurisk_mt" in target or "riskhub_server_id" in target:
        target["symbol"] = str(target.get("symbol") or "GBPUSD")
    if "currency" in target:
        target["currency"] = str(target["currency"]).upper()
    if "wallet_type" in target:
        target["wallet_type"] = str(target["wallet_type"])
    target["position"] = "close"
    if "safurisk_mt" in target:
        target["safurisk_mt"] = int(target["safurisk_mt"])
    if "riskhub_server_id" in target:
        target["riskhub_server_id"] = int(target["riskhub_server_id"])
    target.setdefault("account_source", source_id)
    if "target_id" not in target:
        target["target_id"] = _target_id_from_key(target, target_key)
    target.setdefault("safurisk", {})
    target.setdefault("riskhub", {})
    target["safurisk"].setdefault("analysis_type", 0)
    target["safurisk"].setdefault("direction", 0)
    target["safurisk"]["order_type"] = 2
    target["safurisk"]["position"] = "close"
    target["riskhub"].setdefault("mode", "DPM")
    target["riskhub"].setdefault("action", 0)
    target["riskhub"].setdefault("cmd", "0,1")
    target["riskhub"]["position"] = "close"
    target["riskhub"].setdefault("time_decay_min", -30)
    target["riskhub"].setdefault("time_decay_max", 480)
    target["riskhub"]["time_decay_min"] = _int_or_default(target["riskhub"].get("time_decay_min"), -30)
    target["riskhub"]["time_decay_max"] = min(_int_or_default(target["riskhub"].get("time_decay_max"), 480), 480)
    _apply_date_range_policy(target)
    target["target_source"] = {"id": source_id, "type": source_type}
    target["dimensions"] = target_dimensions(target)
    return target


def _apply_date_range_policy(target: dict[str, Any]) -> None:
    policy = target.get("date_range")
    if not isinstance(policy, dict):
        return

    mode = str(policy.get("mode") or "").strip().lower()
    if mode not in {"previous_days_ending_yesterday", "last_days_ending_yesterday"}:
        return

    days = _positive_int(policy.get("days")) or 7
    end_offset_days = _positive_int(policy.get("end_offset_days")) or 1
    end_date = datetime.now(BUSINESS_DATE_TZ).date() - timedelta(days=end_offset_days)
    start_date = end_date - timedelta(days=days - 1)
    target["start_date"] = start_date.isoformat()
    target["end_date"] = end_date.isoformat()


def _apply_manual_date_range_override(targets: list[dict[str, Any]], date_range_override: dict[str, str]) -> None:
    start_date = str(date_range_override.get("start_date") or "")
    end_date = str(date_range_override.get("end_date") or "")
    if not start_date or not end_date:
        return

    for target in targets:
        target["start_date"] = start_date
        target["end_date"] = end_date
        target["date_range"] = {
            "mode": "manual",
            "start_date": start_date,
            "end_date": end_date,
        }


def _target_id_from_key(target: dict[str, Any], target_key: list[str]) -> str:
    if target_key:
        key_values = [str(target.get(key, "unknown")).replace(" ", "-") for key in target_key]
        return "target_" + "_".join(key_values)
    if {"login", "safurisk_mt", "riskhub_server_id", "symbol"}.issubset(target):
        return f"time_decay_{target['login']}_{target['safurisk_mt']}_{target['riskhub_server_id']}_{target['symbol']}"
    if {"account_id", "currency", "wallet_type"}.issubset(target):
        return f"wallet_{target['account_id']}_{target['currency']}_{target['wallet_type']}"
    return f"target_{len(str(target))}"


def _positive_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _non_negative_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _int_or_default(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number


def _first_present(row: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = row.get(key)
        if value is not None and value != "":
            return value
    return None


def _first_string_value(row: dict[str, Any], keys: list[str]) -> str:
    for key in keys:
        value = _string_value(row.get(key))
        if value:
            return value
    return ""


def _string_value(value: Any) -> str:
    if value is None or value == "":
        return ""
    text = str(value).strip()
    if text.lower() in {"null", "none", "nan", "n/a", "na"}:
        return ""
    return text


def _number_value(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def _riskhub_server_id_for_mt(source: dict[str, Any], safurisk_mt: int | None) -> int | None:
    direct = _positive_int(source.get("riskhub_server_id"))
    if direct is not None:
        return direct
    if safurisk_mt is None:
        return None
    mapping = source.get("riskhub_server_mapping") or source.get("server_mapping") or {}
    if isinstance(mapping, dict):
        mapped = mapping.get(str(safurisk_mt), mapping.get(safurisk_mt))
        return _positive_int(mapped)
    return None


def _riskhub_server_id_for_login(source: dict[str, Any], login: str) -> int | None:
    if source.get("riskhub_server_lookup_enabled") is False:
        return None
    if not login:
        return None
    cached = _RISKHUB_SERVER_ID_CACHE.get(login)
    if cached is not None:
        return cached
    try:
        client = _RiskhubSyncClient(
            base_url=settings.riskhub_api_base_url,
            web_origin=settings.riskhub_web_base_url,
            storage_state=BrowserStorageState(settings.riskhub_storage_state_path),
        )
        users = client.get_json("/api/v1/time-decay/broker-server-user", params={"login": login})
    except Exception:
        return None
    if not isinstance(users, list) or not users:
        return None
    server_id = _positive_int(users[0].get("server_id"))
    if server_id is not None:
        _RISKHUB_SERVER_ID_CACHE[login] = server_id
    return server_id


def _extract_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data", payload)
    candidates = [
        data.get("data") if isinstance(data, dict) else None,
        data.get("list") if isinstance(data, dict) else None,
        data.get("rows") if isinstance(data, dict) else None,
        data.get("records") if isinstance(data, dict) else None,
        data.get("items") if isinstance(data, dict) else None,
        data if isinstance(data, list) else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return [row for row in candidate if isinstance(row, dict)]
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and all(isinstance(row, dict) for row in value[:5]):
                return value
    return []


def _json_payload_from_response(response: httpx.Response) -> dict[str, Any] | None:
    content_type = response.headers.get("content-type", "").lower()
    content = response.content.lstrip()
    if "application/json" not in content_type and not content.startswith((b"{", b"[")):
        return None
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _parse_overview_csv(content: str) -> list[dict[str, Any]]:
    cleaned = content.strip()
    if not cleaned:
        return []

    sample = cleaned[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel

    reader = csv.DictReader(io.StringIO(cleaned), dialect=dialect)
    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        normalized: dict[str, Any] = {}
        for raw_key, value in raw_row.items():
            if raw_key is None:
                continue
            key = _overview_csv_key(raw_key)
            normalized[key] = value.strip() if isinstance(value, str) else value
        if any(value not in {None, ""} for value in normalized.values()):
            rows.append(normalized)
    return rows


def _overview_csv_key(raw_key: str) -> str:
    compact = re.sub(r"[^a-z0-9]+", "", raw_key.lower())
    canonical = {
        "id": "id",
        "login": "login",
        "accountlogin": "login",
        "mtlogin": "login",
        "symbol": "symbol",
        "coresym": "coreSym",
        "coresymbol": "coreSym",
        "name": "name",
        "group": "group",
        "coregroup": "coreGroup",
        "coresec": "coreSec",
        "source": "source",
        "country": "country",
        "book": "book",
        "parentid": "parentId",
        "netlots": "netLots",
        "longlots": "longLots",
        "shortlots": "shortLots",
        "netvolume": "netVolume",
        "pnl": "pnl",
        "netpnl": "netPnl",
        "mkt": "mt",
        "mt": "mt",
        "server": "mtServer",
        "mtserver": "mtServer",
    }.get(compact)
    return canonical or raw_key.strip()


def _raise_for_safurisk_business_error(payload: dict[str, Any], label: str) -> None:
    code = payload.get("code")
    if code in {None, 0, 200, "0", "200"}:
        return
    message = payload.get("message") or payload.get("msg") or "unknown error"
    raise ValueError(f"{label} returned code={code}: {message}")


class _SafuriskSyncClient:
    def __init__(self, base_url: str, storage_state: BrowserStorageState) -> None:
        self.base_url = base_url.rstrip("/")
        self.storage_state = storage_state

    def get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self.get_response(path, params=params)
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Safurisk response is not a JSON object")
        return payload

    def get_response(
        self,
        path: str,
        params: dict[str, Any],
        accept: str = "application/json, text/plain, */*",
    ) -> httpx.Response:
        with httpx.Client(timeout=settings.request_timeout_seconds, follow_redirects=True) as client:
            response = self._request(client, path=path, params=params, accept=accept)
            response.raise_for_status()
            payload = _json_payload_from_response(response)
            if payload is not None and payload.get("code") in TOKEN_EXPIRED_CODES and self._refresh_token(client):
                response = self._request(client, path=path, params=params, accept=accept)
                response.raise_for_status()
            return response

    def _request(
        self,
        client: httpx.Client,
        path: str,
        params: dict[str, Any],
        accept: str,
    ) -> httpx.Response:
        url = f"{self.base_url}{path}"
        return client.get(
            url,
            params=params,
            headers=self._headers(include_auth=True, accept=accept),
            cookies=self.storage_state.cookies_for_url(url),
        )

    def _headers(self, *, include_auth: bool, accept: str = "application/json, text/plain, */*") -> dict[str, str]:
        headers = {
            "accept": accept,
            "content-type": "application/json",
            "origin": self.base_url,
            "referer": f"{self.base_url}/dashboard/overview",
            "user-agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
        }
        inferred = self.storage_state.inferred_headers(self.base_url)
        if not include_auth:
            inferred.pop("authorization", None)
        headers.update(inferred)
        return headers

    def _refresh_token(self, client: httpx.Client) -> bool:
        refresh_token = self.storage_state.local_storage_for_origin(self.base_url).get(SAFURISK_REFRESH_TOKEN_KEY)
        if not refresh_token:
            return False
        response = client.post(
            f"{self.base_url}/api/auth/refresh",
            json={"refreshToken": refresh_token},
            headers=self._headers(include_auth=False),
            cookies=self.storage_state.cookies_for_url(f"{self.base_url}/api/auth/refresh"),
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
            updates[SAFURISK_AUTH_TOKEN_KEY] = str(auth_data["token"])
        if auth_data.get("refreshToken"):
            updates[SAFURISK_REFRESH_TOKEN_KEY] = str(auth_data["refreshToken"])
        if auth_data.get("user") is not None:
            import json

            updates[SAFURISK_AUTH_USER_KEY] = json.dumps(auth_data["user"], ensure_ascii=False)
        if not updates:
            return False
        self.storage_state.update_local_storage_for_origin(self.base_url, updates)
        try:
            self.storage_state.save()
        except OSError:
            pass
        return True


class _RiskhubSyncClient:
    def __init__(self, base_url: str, web_origin: str, storage_state: BrowserStorageState) -> None:
        self.base_url = base_url.rstrip("/")
        self.web_origin = web_origin.rstrip("/")
        self.storage_state = storage_state

    def get_json(self, path: str, params: dict[str, Any]) -> Any:
        url = f"{self.base_url}{path}"
        with httpx.Client(timeout=settings.request_timeout_seconds, follow_redirects=True) as client:
            response = client.get(
                url,
                params=params,
                headers={
                    "accept": "application/json, text/plain, */*",
                    "origin": self.web_origin,
                    "referer": f"{self.web_origin}/time-decay",
                    "user-agent": (
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                    ),
                },
                cookies=self.storage_state.cookies_for_url(url),
            )
            response.raise_for_status()
            return response.json()


def _dedupe_targets(targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for target in targets:
        target_id = str(target["target_id"])
        if target_id in seen:
            continue
        seen.add(target_id)
        deduped.append(target)
    return deduped


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _count_by(targets: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in targets:
        value = str(target.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _count_by_dimension(targets: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in targets:
        value = str((target.get("dimensions") or {}).get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _count_summary_by(summaries: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for summary in summaries:
        value = str(summary.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _count_summary_dimension(summaries: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for summary in summaries:
        dimensions = summary.get("dimensions") or {}
        value = str(dimensions.get(key) or summary.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _top_targets(summaries: list[dict[str, Any]], metric: str, limit: int = 10) -> list[dict[str, Any]]:
    items = [
        {
            "target_id": summary.get("target_id"),
            "login": (summary.get("dimensions") or {}).get("login") or summary.get("login"),
            "account_id": (summary.get("dimensions") or {}).get("account_id") or summary.get("account_id"),
            "symbol": (summary.get("dimensions") or {}).get("symbol") or summary.get("symbol"),
            "currency": (summary.get("dimensions") or {}).get("currency") or summary.get("currency"),
            "wallet_type": (summary.get("dimensions") or {}).get("wallet_type") or summary.get("wallet_type"),
            "status": summary.get("status"),
            metric: summary.get(metric),
        }
        for summary in summaries
        if summary.get(metric) is not None
    ]
    return sorted(items, key=lambda item: float(item.get(metric) or 0), reverse=True)[:limit]
