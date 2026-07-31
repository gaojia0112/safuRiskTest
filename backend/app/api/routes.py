from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from time import time
from typing import Any
from uuid import uuid4

from datetime import datetime
from urllib.parse import parse_qs, quote
from sqlalchemy import desc, func
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
import xlwt

from app.db.models import (
    AutomationDefinition,
    AutomationExecution,
    CompareRuleDefinition,
    ComparisonDetail,
    DataSourceDefinition,
    Finding,
    Incident,
    MetricDefinition,
    Monitor,
    MonitorRun,
    ReportSnapshot,
)
from app.db.session import get_db
from app.core.config import settings
from app.domain.schemas import (
    AutomationDefinitionOut,
    AutomationDefinitionUpsert,
    AutomationExecutionOut,
    AutomationPreviewRequest,
    DashboardSummary,
    CompareRuleDefinitionOut,
    CompareRulePreviewRequest,
    CompareRuleDefinitionUpsert,
    ComparisonDetailOut,
    DataSourceDefinitionOut,
    DataSourceDefinitionUpsert,
    FindingOut,
    IncidentOut,
    MetricDefinitionOut,
    MetricDefinitionUpsert,
    MonitorOut,
    MonitorUpsert,
    ReportSnapshotOut,
    RunOut,
    RunRequest,
    SchemaPreviewRequest,
    TargetInventorySummary,
)
from app.engines.comparator import compare_keyed_records, compare_time_series
from app.engines.normalizer import NormalizedSeries, TimeSeriesPoint
from app.engines.normalizer import normalize_riskhub_time_decay, normalize_safurisk_time_decay
from app.services.automation import preview_automation
from app.services.active_traders_compare import run_active_traders_compare
from app.services.incidents import update_incident_status
from app.services.local_test_reports import (
    LOCAL_REPORT_ROOT,
    write_active_traders_test_report,
    write_latest_test_report,
    write_safu_alter_test_report,
    write_safu_overview_test_report,
    write_safu_trade_records_test_report,
)
from app.services.monitor_runner import run_monitor
from app.services.reports import create_report_snapshot_for_run
from app.services.rate_limit_security import run_rate_limit_security_test
from app.services.safu_alter_compare import run_safu_alter_compare
from app.services.safu_overview_compare import run_safu_overview_compare
from app.services.safu_trade_records_compare import run_safu_trade_records_compare
from app.services.watchlist_automation import inspect_watchlist_report_filters, run_watchlist_automation
from app.services.target_resolver import DIMENSION_KEYS, resolve_monitor_targets, target_dimensions


router = APIRouter(prefix="/api")
EXPORT_DIR = Path("/tmp/risk-data-tests-exports")
EXPORT_TTL_SECONDS = 60 * 60
TIME_DECAY_REPORT_NAME = "Time Decay Report"


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/security/rate-limit/run")
async def run_rate_limit_security(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        body = payload if isinstance(payload, dict) else {}
        if body.get("confirmed") is not True:
            raise ValueError("执行限流安全测试前必须确认仅在测试环境运行")
        return await run_rate_limit_security_test(str(body.get("scenario") or ""))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-alter/run")
async def run_safu_alter(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        statuses = payload.get("statuses") if isinstance(payload, dict) else None
        return await run_safu_alter_compare(statuses=statuses)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-alter/report/save")
def save_safu_alter_report(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        if not isinstance(payload, dict) or not payload.get("statuses"):
            raise ValueError("没有可保存的 Safu Alter 报告数据，请先运行对比")
        local_report = write_safu_alter_test_report(payload)
        return {
            "local_report": local_report,
            "local_report_url": "/api/local-reports/safu-alter/latest.html",
            "download_url": _local_report_download_url("safu-alter", local_report),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-alter/trade-records/run")
async def run_safu_trade_records(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        status = payload.get("status", "monitoring") if isinstance(payload, dict) else "monitoring"
        return await run_safu_trade_records_compare(status=status)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-alter/trade-records/report/save")
def save_safu_trade_records_report(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        if not isinstance(payload, dict) or not payload.get("rows"):
            raise ValueError("没有可保存的平仓交易记录测试报告数据，请先运行平仓交易记录对比")
        local_report = write_safu_trade_records_test_report(payload)
        return {
            "local_report": local_report,
            "local_report_url": "/api/local-reports/safu-trade-records/latest.html",
            "download_url": _local_report_download_url("safu-trade-records", local_report),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/active-traders/run")
async def run_active_traders(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        limit = payload.get("limit", 100) if isinstance(payload, dict) else 100
        return await run_active_traders_compare(limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-overview/run")
async def run_safu_overview(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        timeout_seconds = payload.get("timeout_seconds", 25) if isinstance(payload, dict) else 25
        source_filter = payload.get("source_filter") if isinstance(payload, dict) else None
        group_by = payload.get("group_by") if isinstance(payload, dict) else None
        return await run_safu_overview_compare(timeout_seconds=timeout_seconds, source_filter=source_filter, group_by=group_by)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/safu-overview/report/save")
def save_safu_overview_report(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        if not isinstance(payload, dict) or not payload.get("rows"):
            raise ValueError("没有可保存的 Safu Overview 报告数据，请先运行对比")
        local_report = write_safu_overview_test_report(payload)
        return {
            "local_report": local_report,
            "local_report_url": "/api/local-reports/safu-overview/latest.html",
            "download_url": _local_report_download_url("safu-overview", local_report),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/watch-list/run")
async def run_watch_list(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        body = payload if isinstance(payload, dict) else {}
        return await run_watchlist_automation(
            count=body.get("count", 1),
            name_prefix=body.get("name_prefix", "Auto Watchlist"),
            run_lifecycle_tests=bool(body.get("run_lifecycle_tests", False)),
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/watch-list/inspect-report-filters")
async def inspect_watch_list_report_filters() -> dict[str, Any]:
    try:
        return await inspect_watchlist_report_filters()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/watch-list/screenshots/{run_id}/{filename}")
def get_watch_list_screenshot(run_id: str, filename: str) -> FileResponse:
    safe_run_id = all(char.isalnum() or char in {"_", "-"} for char in run_id)
    safe_filename = (
        filename.endswith(".png")
        and all(char.isalnum() or char in {"_", "-", "."} for char in filename)
    )
    if not safe_run_id or not safe_filename:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    screenshot_path = settings.watchlist_screenshot_dir / run_id / filename
    if not screenshot_path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(
        screenshot_path,
        media_type="image/png",
        headers={
            "Cache-Control": "no-store, max-age=0",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/time-decay/report/save")
def save_time_decay_report(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        run_id = str(payload.get("run_id") or "") if isinstance(payload, dict) else ""
        run = db.get(MonitorRun, run_id) if run_id else _latest_time_decay_run(db)
        if not run:
            raise ValueError("没有可保存的 Time Decay 报告数据，请先运行对比")
        monitor = db.get(Monitor, run.monitor_id)
        if not monitor:
            raise ValueError("Monitor not found")
        report = create_report_snapshot_for_run(db, run, monitor)
        local_report = write_latest_test_report(run, monitor, report)
        if not local_report:
            raise ValueError("当前 run 不支持生成 Time Decay 本地报告")
        run.summary = {**(run.summary or {}), "local_report": local_report}
        db.add(run)
        db.commit()
        return {
            "local_report": local_report,
            "local_report_url": "/api/local-reports/time-decay/latest.html",
            "download_url": _local_report_download_url("time-decay", local_report),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/active-traders/report/save")
def save_active_traders_report(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        if not isinstance(payload, dict) or not payload.get("rows"):
            raise ValueError("没有可保存的测试报告数据，请先运行今日活跃用户对比")
        local_report = write_active_traders_test_report(payload)
        return {
            "local_report": local_report,
            "local_report_url": "/api/local-reports/active-traders/latest.html",
            "download_url": _local_report_download_url("active-traders", local_report),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/local-reports/{module}/{filename}")
def get_local_report(module: str, filename: str, download: bool = False) -> FileResponse:
    allowed_modules = {"active-traders", "time-decay", "safu-alter", "safu-trade-records", "safu-overview"}
    if module not in allowed_modules or not _is_safe_report_filename(filename):
        raise HTTPException(status_code=404, detail="Report not found")
    report_path = LOCAL_REPORT_ROOT / module / filename
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    media_type = "text/html" if filename.endswith(".html") else "application/json"
    download_name = filename if filename != "latest.html" else f"{module}-report.html"
    disposition = "attachment" if download else "inline"
    return FileResponse(
        report_path,
        media_type=media_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{download_name}"',
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _local_report_download_url(module: str, local_report: dict[str, Any]) -> str:
    path = Path(str(local_report.get("path") or "latest.html"))
    filename = path.name if _is_safe_report_filename(path.name) else "latest.html"
    return f"/api/local-reports/{module}/{filename}?download=1"


def _is_safe_report_filename(filename: str) -> bool:
    if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
        return False
    if filename == "latest.json":
        return True
    return filename.endswith(".html") and all(char.isalnum() or char in {"_", "-", "."} for char in filename)


@router.get("/catalog/metrics", response_model=list[MetricDefinitionOut])
def list_metric_definitions(db: Session = Depends(get_db)) -> list[MetricDefinition]:
    return db.query(MetricDefinition).order_by(MetricDefinition.domain, MetricDefinition.name).all()


@router.post("/catalog/metrics", response_model=MetricDefinitionOut)
def upsert_metric_definition(payload: MetricDefinitionUpsert, db: Session = Depends(get_db)) -> MetricDefinition:
    return _upsert_catalog_definition(db, MetricDefinition, payload.model_dump())


@router.get("/catalog/metrics/{metric_id}", response_model=MetricDefinitionOut)
def get_metric_definition(metric_id: str, db: Session = Depends(get_db)) -> MetricDefinition:
    metric = db.get(MetricDefinition, metric_id)
    if not metric:
        raise HTTPException(status_code=404, detail="Metric not found")
    return metric


@router.get("/catalog/metrics/{metric_id}/profile")
def get_metric_profile(metric_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    metric = db.get(MetricDefinition, metric_id)
    if not metric:
        raise HTTPException(status_code=404, detail="Metric not found")
    datasets = metric.datasets if isinstance(metric.datasets, list) else []
    source_ids = [str(item.get("source_id")) for item in datasets if item.get("source_id")]
    rule_ids = [str(rule_id) for rule_id in metric.compare_rule_ids or []]
    monitor_ids = [str(monitor_id) for monitor_id in metric.monitor_ids or []]
    data_sources = (
        db.query(DataSourceDefinition).filter(DataSourceDefinition.id.in_(source_ids)).all()
        if source_ids
        else []
    )
    compare_rules = (
        db.query(CompareRuleDefinition).filter(CompareRuleDefinition.id.in_(rule_ids)).all()
        if rule_ids
        else []
    )
    monitors = (
        db.query(Monitor)
        .filter(Monitor.id.in_(monitor_ids))
        .order_by(Monitor.created_at)
        .all()
        if monitor_ids
        else []
    )
    runs = (
        db.query(MonitorRun)
        .filter(MonitorRun.monitor_id.in_([monitor.id for monitor in monitors]))
        .order_by(desc(MonitorRun.started_at))
        .limit(20)
        .all()
        if monitors
        else []
    )
    reports = (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.metric_id == metric_id)
        .order_by(desc(ReportSnapshot.created_at))
        .limit(20)
        .all()
    )
    return {
        "metric": _dump(MetricDefinitionOut, metric),
        "data_sources": [_dump(DataSourceDefinitionOut, item) for item in data_sources],
        "compare_rules": [_dump(CompareRuleDefinitionOut, item) for item in compare_rules],
        "monitors": [_dump(MonitorOut, item) for item in monitors],
        "runs": [_dump(RunOut, item) for item in runs],
        "reports": [_dump(ReportSnapshotOut, item) for item in reports],
    }


def _dump(schema: type, item: Any) -> dict[str, Any]:
    return schema.model_validate(item).model_dump(mode="json")


@router.get("/catalog/data-sources", response_model=list[DataSourceDefinitionOut])
def list_data_source_definitions(db: Session = Depends(get_db)) -> list[DataSourceDefinition]:
    return db.query(DataSourceDefinition).order_by(DataSourceDefinition.system, DataSourceDefinition.name).all()


@router.post("/catalog/data-sources", response_model=DataSourceDefinitionOut)
def upsert_data_source_definition(
    payload: DataSourceDefinitionUpsert,
    db: Session = Depends(get_db),
) -> DataSourceDefinition:
    return _upsert_catalog_definition(db, DataSourceDefinition, payload.model_dump())


@router.get("/catalog/compare-rules", response_model=list[CompareRuleDefinitionOut])
def list_compare_rule_definitions(db: Session = Depends(get_db)) -> list[CompareRuleDefinition]:
    return db.query(CompareRuleDefinition).order_by(CompareRuleDefinition.rule_type, CompareRuleDefinition.name).all()


@router.post("/catalog/compare-rules", response_model=CompareRuleDefinitionOut)
def upsert_compare_rule_definition(
    payload: CompareRuleDefinitionUpsert,
    db: Session = Depends(get_db),
) -> CompareRuleDefinition:
    return _upsert_catalog_definition(db, CompareRuleDefinition, payload.model_dump())


@router.post("/catalog/compare-rules/{rule_id}/preview")
def preview_compare_rule(
    rule_id: str,
    payload: CompareRulePreviewRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rule = db.get(CompareRuleDefinition, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Compare rule not found")

    request = payload or CompareRulePreviewRequest()
    config = request.rule_config or rule.config or {}
    rule_type = str(rule.rule_type or config.get("type"))
    target_id = "preview_target"

    if rule_type == "keyed_balance_reconciliation":
        left_records = request.left_records or _sample_balance_left_records()
        right_records = request.right_records or _sample_balance_right_records()
        result = compare_keyed_records(left_records, right_records, config, target_id)
        sample = {"left_records": left_records, "right_records": right_records}
    elif rule_type == "primary_key_table_compare":
        preview_config = _table_compare_preview_config(config)
        left_records = request.left_records or _sample_table_left_records()
        right_records = request.right_records or _sample_table_right_records()
        result = compare_keyed_records(left_records, right_records, preview_config, target_id)
        sample = {"left_records": left_records, "right_records": right_records}
    elif rule_type == "aggregate_metric_compare":
        preview_config = _aggregate_preview_config(config)
        left_records = request.left_records or _sample_aggregate_left_records()
        right_records = request.right_records or _sample_aggregate_right_records()
        result = compare_keyed_records(left_records, right_records, preview_config, target_id)
        sample = {"left_records": left_records, "right_records": right_records}
    elif rule_type == "time_series_aligned":
        left_series = request.left_series or _sample_left_series()
        right_series = request.right_series or _sample_right_series()
        result = compare_time_series(
            _normalized_preview_series("left_preview", left_series),
            _normalized_preview_series("right_preview", right_series),
            config,
        )
        sample = {"left_series": left_series, "right_series": right_series}
    else:
        raise HTTPException(status_code=400, detail=f"Preview is not implemented for rule_type={rule_type}")

    return {
        "rule_id": rule.id,
        "rule_name": rule.name,
        "rule_type": rule_type,
        "status": result.status,
        "summary": result.summary,
        "details": [detail.__dict__ for detail in result.details[:100]],
        "detail_count": len(result.details),
        "sample": sample,
    }


def _upsert_catalog_definition(db: Session, model: type, values: dict[str, Any]) -> Any:
    existing = db.get(model, values["id"])
    if existing:
        for key, value in values.items():
            setattr(existing, key, value)
        existing.updated_at = datetime.utcnow()
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing
    created = model(**values)
    db.add(created)
    db.commit()
    db.refresh(created)
    return created


def _sample_balance_left_records() -> list[dict[str, Any]]:
    return [
        {
            "account_id": "preview_10001",
            "currency": "USDT",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 1200.0,
            "frozen": 0.0,
            "total": 1200.0,
        },
        {
            "account_id": "preview_10001",
            "currency": "EUR",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 860.25,
            "frozen": 3.5,
            "total": 863.75,
        },
        {
            "account_id": "preview_10001",
            "currency": "GBP",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 710.0,
            "frozen": 0.0,
            "total": 710.0,
        },
    ]


def _sample_balance_right_records() -> list[dict[str, Any]]:
    return [
        {
            "account_id": "preview_10001",
            "currency": "USDT",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 1212.5,
            "frozen": 0.0,
            "total": 1212.5,
        },
        {
            "account_id": "preview_10001",
            "currency": "EUR",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 860.250001,
            "frozen": 3.5,
            "total": 863.750001,
        },
        {
            "account_id": "preview_10001",
            "currency": "CAD",
            "wallet_type": "spot",
            "business_time": "2026-06-26T00:00:00Z",
            "available": 90.0,
            "frozen": 0.0,
            "total": 90.0,
        },
    ]


def _table_compare_preview_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "primary_key": config.get("primary_key") or ["business_key"],
        "value_fields": config.get("compare_fields") or ["balance", "equity"],
        "thresholds": {"abs_diff_normal_lte": 0.01},
        "missing_policy": config.get("missing_policy") or {"missing_row_status": "FAIL"},
    }


def _aggregate_preview_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "primary_key": config.get("group_by") or ["login", "symbol", "business_date"],
        "value_fields": config.get("metrics") or ["count", "sum"],
        "thresholds": config.get("thresholds") or {"abs_diff_normal_lte": 0.01},
        "missing_policy": {"missing_row_status": "FAIL"},
    }


def _sample_table_left_records() -> list[dict[str, Any]]:
    return [
        {"business_key": "acct_10001", "balance": 1200.0, "equity": 1210.0},
        {"business_key": "acct_10002", "balance": 860.0, "equity": 870.0},
        {"business_key": "acct_10003", "balance": 500.0, "equity": 520.0},
    ]


def _sample_table_right_records() -> list[dict[str, Any]]:
    return [
        {"business_key": "acct_10001", "balance": 1200.0, "equity": 1210.0},
        {"business_key": "acct_10002", "balance": 861.5, "equity": 870.0},
        {"business_key": "acct_10004", "balance": 100.0, "equity": 100.0},
    ]


def _sample_aggregate_left_records() -> list[dict[str, Any]]:
    return [
        {"login": "9900584", "symbol": "GBPUSD", "business_date": "2026-06-26", "count": 88, "sum": 4200.25},
        {"login": "9900584", "symbol": "EURUSD", "business_date": "2026-06-26", "count": 41, "sum": 1300.0},
    ]


def _sample_aggregate_right_records() -> list[dict[str, Any]]:
    return [
        {"login": "9900584", "symbol": "GBPUSD", "business_date": "2026-06-26", "count": 87, "sum": 4200.25},
        {"login": "9900584", "symbol": "EURUSD", "business_date": "2026-06-26", "count": 41, "sum": 1300.12},
    ]


def _sample_left_series() -> list[dict[str, float]]:
    return [
        {"time": -30, "value": -15.0},
        {"time": 0, "value": 0.0},
        {"time": 30, "value": 38.0},
        {"time": 60, "value": 52.0},
        {"time": 120, "value": 64.0},
        {"time": 240, "value": 70.0},
        {"time": 480, "value": 74.0},
    ]


def _sample_right_series() -> list[dict[str, float]]:
    return [
        {"time": -30, "value": -15.5},
        {"time": 0, "value": 0.0},
        {"time": 30, "value": 91.0},
        {"time": 60, "value": 53.0},
        {"time": 240, "value": 70.5},
        {"time": 480, "value": 74.2},
    ]


def _normalized_preview_series(system: str, rows: list[dict[str, Any]]) -> NormalizedSeries:
    return NormalizedSeries(
        system=system,
        dataset="preview_time_series",
        target_id="preview_target",
        login="preview",
        server="preview",
        symbol="PREVIEW",
        source_count=len(rows),
        points=[TimeSeriesPoint(time=int(row["time"]), value=float(row["value"])) for row in rows],
        metadata={"preview": True},
    )


@router.get("/automations", response_model=list[AutomationDefinitionOut])
def list_automations(db: Session = Depends(get_db)) -> list[AutomationDefinition]:
    return db.query(AutomationDefinition).order_by(AutomationDefinition.priority, AutomationDefinition.created_at).all()


@router.post("/automations", response_model=AutomationDefinitionOut)
def upsert_automation(
    payload: AutomationDefinitionUpsert,
    db: Session = Depends(get_db),
) -> AutomationDefinition:
    return _upsert_catalog_definition(db, AutomationDefinition, payload.model_dump())


@router.get("/automations/executions", response_model=list[AutomationExecutionOut])
def list_automation_executions(db: Session = Depends(get_db)) -> list[AutomationExecution]:
    return db.query(AutomationExecution).order_by(desc(AutomationExecution.created_at)).limit(100).all()


@router.post("/automations/{automation_id}/preview")
def preview_automation_endpoint(
    automation_id: str,
    payload: AutomationPreviewRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    automation = db.get(AutomationDefinition, automation_id)
    if not automation:
        raise HTTPException(status_code=404, detail="Automation not found")
    request = payload or AutomationPreviewRequest()
    run = db.get(MonitorRun, request.run_id) if request.run_id else _latest_run(db)
    monitor = db.get(Monitor, run.monitor_id) if run else None
    return preview_automation(db, automation, run=run, monitor=monitor, context_override=request.context)


def _latest_run(db: Session) -> MonitorRun | None:
    return db.query(MonitorRun).order_by(desc(MonitorRun.started_at)).first()


def _latest_time_decay_run(db: Session) -> MonitorRun | None:
    return (
        db.query(MonitorRun)
        .filter(MonitorRun.monitor_id == "monitor_time_decay_balance_curve")
        .order_by(desc(MonitorRun.started_at))
        .first()
    )


@router.get("/reports/snapshots", response_model=list[ReportSnapshotOut])
def list_report_snapshots(db: Session = Depends(get_db)) -> list[ReportSnapshot]:
    return db.query(ReportSnapshot).order_by(desc(ReportSnapshot.created_at)).limit(100).all()


@router.post("/reports/snapshots/from-run/{run_id}", response_model=ReportSnapshotOut)
def create_report_from_run(run_id: str, db: Session = Depends(get_db)) -> ReportSnapshot:
    run = db.get(MonitorRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    monitor = db.get(Monitor, run.monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return create_report_snapshot_for_run(db, run, monitor)


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    monitors = db.query(Monitor).all()
    metrics = db.query(MetricDefinition).all()
    latest_runs = (
        db.query(MonitorRun)
        .order_by(desc(MonitorRun.started_at))
        .limit(10)
        .all()
    )
    latest_reports = (
        db.query(ReportSnapshot)
        .order_by(desc(ReportSnapshot.created_at))
        .limit(5)
        .all()
    )
    open_incidents = (
        db.query(Incident)
        .filter(Incident.status == "open")
        .order_by(desc(Incident.created_at))
        .limit(10)
        .all()
    )
    status_counts = {status: 0 for status in ["PASS", "WARN", "FAIL", "ERROR"]}
    for monitor in monitors:
        if monitor.status in status_counts:
            status_counts[monitor.status] += 1

    target_count = sum(resolve_monitor_targets(monitor).stats["total"] for monitor in monitors)
    max_abs_diff = db.query(func.max(MonitorRun.max_abs_diff)).scalar()
    abnormal_points = db.query(func.sum(MonitorRun.abnormal_points)).scalar() or 0
    missing_points = db.query(func.sum(MonitorRun.missing_points)).scalar() or 0
    latest_dimension_summary = {}
    if latest_runs:
        latest_dimension_summary = _dimension_summary_from_run(latest_runs[0])
    latest_comparable_run = next((run for run in latest_runs if _has_comparable_data(run)), None)
    comparable_dimension_summary = _dimension_summary_from_run(latest_comparable_run) if latest_comparable_run else {}
    return DashboardSummary(
        metric_count=len(metrics),
        active_metric_count=sum(1 for metric in metrics if metric.status == "ACTIVE"),
        data_source_count=db.query(func.count(DataSourceDefinition.id)).scalar() or 0,
        compare_rule_count=db.query(func.count(CompareRuleDefinition.id)).scalar() or 0,
        report_count=db.query(func.count(ReportSnapshot.id)).scalar() or 0,
        metric_status_counts=_count_metric_status(metrics),
        monitors=len(monitors),
        target_count=target_count,
        pass_count=status_counts["PASS"],
        warn_count=status_counts["WARN"],
        fail_count=status_counts["FAIL"],
        error_count=status_counts["ERROR"],
        latest_runs=latest_runs,
        latest_reports=latest_reports,
        open_incidents=open_incidents,
        open_incident_count=len(open_incidents),
        max_abs_diff=max_abs_diff,
        abnormal_points=int(abnormal_points),
        missing_points=int(missing_points),
        latest_dimension_summary=latest_dimension_summary,
        latest_comparable_run=latest_comparable_run,
        comparable_dimension_summary=comparable_dimension_summary,
        metric_health=_metric_health_rows(db, metrics, monitors),
    )


def _count_metric_status(metrics: list[MetricDefinition]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for metric in metrics:
        counts[metric.status] = counts.get(metric.status, 0) + 1
    return counts


def _metric_health_rows(db: Session, metrics: list[MetricDefinition], monitors: list[Monitor]) -> list[dict[str, Any]]:
    monitor_by_id = {monitor.id: monitor for monitor in monitors}
    rows: list[dict[str, Any]] = []
    for metric in sorted(metrics, key=lambda item: (item.domain, item.title)):
        datasets = metric.datasets if isinstance(metric.datasets, list) else []
        source_ids = [str(item.get("source_id")) for item in datasets if item.get("source_id")]
        rule_ids = [str(rule_id) for rule_id in metric.compare_rule_ids or []]
        monitor_ids = [str(monitor_id) for monitor_id in metric.monitor_ids or []]
        metric_monitors = [monitor_by_id[monitor_id] for monitor_id in monitor_ids if monitor_id in monitor_by_id]
        metric_monitor_keys = {monitor.id for monitor in metric_monitors}
        for monitor in monitors:
            if monitor.id in metric_monitor_keys:
                continue
            if str((monitor.schema_definition or {}).get("metric_id") or "") == metric.id:
                metric_monitors.append(monitor)
                metric_monitor_keys.add(monitor.id)

        latest_run = (
            db.query(MonitorRun)
            .filter(MonitorRun.monitor_id.in_([monitor.id for monitor in metric_monitors]))
            .order_by(desc(MonitorRun.started_at))
            .first()
            if metric_monitors
            else None
        )
        latest_report = (
            db.query(ReportSnapshot)
            .filter(ReportSnapshot.metric_id == metric.id)
            .order_by(desc(ReportSnapshot.created_at))
            .first()
        )
        data_sources = (
            db.query(DataSourceDefinition)
            .filter(DataSourceDefinition.id.in_(source_ids))
            .all()
            if source_ids
            else []
        )
        target_count = sum(resolve_monitor_targets(monitor).stats["total"] for monitor in metric_monitors)
        rows.append(
            {
                "metric_id": metric.id,
                "title": metric.title,
                "domain": metric.domain,
                "metric_type": metric.metric_type,
                "status": latest_run.status if latest_run else _metric_row_status(metric, metric_monitors),
                "definition_status": metric.status,
                "monitor_count": len(metric_monitors),
                "target_count": target_count,
                "data_source_count": len(source_ids),
                "active_source_count": sum(1 for source in data_sources if source.status == "ACTIVE"),
                "rule_count": len(rule_ids),
                "latest_run": _run_brief(latest_run),
                "latest_report": _report_brief(latest_report),
                "max_abs_diff": latest_run.max_abs_diff if latest_run else None,
                "abnormal_points": latest_run.abnormal_points if latest_run else 0,
                "missing_points": latest_run.missing_points if latest_run else 0,
            }
        )
    return rows


def _metric_row_status(metric: MetricDefinition, monitors: list[Monitor]) -> str:
    if not monitors:
        return metric.status
    statuses = [monitor.status for monitor in monitors]
    for status in ["ERROR", "FAIL", "WARN", "RUNNING", "PASS"]:
        if status in statuses:
            return status
    if metric.status == "DESIGNED":
        return "DESIGNED"
    return "UNKNOWN"


def _run_brief(run: MonitorRun | None) -> dict[str, Any] | None:
    if not run:
        return None
    return {
        "id": run.id,
        "monitor_id": run.monitor_id,
        "status": run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "duration_ms": run.duration_ms,
        "total_targets": run.total_targets,
        "pass_targets": run.pass_targets,
        "warn_targets": run.warn_targets,
        "fail_targets": run.fail_targets,
        "error_targets": run.error_targets,
        "max_abs_diff": run.max_abs_diff,
        "abnormal_points": run.abnormal_points,
        "missing_points": run.missing_points,
    }


def _report_brief(report: ReportSnapshot | None) -> dict[str, Any] | None:
    if not report:
        return None
    return {
        "id": report.id,
        "status": report.status,
        "report_type": report.report_type,
        "created_at": report.created_at.isoformat() if report.created_at else None,
    }


def _has_comparable_data(run: MonitorRun) -> bool:
    summary = run.summary or {}
    details_count = int(summary.get("details_count") or 0)
    return run.max_abs_diff is not None or details_count > 1


def _dimension_summary_from_run(run: MonitorRun | None) -> dict[str, Any]:
    if not run:
        return {}
    summary = run.summary or {}
    existing = summary.get("dimension_summary")
    if existing:
        return existing

    targets = summary.get("targets") or []
    result = {
        "total_targets": len(targets),
        "by_status": _count_target(targets, "status"),
        "by_symbol": _count_target(targets, "symbol"),
        "by_safurisk_mt": _count_target_dimension(targets, "safurisk_mt"),
        "by_riskhub_server_id": _count_target_dimension(targets, "riskhub_server_id"),
        "by_account_group": _count_target_dimension(targets, "account_group"),
        "by_account_source": _count_target_dimension(targets, "account_source"),
        "by_priority": _count_target_dimension(targets, "priority"),
        "top_max_abs_diff": _top_target_metric(targets, "max_abs_diff"),
        "top_missing_points": _top_target_metric(targets, "missing_points"),
        "top_abnormal_points": _top_target_metric(targets, "abnormal_points"),
    }
    return result


def _count_target(targets: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in targets:
        value = str(target.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _count_target_dimension(targets: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in targets:
        value = str(_target_dimension_value(target, key))
        counts[value] = counts.get(value, 0) + 1
    return counts


def _target_dimension_value(target: dict[str, Any], key: str) -> str:
    dimensions = target.get("dimensions") or {}
    value = dimensions.get(key) or target.get(key)
    if value is not None:
        return str(value)
    parsed = _parse_time_decay_target_id(str(target.get("target_id") or ""))
    if key in parsed:
        return parsed[key]
    return "unknown"


def _parse_time_decay_target_id(target_id: str) -> dict[str, str]:
    parts = target_id.split("_")
    if len(parts) < 6 or parts[0] != "time" or parts[1] != "decay":
        return {}
    return {
        "login": parts[2],
        "safurisk_mt": parts[3],
        "riskhub_server_id": parts[4],
        "symbol": "_".join(parts[5:]),
    }


def _top_target_metric(targets: list[dict[str, Any]], metric: str, limit: int = 10) -> list[dict[str, Any]]:
    items = [
        {
            "target_id": target.get("target_id"),
            "login": _target_dimension_value(target, "login"),
            "account_id": _target_dimension_value(target, "account_id"),
            "symbol": _target_dimension_value(target, "symbol"),
            "currency": _target_dimension_value(target, "currency"),
            "wallet_type": _target_dimension_value(target, "wallet_type"),
            "status": target.get("status"),
            metric: target.get(metric),
        }
        for target in targets
        if target.get(metric) is not None
    ]
    return sorted(items, key=lambda item: float(item.get(metric) or 0), reverse=True)[:limit]


@router.get("/targets/overview", response_model=TargetInventorySummary)
def target_inventory_overview(db: Session = Depends(get_db)) -> TargetInventorySummary:
    monitors = db.query(Monitor).order_by(Monitor.created_at).all()
    metrics = db.query(MetricDefinition).all()
    metric_by_id = {metric.id: metric for metric in metrics}
    latest_runs = _latest_run_by_monitor(db, [monitor.id for monitor in monitors])

    rows: list[dict[str, Any]] = []
    monitor_rows: list[dict[str, Any]] = []
    source_keys: set[str] = set()
    metric_ids: set[str] = set()

    for monitor in monitors:
        resolution = resolve_monitor_targets(monitor)
        metric_id = str((monitor.schema_definition or {}).get("metric_id") or "")
        metric = metric_by_id.get(metric_id)
        if metric_id:
            metric_ids.add(metric_id)
        latest_run = latest_runs.get(monitor.id)
        run_target_map = _run_target_map(latest_run)
        source_config = resolution.source_config or {}
        sources = source_config.get("sources") or []

        monitor_rows.append(
            {
                "monitor_id": monitor.id,
                "monitor_title": monitor.title,
                "monitor_type": monitor.monitor_type,
                "metric_id": metric_id or None,
                "metric_title": metric.title if metric else None,
                "status": latest_run.status if latest_run else monitor.status,
                "target_count": len(resolution.targets),
                "source_count": len(sources),
                "source_strategy": source_config.get("strategy", "legacy_inline"),
                "warnings": resolution.warnings,
                "latest_run": _run_brief(latest_run),
                "target_stats": resolution.stats,
            }
        )

        for target in resolution.targets:
            target_id = str(target.get("target_id") or "")
            run_target = run_target_map.get(target_id, {})
            dimensions = _merge_dimensions(target, run_target)
            source = target.get("target_source") or {}
            source_id = str(source.get("id") or dimensions.get("account_source") or target.get("account_source") or "unknown")
            source_type = str(source.get("type") or "unknown")
            source_keys.add(source_id)
            rows.append(
                {
                    "target_id": target_id,
                    "monitor_id": monitor.id,
                    "monitor_title": monitor.title,
                    "monitor_type": monitor.monitor_type,
                    "metric_id": metric_id or None,
                    "metric_title": metric.title if metric else None,
                    "metric_type": metric.metric_type if metric else None,
                    "domain": monitor.domain,
                    "status": str(run_target.get("status") or "UNKNOWN"),
                    "enabled": bool(target.get("enabled", True)),
                    "source_id": source_id,
                    "source_type": source_type,
                    "target_source": source,
                    "last_run_id": latest_run.id if latest_run else None,
                    "last_run_at": latest_run.started_at.isoformat() if latest_run and latest_run.started_at else None,
                    "max_abs_diff": _number_or_none(run_target.get("max_abs_diff")),
                    "missing_points": int(run_target.get("missing_points") or 0),
                    "abnormal_points": int(run_target.get("abnormal_points") or 0),
                    "error_type": run_target.get("error_type"),
                    "error_message": run_target.get("error_message"),
                    "dimensions": dimensions,
                    "login": _dimension_value(dimensions, target, "login"),
                    "account_id": _dimension_value(dimensions, target, "account_id"),
                    "symbol": _dimension_value(dimensions, target, "symbol"),
                    "currency": _dimension_value(dimensions, target, "currency"),
                    "wallet_type": _dimension_value(dimensions, target, "wallet_type"),
                    "business_time": _dimension_value(dimensions, target, "business_time"),
                    "safurisk_mt": _dimension_value(dimensions, target, "safurisk_mt"),
                    "riskhub_server_id": _dimension_value(dimensions, target, "riskhub_server_id"),
                    "account_group": _dimension_value(dimensions, target, "account_group"),
                    "account_source": _dimension_value(dimensions, target, "account_source"),
                    "source_system": _dimension_value(dimensions, target, "source_system"),
                    "priority": _dimension_value(dimensions, target, "priority"),
                    "region": _dimension_value(dimensions, target, "region"),
                    "business_unit": _dimension_value(dimensions, target, "business_unit"),
                }
            )

    return TargetInventorySummary(
        total_targets=len(rows),
        monitor_count=len(monitors),
        metric_count=len(metric_ids),
        active_target_count=sum(1 for row in rows if row.get("enabled")),
        source_count=len(source_keys),
        dimension_keys=DIMENSION_KEYS,
        rollups=_target_inventory_rollups(rows),
        monitors=monitor_rows,
        targets=rows,
    )


def _latest_run_by_monitor(db: Session, monitor_ids: list[str]) -> dict[str, MonitorRun]:
    if not monitor_ids:
        return {}
    latest: dict[str, MonitorRun] = {}
    runs = (
        db.query(MonitorRun)
        .filter(MonitorRun.monitor_id.in_(monitor_ids))
        .order_by(desc(MonitorRun.started_at))
        .all()
    )
    for run in runs:
        latest.setdefault(run.monitor_id, run)
    return latest


def _run_target_map(run: MonitorRun | None) -> dict[str, dict[str, Any]]:
    if not run:
        return {}
    targets = (run.summary or {}).get("targets") or []
    return {
        str(target.get("target_id")): target
        for target in targets
        if isinstance(target, dict) and target.get("target_id")
    }


def _merge_dimensions(target: dict[str, Any], run_target: dict[str, Any]) -> dict[str, Any]:
    dimensions = target_dimensions(target)
    run_dimensions = run_target.get("dimensions") or {}
    if isinstance(run_dimensions, dict):
        dimensions.update({key: value for key, value in run_dimensions.items() if value is not None})
    return dimensions


def _dimension_value(dimensions: dict[str, Any], target: dict[str, Any], key: str) -> str | None:
    value = dimensions.get(key)
    if value is None:
        value = target.get(key)
    return None if value is None else str(value)


def _target_inventory_rollups(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "by_status": _count_rows(rows, "status"),
        "by_metric": _count_rows(rows, "metric_title"),
        "by_monitor": _count_rows(rows, "monitor_title"),
        "by_domain": _count_rows(rows, "domain"),
        "by_source_type": _count_rows(rows, "source_type"),
        "by_account_source": _count_rows(rows, "account_source"),
        "by_account_group": _count_rows(rows, "account_group"),
        "by_priority": _count_rows(rows, "priority"),
        "by_symbol": _count_rows(rows, "symbol"),
        "by_currency": _count_rows(rows, "currency"),
        "by_wallet_type": _count_rows(rows, "wallet_type"),
        "by_region": _count_rows(rows, "region"),
        "by_business_unit": _count_rows(rows, "business_unit"),
        "top_max_abs_diff": _top_rows(rows, "max_abs_diff"),
        "top_missing_points": _top_rows(rows, "missing_points"),
        "top_abnormal_points": _top_rows(rows, "abnormal_points"),
    }


def _count_rows(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _top_rows(rows: list[dict[str, Any]], key: str, limit: int = 10) -> list[dict[str, Any]]:
    candidates = [
        {
            "target_id": row.get("target_id"),
            "metric_title": row.get("metric_title"),
            "monitor_title": row.get("monitor_title"),
            "status": row.get("status"),
            "login": row.get("login"),
            "account_id": row.get("account_id"),
            "symbol": row.get("symbol"),
            "currency": row.get("currency"),
            "wallet_type": row.get("wallet_type"),
            key: row.get(key),
        }
        for row in rows
        if row.get(key) is not None
    ]
    return sorted(candidates, key=lambda item: float(item.get(key) or 0), reverse=True)[:limit]


def _number_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@router.get("/monitors", response_model=list[MonitorOut])
def list_monitors(db: Session = Depends(get_db)) -> list[Monitor]:
    return db.query(Monitor).order_by(Monitor.created_at).all()


@router.post("/monitors", response_model=MonitorOut)
def upsert_monitor(payload: MonitorUpsert, db: Session = Depends(get_db)) -> Monitor:
    return _upsert_catalog_definition(db, Monitor, payload.model_dump())


@router.get("/monitors/{monitor_id}", response_model=MonitorOut)
def get_monitor(monitor_id: str, db: Session = Depends(get_db)) -> Monitor:
    monitor = db.get(Monitor, monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return monitor


@router.get("/monitors/{monitor_id}/targets")
def get_monitor_targets(
    monitor_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    overview_source: str | None = None,
    target_source_page: str | None = None,
    overview_symbol_category: str | None = None,
    overview_symbols: list[str] | None = Query(default=None),
    target_limit: int | None = None,
    target_offset: int | None = None,
    db: Session = Depends(get_db),
) -> dict:
    monitor = db.get(Monitor, monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    date_range_override = (
        {"start_date": start_date, "end_date": end_date}
        if start_date and end_date
        else None
    )
    resolution = resolve_monitor_targets(
        monitor,
        date_range_override=date_range_override,
        runtime_overview_source=overview_source,
        runtime_target_source_page=target_source_page,
        runtime_overview_symbol_category=overview_symbol_category,
        runtime_overview_symbols=overview_symbols,
        runtime_target_limit=target_limit,
        runtime_target_offset=target_offset,
    )
    return {
        "monitor_id": monitor.id,
        "target_resolution": resolution.source_config,
        "stats": resolution.stats,
        "warnings": resolution.warnings,
        "targets": resolution.targets,
    }


@router.post("/monitors/{monitor_id}/run", response_model=RunOut)
async def run_monitor_endpoint(
    monitor_id: str,
    payload: RunRequest | None = None,
    db: Session = Depends(get_db),
) -> MonitorRun:
    monitor = db.get(Monitor, monitor_id)
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    if not monitor.enabled:
        raise HTTPException(status_code=400, detail="Monitor is disabled")
    try:
        return await run_monitor(
            db,
            monitor,
            trigger=(payload.trigger if payload else "manual"),
            start_date=(payload.start_date if payload else None),
            end_date=(payload.end_date if payload else None),
            position_mode=(payload.position_mode if payload else None),
            manual_logins=(payload.manual_logins if payload else None),
            overview_source=(payload.overview_source if payload else None),
            target_source_page=(payload.target_source_page if payload else None),
            overview_symbol_category=(payload.overview_symbol_category if payload else None),
            overview_symbols=(payload.overview_symbols if payload else None),
            target_limit=(payload.target_limit if payload else None),
            target_offset=(payload.target_offset if payload else None),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runs", response_model=list[RunOut])
def list_runs(db: Session = Depends(get_db)) -> list[MonitorRun]:
    return db.query(MonitorRun).order_by(desc(MonitorRun.started_at)).limit(50).all()


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, db: Session = Depends(get_db)) -> MonitorRun:
    run = db.get(MonitorRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/runs/{run_id}/findings", response_model=list[FindingOut])
def list_findings(run_id: str, db: Session = Depends(get_db)) -> list[Finding]:
    return db.query(Finding).filter(Finding.run_id == run_id).order_by(Finding.time_value).all()


@router.get("/runs/{run_id}/details", response_model=list[ComparisonDetailOut])
def list_details(run_id: str, db: Session = Depends(get_db)) -> list[ComparisonDetail]:
    return (
        db.query(ComparisonDetail)
        .filter(ComparisonDetail.run_id == run_id)
        .order_by(ComparisonDetail.target_id, ComparisonDetail.time_value)
        .all()
    )


@router.get("/runs/{run_id}/time-decay/riskhub-json")
def get_time_decay_riskhub_json(
    run_id: str,
    target_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _time_decay_artifact_json(
        run_id=run_id,
        target_id=target_id,
        summary_key="riskhub_artifact",
        filename="riskhub_response.redacted.json",
        label="RiskHub",
        db=db,
    )


@router.get("/runs/{run_id}/time-decay/safurisk-json")
def get_time_decay_safurisk_json(
    run_id: str,
    target_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _time_decay_artifact_json(
        run_id=run_id,
        target_id=target_id,
        summary_key="safurisk_artifact",
        filename="safurisk_response.redacted.json",
        label="Safu",
        db=db,
    )


def _time_decay_artifact_json(
    *,
    run_id: str,
    target_id: str,
    summary_key: str,
    filename: str,
    label: str,
    db: Session,
) -> dict[str, Any]:
    run = db.get(MonitorRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    target_summary = _run_target_summary(run, target_id)
    artifact = str(target_summary.get(summary_key) or "").strip()
    path = Path(artifact) if artifact else settings.artifact_dir / "runs" / run_id / target_id / filename
    safe_path = _safe_artifact_path(path, run_id)
    if not safe_path.exists():
        raise HTTPException(status_code=404, detail=f"{label} JSON artifact not found for selected target")
    try:
        payload = json.loads(safe_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail=f"{label} JSON artifact is invalid") from exc

    return {
        "run_id": run_id,
        "target_id": target_id,
        "system": label,
        "artifact": str(safe_path),
        "payload": payload,
    }


def _run_target_summary(run: MonitorRun, target_id: str) -> dict[str, Any]:
    for item in (run.summary or {}).get("targets") or []:
        if isinstance(item, dict) and str(item.get("target_id") or "") == str(target_id):
            return item
    raise HTTPException(status_code=404, detail="Target not found in selected run")


def _safe_artifact_path(path: Path, run_id: str) -> Path:
    root = (settings.artifact_dir / "runs" / run_id).resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid artifact path") from exc
    return resolved


@router.post("/exports/time-decay-login-report")
def export_time_decay_login_report(payload: dict[str, Any]) -> dict[str, str]:
    report = payload.get("report") if isinstance(payload.get("report"), dict) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    content = _build_time_decay_login_report_xls(report, rows)

    filename = _time_decay_report_filename(report)
    token = uuid4().hex
    _cleanup_export_files()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    (EXPORT_DIR / f"{token}.xls").write_bytes(content)
    (EXPORT_DIR / f"{token}.name").write_text(filename, encoding="utf-8")
    return {
        "filename": filename,
        "downloadUrl": f"/api/exports/time-decay-login-report/files/{token}/{filename}",
    }


@router.post("/exports/time-decay-login-report/download")
async def download_time_decay_login_report_direct(request: Request) -> Response:
    payload = _payload_from_urlencoded_body(await request.body())
    report = payload.get("report") if isinstance(payload.get("report"), dict) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return _excel_download_response(
        _build_time_decay_login_report_xls(report, rows),
        _time_decay_report_filename(report),
    )


@router.get("/exports/time-decay-login-report/files/{token}/{filename}")
def download_time_decay_login_report_with_filename(token: str, filename: str) -> FileResponse:
    return _time_decay_login_report_file_response(token)


@router.get("/exports/time-decay-login-report/files/{token}")
def download_time_decay_login_report(token: str) -> FileResponse:
    return _time_decay_login_report_file_response(token)


def _time_decay_login_report_file_response(token: str) -> FileResponse:
    if not token.isalnum():
        raise HTTPException(status_code=404, detail="Export file not found")
    file_path = EXPORT_DIR / f"{token}.xls"
    name_path = EXPORT_DIR / f"{token}.name"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Export file not found")
    filename = name_path.read_text(encoding="utf-8").strip() if name_path.exists() else f"Time-Decay-Report-{token}.xls"
    return FileResponse(
        file_path,
        media_type="application/vnd.ms-excel",
        filename=filename,
    )


def _payload_from_urlencoded_body(body: bytes) -> dict[str, Any]:
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True)
        raw_payload = parsed.get("payload", ["{}"])[0]
        payload = json.loads(raw_payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid export payload") from exc
    return payload if isinstance(payload, dict) else {}


def _time_decay_report_filename(report: dict[str, Any]) -> str:
    run_id = str(report.get("runId") or report.get("run_id") or "latest")
    return f"Time-Decay-Report-{_filename_part(run_id)}.xls"


def _excel_download_response(content: bytes, filename: str) -> Response:
    encoded_filename = quote(filename)
    return Response(
        content=content,
        media_type="application/vnd.ms-excel",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{filename}\"; filename*=UTF-8''{encoded_filename}"
            ),
            "Content-Length": str(len(content)),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(db: Session = Depends(get_db)) -> list[Incident]:
    return db.query(Incident).order_by(desc(Incident.created_at)).limit(100).all()


@router.post("/incidents/{incident_id}/ack", response_model=IncidentOut)
def ack_incident(incident_id: str, db: Session = Depends(get_db)) -> Incident:
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return update_incident_status(db, incident, "acknowledged")


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentOut)
def resolve_incident(incident_id: str, db: Session = Depends(get_db)) -> Incident:
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return update_incident_status(db, incident, "resolved")


@router.post("/incidents/{incident_id}/suppress", response_model=IncidentOut)
def suppress_incident(incident_id: str, db: Session = Depends(get_db)) -> Incident:
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return update_incident_status(db, incident, "suppressed")


@router.post("/incidents/{incident_id}/reopen", response_model=IncidentOut)
def reopen_incident(incident_id: str, db: Session = Depends(get_db)) -> Incident:
    incident = db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return update_incident_status(db, incident, "open")


@router.get("/schema-definitions")
def schema_definitions(db: Session = Depends(get_db)) -> list[dict]:
    monitors = db.query(Monitor).all()
    return [
        {
            "monitor_id": monitor.id,
            "monitor_name": monitor.name,
            "schema_definition": monitor.schema_definition,
            "compare_rule": monitor.compare_rule,
        }
        for monitor in monitors
    ]


@router.post("/schema-definitions/preview")
def schema_preview(payload: SchemaPreviewRequest) -> dict:
    target = payload.target or {
        "target_id": "preview",
        "login": "preview",
        "safurisk_mt": "preview",
        "riskhub_server_id": "preview",
        "symbol": "GBPUSD",
    }
    if payload.dataset_name == "safurisk_time_decay_curve":
        normalized = normalize_safurisk_time_decay(payload.response_json, target)
    elif payload.dataset_name == "riskhub_time_decay_curve":
        normalized = normalize_riskhub_time_decay(payload.response_json, target)
    else:
        raise HTTPException(status_code=400, detail="Unsupported dataset")
    return {
        "dataset": normalized.dataset,
        "dimensions": {
            "system": normalized.system,
            "login": normalized.login,
            "server": normalized.server,
            "symbol": normalized.symbol,
        },
        "source_count": normalized.source_count,
        "points": [point.__dict__ for point in normalized.points[:100]],
        "point_count": len(normalized.points),
    }


def _build_time_decay_login_report_xls(report: dict[str, Any], rows: list[Any]) -> bytes:
    normalized_rows = [row for row in rows if isinstance(row, dict)]
    counts = _excel_status_counts(normalized_rows)
    over_threshold_points = sum(_int_value(row.get("overThresholdPoints")) for row in normalized_rows)
    missing_points = sum(_int_value(row.get("missingPoints")) for row in normalized_rows)
    skipped = sum(1 for row in normalized_rows if bool(row.get("skipTimeDecay")))
    symbol_unavailable = sum(1 for row in normalized_rows if bool(row.get("symbolUnavailable")))
    max_abs_diff = _number_or_text(
        report.get("maxAbsDiff")
        or report.get("max_abs_diff")
        or max((_float_value(row.get("maxAbsDiff")) for row in normalized_rows), default=None)
    )

    workbook = xlwt.Workbook(encoding="utf-8")
    styles = _xls_styles()
    sheet = workbook.add_sheet(TIME_DECAY_REPORT_NAME)

    row_index = 0
    sheet.write(row_index, 0, TIME_DECAY_REPORT_NAME, styles["title"])
    row_index += 1
    row_index = _write_xls_row(sheet, row_index, ["指标", "值"], styles, header=True)
    for label, value in [
        ("生成时间", report.get("generatedAt") or datetime.utcnow().isoformat(timespec="seconds")),
        ("Run", report.get("runId") or "-"),
        ("Run 状态", report.get("runStatus") or "-"),
        ("数据来源", report.get("source") or "-"),
        ("查询日期", report.get("dateRange") or "-"),
        ("X 轴窗口", report.get("window") or "-"),
        ("Position", report.get("position") or "-"),
        ("阈值", f"abs diff < {report.get('threshold') or '-'}"),
        ("Login 数", _int_value(report.get("totalLogins")) or _unique_row_count(normalized_rows, "login")),
        ("Symbol 记录数", len(normalized_rows)),
        ("PASS", counts["PASS"]),
        ("WARN", counts["WARN"]),
        ("FAIL", counts["FAIL"]),
        ("ERROR", counts["ERROR"]),
        ("最大偏差", max_abs_diff),
        (">=阈值点", over_threshold_points),
        ("缺失点", missing_points),
        ("无交易symbol跳过", skipped),
        ("Symbol不存在通过", symbol_unavailable),
        ("结论", report.get("verdict") or "-"),
    ]:
        row_index = _write_xls_row(sheet, row_index, [label, value], styles)

    headers = [
        "Rank",
        "Login",
        "Symbol",
        "Source",
        "状态",
        "Position",
        "Net Lots",
        "Safu close数量",
        "Safurisk MT",
        "日期范围",
        "点位数",
        "Common Points",
        "最大偏差",
        "平均偏差",
        "P95偏差",
        ">=阈值点",
        "缺失点",
        "最差时间",
        "Safurisk Y",
        "RiskHub Y",
        "最差 Abs Diff",
        "结论",
        "提示",
        "错误信息",
        "Safu URL",
        "RiskHub URL",
    ]
    row_index = _write_xls_row(sheet, row_index, headers, styles, header=True)
    for index, row in enumerate(normalized_rows, start=1):
        values = [
            index,
            row.get("login") or "-",
            row.get("symbol") or "-",
            row.get("source") or "-",
            row.get("status") or "-",
            row.get("position") or "-",
            _number_or_text(row.get("netLots")),
            _number_or_text(row.get("safuriskSymbolCloseCount") or row.get("selectedSymbolCloseCount")),
            row.get("safuriskMt") or "-",
            row.get("dateRange") or "-",
            _int_value(row.get("points")),
            _number_or_text(row.get("commonPoints")),
            _number_or_text(row.get("maxAbsDiff")),
            _number_or_text(row.get("avgAbsDiff")),
            _number_or_text(row.get("p95AbsDiff")),
            _int_value(row.get("overThresholdPoints")),
            _int_value(row.get("missingPoints")),
            row.get("worstTime") or "-",
            _number_or_text(row.get("worstSafurisk")),
            _number_or_text(row.get("worstRiskhub")),
            _number_or_text(row.get("worstAbsDiff")),
            row.get("conclusion") or "-",
            row.get("notice") or "-",
            row.get("errorMessage") or "-",
            row.get("safuriskUrl") or "-",
            row.get("riskhubUrl") or "-",
        ]
        row_index = _write_xls_row(sheet, row_index, values, styles)

    _set_xls_widths(
        sheet,
        [8, 38, 16, 16, 12, 12, 12, 16, 14, 24, 10, 14, 12, 12, 12, 12, 10, 12, 12, 12, 14, 42, 30, 60, 72, 72],
    )

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _xls_styles() -> dict[str, Any]:
    return {
        "normal": xlwt.easyxf("align: vert centre, wrap on;"),
        "title": xlwt.easyxf("font: bold on, height 320, colour_index teal; align: vert centre, wrap on;"),
        "section": xlwt.easyxf(
            "font: bold on, colour_index teal; pattern: pattern solid, fore_colour ice_blue; align: vert centre, wrap on;"
        ),
        "header": xlwt.easyxf(
            "font: bold on; pattern: pattern solid, fore_colour pale_blue; align: vert centre, wrap on;"
        ),
        "pass": xlwt.easyxf("font: bold on, colour_index green; align: vert centre, wrap on;"),
        "warn": xlwt.easyxf("font: bold on, colour_index brown; align: vert centre, wrap on;"),
        "fail": xlwt.easyxf("font: bold on, colour_index red; align: vert centre, wrap on;"),
        "link": xlwt.easyxf("font: underline single, colour_index blue; align: vert centre, wrap on;"),
    }


def _write_xls_section(sheet: Any, row_index: int, title: str, styles: dict[str, Any]) -> int:
    sheet.write(row_index, 0, title, styles["section"])
    return row_index + 1


def _write_xls_row(
    sheet: Any,
    row_index: int,
    values: list[Any],
    styles: dict[str, Any],
    header: bool = False,
) -> int:
    for column_index, value in enumerate(values):
        style = styles["header"] if header else _xls_style_for_value(value, styles)
        sheet.write(row_index, column_index, _xls_cell_value(value), style)
    return row_index + 1


def _xls_style_for_value(value: Any, styles: dict[str, Any]) -> Any:
    normalized = str(value or "").upper()
    if normalized == "PASS":
        return styles["pass"]
    if normalized == "WARN":
        return styles["warn"]
    if normalized in {"FAIL", "ERROR"}:
        return styles["fail"]
    return styles["normal"]


def _xls_cell_value(value: Any) -> Any:
    if isinstance(value, dict):
        return value.get("text") or value.get("href") or "-"
    if value is None or value == "":
        return "-"
    return value


def _set_xls_widths(sheet: Any, widths: list[int]) -> None:
    for index, width in enumerate(widths):
        sheet.col(index).width = min(max(width, 8), 100) * 256


def _cleanup_export_files() -> None:
    if not EXPORT_DIR.exists():
        return
    cutoff = time() - EXPORT_TTL_SECONDS
    for path in EXPORT_DIR.iterdir():
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue


def _xls_sheet_name(value: str) -> str:
    cleaned = "".join("_" if char in "[]:*?/\\\"" else char for char in value).strip("'")
    return (cleaned or "time-decay-login-report")[:31]


def _excel_status_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "ERROR": 0, "UNKNOWN": 0}
    for row in rows:
        status = str(row.get("status") or "UNKNOWN").upper()
        if status in counts:
            counts[status] += 1
        else:
            counts["UNKNOWN"] += 1
    return counts


def _excel_report_highlights(report: dict[str, Any], rows: list[dict[str, Any]]) -> list[str]:
    counts = _excel_status_counts(rows)
    threshold = report.get("threshold") or "-"
    messages = [
        f"本次导出当前列表全部 {len(rows)} 个 login，查询范围 {report.get('dateRange') or '-'}，阈值为 abs diff < {threshold}。",
        f"结果分布：PASS {counts['PASS']} 个，WARN {counts['WARN']} 个，FAIL {counts['FAIL']} 个，ERROR {counts['ERROR']} 个。",
    ]
    over_threshold_points = sum(_int_value(row.get("overThresholdPoints")) for row in rows)
    missing_points = sum(_int_value(row.get("missingPoints")) for row in rows)
    if over_threshold_points:
        messages.append(f"共有 {over_threshold_points} 个时间点达到或超过阈值，建议优先核对明细中的 FAIL 账号。")
    else:
        messages.append("当前列表未发现达到或超过阈值的时间点。")
    if missing_points:
        messages.append(f"共有 {missing_points} 个缺失点，建议核对两套系统同一时间范围下的数据完整性。")
    skipped = sum(1 for row in rows if bool(row.get("skipTimeDecay")))
    if skipped:
        messages.append(f"{skipped} 个 login 当前无交易 symbol，已跳过 Time Decay 请求并按通过展示。")
    unavailable = sum(1 for row in rows if bool(row.get("symbolUnavailable")))
    if unavailable:
        messages.append(f"{unavailable} 个 login 的选中 symbol 当前不可用，已按通过展示。")
    return messages


def _excel_top_risk_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    priority = {"ERROR": 4, "FAIL": 3, "WARN": 2, "UNKNOWN": 1}
    return sorted(
        [
            row
            for row in rows
            if not row.get("skipTimeDecay") and not row.get("symbolUnavailable") and str(row.get("status") or "").upper() != "PASS"
        ],
        key=lambda row: (
            priority.get(str(row.get("status") or "UNKNOWN").upper(), 0),
            _float_value(row.get("maxAbsDiff")),
            _int_value(row.get("overThresholdPoints")),
        ),
        reverse=True,
    )


def _cell_text(value: Any) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _number_or_text(value: Any) -> Any:
    if value is None or value == "":
        return "-"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == float("inf") or number == float("-inf"):
        return "-"
    return round(number, 4)


def _unique_row_count(rows: list[dict[str, Any]], key: str) -> int:
    return len({str(row.get(key)) for row in rows if row.get(key) not in {None, ""}})


def _int_value(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _float_value(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("-inf")


def _filename_part(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"_", "-"} else "_" for char in value)[:80] or "latest"
