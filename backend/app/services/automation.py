from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.db.models import AutomationDefinition, AutomationExecution, MetricDefinition, Monitor, MonitorRun, new_id
from app.services.incidents import upsert_incident
from app.services.reports import create_report_snapshot_for_run


def run_automations_for_run(db: Session, run: MonitorRun, monitor: Monitor) -> list[AutomationExecution]:
    automations = (
        db.query(AutomationDefinition)
        .filter(AutomationDefinition.enabled == True)  # noqa: E712
        .order_by(AutomationDefinition.priority, AutomationDefinition.created_at)
        .all()
    )
    executions: list[AutomationExecution] = []
    for automation in automations:
        if automation.trigger_type not in {"run_completed", "run_finished"}:
            continue
        executions.append(execute_automation(db, automation, run, monitor))
    return executions


def preview_automation(
    db: Session,
    automation: AutomationDefinition,
    run: MonitorRun | None = None,
    monitor: Monitor | None = None,
    context_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context = context_override or {}
    if run and monitor:
        context = build_context(db, run, monitor)
    matched = evaluate_condition_group(automation.conditions or {}, context)
    planned_actions = plan_actions(automation.actions or [], context) if matched else []
    return {
        "automation_id": automation.id,
        "matched": matched,
        "trigger_type": automation.trigger_type,
        "conditions": automation.conditions,
        "planned_actions": planned_actions,
        "context": context,
    }


def execute_automation(
    db: Session,
    automation: AutomationDefinition,
    run: MonitorRun,
    monitor: Monitor,
) -> AutomationExecution:
    context = build_context(db, run, monitor)
    matched = evaluate_condition_group(automation.conditions or {}, context)
    action_results: list[dict[str, Any]] = []
    status = "SKIPPED"

    if matched:
        status = "COMPLETED"
        action_results = execute_actions(db, automation, run, monitor, context)

    execution = AutomationExecution(
        id=new_id("automation_exec"),
        automation_id=automation.id,
        monitor_id=monitor.id,
        run_id=run.id,
        status=status,
        matched=matched,
        summary={
            "automation_name": automation.name,
            "trigger_type": automation.trigger_type,
            "matched": matched,
            "actions": action_results,
        },
        created_at=datetime.utcnow(),
    )
    db.add(execution)
    db.commit()
    db.refresh(execution)
    return execution


def build_context(db: Session, run: MonitorRun, monitor: Monitor) -> dict[str, Any]:
    metric_id = str((monitor.schema_definition or {}).get("metric_id") or "")
    metric = db.get(MetricDefinition, metric_id) if metric_id else None
    target_summaries = (run.summary or {}).get("targets") or []
    high_priority_targets = [
        target for target in target_summaries if _target_dimension(target, "priority") == "high"
    ]
    failing_targets = [
        target for target in target_summaries if str(target.get("status")) in {"FAIL", "ERROR"}
    ]
    return {
        "metric_id": metric_id,
        "metric": {
            "id": metric.id if metric else metric_id,
            "title": metric.title if metric else None,
            "domain": metric.domain if metric else monitor.domain,
            "metric_type": metric.metric_type if metric else monitor.monitor_type,
            "owner": metric.owner if metric else monitor.owner,
        },
        "monitor_id": monitor.id,
        "monitor": {
            "id": monitor.id,
            "title": monitor.title,
            "domain": monitor.domain,
            "monitor_type": monitor.monitor_type,
            "owner": monitor.owner,
            "status": monitor.status,
        },
        "run": {
            "id": run.id,
            "status": run.status,
            "trigger": run.trigger,
            "total_targets": run.total_targets,
            "pass_targets": run.pass_targets,
            "warn_targets": run.warn_targets,
            "fail_targets": run.fail_targets,
            "error_targets": run.error_targets,
            "max_abs_diff": run.max_abs_diff,
            "missing_points": run.missing_points,
            "abnormal_points": run.abnormal_points,
            "duration_ms": run.duration_ms,
        },
        "targets": {
            "total": len(target_summaries),
            "failing": len(failing_targets),
            "high_priority_failing": sum(
                1 for target in failing_targets if _target_dimension(target, "priority") == "high"
            ),
            "high_priority": len(high_priority_targets),
            "items": target_summaries,
        },
    }


def evaluate_condition_group(group: dict[str, Any], context: dict[str, Any]) -> bool:
    if not group:
        return True
    operator = str(group.get("operator") or "ALL").upper()
    conditions = group.get("conditions") or []
    results = [evaluate_condition(condition, context) for condition in conditions]
    if not results:
        return True
    if operator == "ANY":
        return any(results)
    return all(results)


def evaluate_condition(condition: dict[str, Any], context: dict[str, Any]) -> bool:
    if "conditions" in condition:
        return evaluate_condition_group(condition, context)
    field = str(condition.get("field") or "")
    op = str(condition.get("op") or "eq")
    expected = condition.get("value")
    actual = _get_path(context, field)

    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "in":
        return actual in (expected or [])
    if op == "not_in":
        return actual not in (expected or [])
    if op == "exists":
        return actual is not None
    if op == "contains":
        return str(expected) in str(actual or "")
    if op in {"gt", "gte", "lt", "lte"}:
        actual_number = _to_float(actual)
        expected_number = _to_float(expected)
        if actual_number is None or expected_number is None:
            return False
        if op == "gt":
            return actual_number > expected_number
        if op == "gte":
            return actual_number >= expected_number
        if op == "lt":
            return actual_number < expected_number
        return actual_number <= expected_number
    return False


def plan_actions(actions: list[dict[str, Any]] | dict[str, Any], context: dict[str, Any]) -> list[dict[str, Any]]:
    action_list = actions if isinstance(actions, list) else [actions]
    return [
        {
            "type": action.get("type"),
            "label": action.get("label") or _action_label(action),
            "payload": _render_action_payload(action, context),
        }
        for action in action_list
    ]


def execute_actions(
    db: Session,
    automation: AutomationDefinition,
    run: MonitorRun,
    monitor: Monitor,
    context: dict[str, Any],
) -> list[dict[str, Any]]:
    action_list = automation.actions if isinstance(automation.actions, list) else [automation.actions]
    results: list[dict[str, Any]] = []
    severity = _severity_from_actions(action_list) or _severity_from_run(run)

    for action in action_list:
        action_type = str(action.get("type") or "")
        if action_type == "set_severity":
            severity = str(action.get("value") or severity)
            results.append({"type": action_type, "status": "applied", "severity": severity})
        elif action_type == "create_incident":
            incident = upsert_incident(
                db,
                monitor_id=monitor.id,
                run_id=run.id,
                target_id=None,
                severity=severity,
                title=_render_template(str(action.get("title") or "{{ monitor.title }} {{ run.status }}"), context),
                message=_render_template(str(action.get("message") or _default_message(context)), context),
                dedup_key=_dedup_key(action, automation, context, severity),
                metadata={
                    "automation": automation.name,
                    "metric": context.get("metric", {}).get("title"),
                    "max_abs_diff": context.get("run", {}).get("max_abs_diff"),
                    "failing_targets": context.get("targets", {}).get("failing"),
                },
            )
            results.append({"type": action_type, "status": "applied", "incident_id": incident.id})
        elif action_type == "notify":
            results.append(
                {
                    "type": action_type,
                    "status": "planned",
                    "channel": action.get("channel", "local_incident_center"),
                    "template": action.get("template", "default"),
                }
            )
        elif action_type == "generate_report":
            report = _latest_report_for_run(db, run.id)
            if not report:
                report = create_report_snapshot_for_run(db, run, monitor)
            results.append({"type": action_type, "status": "applied", "report_id": report.id})
        elif action_type == "suppress":
            results.append({"type": action_type, "status": "planned"})
        else:
            results.append({"type": action_type or "unknown", "status": "ignored"})
    return results


def _latest_report_for_run(db: Session, run_id: str) -> Any:
    from app.db.models import ReportSnapshot

    return (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.run_id == run_id)
        .order_by(desc(ReportSnapshot.created_at))
        .first()
    )


def _get_path(context: dict[str, Any], path: str) -> Any:
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _target_dimension(target: dict[str, Any], key: str) -> str | None:
    dimensions = target.get("dimensions") or {}
    value = dimensions.get(key) or target.get(key)
    return None if value is None else str(value)


def _severity_from_actions(actions: list[dict[str, Any]]) -> str | None:
    for action in actions:
        if action.get("type") == "set_severity" and action.get("value"):
            return str(action["value"])
    return None


def _severity_from_run(run: MonitorRun) -> str:
    if run.status == "ERROR":
        return "P1"
    if run.status == "FAIL":
        return "P2"
    return "P3"


def _dedup_key(
    action: dict[str, Any],
    automation: AutomationDefinition,
    context: dict[str, Any],
    severity: str,
) -> str:
    keys = action.get("dedup_keys") or ["automation_id", "monitor_id", "run.status", "severity"]
    values: list[str] = []
    for key in keys:
        if key == "automation_id":
            values.append(automation.id)
        elif key == "severity":
            values.append(severity)
        else:
            values.append(str(_get_path(context, str(key)) or key))
    return ":".join(values)


def _render_template(template: str, context: dict[str, Any]) -> str:
    rendered = template
    replacements = {
        "{{ metric.title }}": str(context.get("metric", {}).get("title") or ""),
        "{{ monitor.title }}": str(context.get("monitor", {}).get("title") or ""),
        "{{ run.status }}": str(context.get("run", {}).get("status") or ""),
        "{{ run.id }}": str(context.get("run", {}).get("id") or ""),
        "{{ run.max_abs_diff }}": str(context.get("run", {}).get("max_abs_diff") or ""),
        "{{ targets.failing }}": str(context.get("targets", {}).get("failing") or 0),
    }
    for key, value in replacements.items():
        rendered = rendered.replace(key, value)
    return rendered


def _default_message(context: dict[str, Any]) -> str:
    run = context.get("run", {})
    targets = context.get("targets", {})
    return (
        "{{ metric.title }} run={{ run.id }} status={{ run.status }}, "
        f"targets={run.get('total_targets')}, failing={targets.get('failing')}, "
        f"max_abs_diff={run.get('max_abs_diff')}"
    )


def _action_label(action: dict[str, Any]) -> str:
    action_type = str(action.get("type") or "")
    labels = {
        "create_incident": "创建或更新 Incident",
        "set_severity": "设置严重级别",
        "notify": "发送通知",
        "generate_report": "生成报表",
        "suppress": "静默",
    }
    return labels.get(action_type, action_type or "unknown")


def _render_action_payload(action: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    payload = dict(action)
    for key in ["title", "message"]:
        if key in payload:
            payload[key] = _render_template(str(payload[key]), context)
    return payload
