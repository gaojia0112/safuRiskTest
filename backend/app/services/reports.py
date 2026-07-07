from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import ComparisonDetail, Monitor, MonitorRun, ReportSnapshot, new_id
from app.services.target_resolver import resolve_monitor_targets


def create_report_snapshot_for_run(db: Session, run: MonitorRun, monitor: Monitor) -> ReportSnapshot:
    existing = db.query(ReportSnapshot).filter(ReportSnapshot.run_id == run.id).first()

    metric_id = str((monitor.schema_definition or {}).get("metric_id") or monitor.name)
    summary = run.summary or {}
    dimension_summary = summary.get("dimension_summary") or {}
    targets = summary.get("targets") or []
    report_summary = {
            "monitor_title": monitor.title,
            "run_id": run.id,
            "trigger": run.trigger,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "duration_ms": run.duration_ms,
            "total_targets": run.total_targets,
            "pass_targets": run.pass_targets,
            "warn_targets": run.warn_targets,
            "fail_targets": run.fail_targets,
            "error_targets": run.error_targets,
            "max_abs_diff": run.max_abs_diff,
            "missing_points": run.missing_points,
            "abnormal_points": run.abnormal_points,
            "top_targets": _top_targets(targets),
            "time_decay": _time_decay_report_payload(db, run, monitor, targets),
    }
    if existing:
        existing.metric_id = metric_id
        existing.monitor_id = monitor.id
        existing.title = f"{monitor.title} / {run.status} / {run.started_at:%Y-%m-%d %H:%M:%S}"
        existing.status = run.status
        existing.report_type = "time_decay_curve_report"
        existing.summary = report_summary
        existing.dimensions = dimension_summary
        existing.artifacts = _artifacts_from_targets(targets)
        existing.created_at = datetime.utcnow()
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    report = ReportSnapshot(
        id=new_id("report"),
        metric_id=metric_id,
        monitor_id=monitor.id,
        run_id=run.id,
        title=f"{monitor.title} / {run.status} / {run.started_at:%Y-%m-%d %H:%M:%S}",
        status=run.status,
        report_type="time_decay_curve_report",
        summary=report_summary,
        dimensions=dimension_summary,
        artifacts=_artifacts_from_targets(targets),
        created_at=datetime.utcnow(),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def _top_targets(targets: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    items = [
        {
            "target_id": target.get("target_id"),
            "login": (target.get("dimensions") or {}).get("login") or target.get("login"),
            "account_id": (target.get("dimensions") or {}).get("account_id") or target.get("account_id"),
            "symbol": (target.get("dimensions") or {}).get("symbol") or target.get("symbol"),
            "currency": (target.get("dimensions") or {}).get("currency") or target.get("currency"),
            "wallet_type": (target.get("dimensions") or {}).get("wallet_type") or target.get("wallet_type"),
            "status": target.get("status"),
            "max_abs_diff": target.get("max_abs_diff"),
            "missing_points": target.get("missing_points"),
            "abnormal_points": target.get("abnormal_points"),
        }
        for target in targets
    ]
    return sorted(
        items,
        key=lambda item: (
            float(item.get("max_abs_diff") or 0),
            int(item.get("missing_points") or 0),
            int(item.get("abnormal_points") or 0),
        ),
        reverse=True,
    )[:limit]


def _time_decay_report_payload(
    db: Session,
    run: MonitorRun,
    monitor: Monitor,
    targets: list[dict[str, Any]],
) -> dict[str, Any]:
    rule = monitor.compare_rule or {}
    window = rule.get("window") or {}
    threshold = float((rule.get("thresholds") or {}).get("abs_diff_normal_lte", 40))
    details = (
        db.query(ComparisonDetail)
        .filter(ComparisonDetail.run_id == run.id)
        .order_by(ComparisonDetail.target_id, ComparisonDetail.time_value)
        .all()
    )
    details_by_target: dict[str, list[ComparisonDetail]] = {}
    for detail in details:
        details_by_target.setdefault(detail.target_id, []).append(detail)
    try:
        resolved_targets = {
            str(target.get("target_id")): target for target in resolve_monitor_targets(monitor).targets
        }
    except Exception:
        resolved_targets = {}

    target_reports = []
    for target in targets:
        target_id = str(target.get("target_id") or "")
        resolved_target = resolved_targets.get(target_id) or {}
        dimensions = target.get("dimensions") or {}
        resolved_dimensions = resolved_target.get("dimensions") or {}
        target_search_conditions = target.get("search_conditions") or {}
        search_window = target_search_conditions.get("window") or {}
        search_thresholds = target_search_conditions.get("thresholds") or {}
        condition_threshold = (
            target_search_conditions.get("threshold")
            or search_thresholds.get("abs_diff_normal_lte")
            or threshold
        )
        condition_window = _report_window(search_window, window)
        xy_data = [
            {
                "time": detail.time_value,
                "x": f"{detail.time_value}s" if detail.time_value is not None else None,
                "safurisk_y": detail.left_value,
                "riskhub_y": detail.right_value,
                "diff": detail.diff,
                "abs_diff": detail.abs_diff,
                "threshold": float(condition_threshold),
                "status": detail.status,
                "severity": detail.severity,
                "flags": detail.flags,
            }
            for detail in details_by_target.get(target_id, [])
            if detail.time_value is not None and detail.time_value > -999999
        ]
        target_reports.append(
            {
                "target_id": target_id,
                "login": dimensions.get("login") or target.get("login"),
                "symbol": dimensions.get("symbol") or target.get("symbol"),
                "status": target.get("status"),
                "search_conditions": {
                    "login": target_search_conditions.get("login") or dimensions.get("login") or target.get("login") or resolved_target.get("login"),
                    "symbol": target_search_conditions.get("symbol") or dimensions.get("symbol") or target.get("symbol") or resolved_target.get("symbol"),
                    "safurisk_mt": target_search_conditions.get("safurisk_mt") or dimensions.get("safurisk_mt") or target.get("safurisk_mt") or resolved_dimensions.get("safurisk_mt") or resolved_target.get("safurisk_mt"),
                    "riskhub_server_id": target_search_conditions.get("riskhub_server_id") or dimensions.get("riskhub_server_id") or target.get("riskhub_server_id") or resolved_dimensions.get("riskhub_server_id") or resolved_target.get("riskhub_server_id"),
                    "start_date": target_search_conditions.get("start_date") or target.get("start_date") or resolved_target.get("start_date"),
                    "end_date": target_search_conditions.get("end_date") or target.get("end_date") or resolved_target.get("end_date"),
                    "window": condition_window,
                    "threshold": float(condition_threshold),
                },
                "summary": {
                    "max_abs_diff": target.get("max_abs_diff"),
                    "missing_points": target.get("missing_points"),
                    "abnormal_points": target.get("abnormal_points"),
                    "error_message": target.get("error_message"),
                    "points": len(xy_data),
                    "has_chart": bool(xy_data),
                },
                "chart": {
                    "x_axis": [row["x"] for row in xy_data],
                    "series": [
                        {"name": "Safurisk", "data": [row["safurisk_y"] for row in xy_data]},
                        {"name": "RiskHub", "data": [row["riskhub_y"] for row in xy_data]},
                        {"name": "Abs Diff", "data": [row["abs_diff"] for row in xy_data]},
                        {"name": "Threshold", "data": [float(condition_threshold) for _ in xy_data]},
                    ],
                },
                "xy_data": xy_data,
            }
        )

    return {
        "report_version": "time_decay_curve_v1",
        "threshold": threshold,
        "window": _report_window({}, window),
        "targets": target_reports,
    }


def _report_window(search_window: dict[str, Any], rule_window: dict[str, Any]) -> dict[str, Any]:
    min_time = int(search_window.get("min") or search_window.get("min_time_inclusive") or rule_window.get("min_time_inclusive", -30))
    if "max_exclusive" in search_window or "max_time_exclusive" in search_window or "max_time_exclusive" in rule_window:
        return {
            "min": min_time,
            "max": int(search_window.get("max") or search_window.get("max_time_exclusive") or rule_window.get("max_time_exclusive", 480)),
            "max_exclusive": True,
        }
    return {
        "min": min_time,
        "max": int(search_window.get("max") or search_window.get("max_time_inclusive") or rule_window.get("max_time_inclusive", 480)),
        "max_exclusive": False,
    }


def _artifacts_from_targets(targets: list[dict[str, Any]]) -> list[dict[str, str]]:
    artifacts: list[dict[str, str]] = []
    for target in targets:
        for key, value in target.items():
            if not key.endswith("_artifact") or not value:
                continue
            artifact_type = key.replace("_artifact", "")
            type_aliases = {
                "left": "left_dataset",
                "right": "right_dataset",
                "safurisk": "left_safurisk",
                "riskhub": "right_riskhub",
            }
            artifacts.append(
                {
                    "target_id": str(target.get("target_id")),
                    "type": type_aliases.get(artifact_type, artifact_type),
                    "path": str(value),
                }
            )
    return artifacts
