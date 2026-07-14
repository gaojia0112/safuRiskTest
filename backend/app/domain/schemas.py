from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class MonitorOut(BaseModel):
    id: str
    name: str
    title: str
    domain: str
    monitor_type: str
    enabled: bool
    status: str
    owner: str
    tags: list[str] | dict[str, Any]
    schema_definition: dict[str, Any]
    compare_rule: dict[str, Any]
    alert_policy: dict[str, Any]
    targets: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MonitorUpsert(BaseModel):
    id: str
    name: str
    title: str
    domain: str = "risk"
    monitor_type: str
    enabled: bool = True
    status: str = "UNKNOWN"
    owner: str = "risk-data-quality"
    tags: list[str] | dict[str, Any] = []
    schema_definition: dict[str, Any] = {}
    compare_rule: dict[str, Any] = {}
    alert_policy: dict[str, Any] = {}
    targets: list[dict[str, Any]] = []


class DataSourceDefinitionOut(BaseModel):
    id: str
    name: str
    system: str
    source_type: str
    environment: str
    status: str
    owner: str
    credential_ref: str | None
    endpoint: str | None
    config: dict[str, Any]
    tags: list[str] | dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CompareRuleDefinitionOut(BaseModel):
    id: str
    name: str
    rule_type: str
    description: str
    config: dict[str, Any]
    severity_policy: dict[str, Any]
    tags: list[str] | dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MetricDefinitionOut(BaseModel):
    id: str
    name: str
    title: str
    domain: str
    metric_type: str
    unit: str
    status: str
    owner: str
    description: str
    dimensions: list[str] | dict[str, Any]
    datasets: list[dict[str, Any]] | dict[str, Any]
    compare_rule_ids: list[str] | dict[str, Any]
    monitor_ids: list[str] | dict[str, Any]
    report_config: dict[str, Any]
    tags: list[str] | dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ReportSnapshotOut(BaseModel):
    id: str
    metric_id: str
    monitor_id: str
    run_id: str
    title: str
    status: str
    report_type: str
    summary: dict[str, Any]
    dimensions: dict[str, Any]
    artifacts: list[dict[str, Any]] | dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class RunOut(BaseModel):
    id: str
    monitor_id: str
    status: str
    trigger: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    total_targets: int
    pass_targets: int
    warn_targets: int
    fail_targets: int
    error_targets: int
    max_abs_diff: float | None
    abnormal_points: int
    missing_points: int
    summary: dict[str, Any]
    error_message: str | None

    model_config = {"from_attributes": True}


class FindingOut(BaseModel):
    id: str
    run_id: str
    monitor_id: str
    target_id: str
    severity: str
    status: str
    finding_type: str
    title: str
    message: str
    time_value: int | None
    left_value: float | None
    right_value: float | None
    diff: float | None
    abs_diff: float | None
    flags: list[str] | dict[str, Any]
    metadata_json: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class ComparisonDetailOut(BaseModel):
    id: str
    run_id: str
    monitor_id: str
    target_id: str
    time_value: int | None
    left_value: float | None
    right_value: float | None
    diff: float | None
    abs_diff: float | None
    status: str
    severity: str
    flags: list[str] | dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class IncidentOut(BaseModel):
    id: str
    monitor_id: str
    run_id: str
    target_id: str | None
    severity: str
    status: str
    title: str
    message: str
    dedup_key: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AutomationDefinitionOut(BaseModel):
    id: str
    name: str
    description: str
    enabled: bool
    trigger_type: str
    priority: int
    conditions: dict[str, Any]
    actions: list[dict[str, Any]] | dict[str, Any]
    tags: list[str] | dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AutomationExecutionOut(BaseModel):
    id: str
    automation_id: str
    monitor_id: str
    run_id: str
    status: str
    matched: bool
    summary: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardSummary(BaseModel):
    metric_count: int = 0
    active_metric_count: int = 0
    data_source_count: int = 0
    compare_rule_count: int = 0
    report_count: int = 0
    metric_status_counts: dict[str, int] = {}
    monitors: int
    target_count: int
    pass_count: int
    warn_count: int
    fail_count: int
    error_count: int
    latest_runs: list[RunOut]
    latest_reports: list[ReportSnapshotOut] = []
    open_incidents: list[IncidentOut]
    open_incident_count: int
    max_abs_diff: float | None
    abnormal_points: int
    missing_points: int
    latest_dimension_summary: dict[str, Any]
    latest_comparable_run: RunOut | None
    comparable_dimension_summary: dict[str, Any]
    metric_health: list[dict[str, Any]] = []


class TargetInventorySummary(BaseModel):
    total_targets: int = 0
    monitor_count: int = 0
    metric_count: int = 0
    active_target_count: int = 0
    source_count: int = 0
    dimension_keys: list[str] = []
    rollups: dict[str, Any] = {}
    monitors: list[dict[str, Any]] = []
    targets: list[dict[str, Any]] = []


class RunRequest(BaseModel):
    trigger: str = "manual"
    start_date: str | None = None
    end_date: str | None = None
    position_mode: str | None = None
    manual_logins: list[str] | None = None
    overview_source: str | None = None
    target_source_page: str | None = None
    overview_symbol_category: str | None = None
    overview_symbols: list[str] | None = None
    target_limit: int | None = None
    target_offset: int | None = None


class SchemaPreviewRequest(BaseModel):
    dataset_name: str
    response_json: dict[str, Any]
    target: dict[str, Any] | None = None


class CompareRulePreviewRequest(BaseModel):
    left_records: list[dict[str, Any]] | None = None
    right_records: list[dict[str, Any]] | None = None
    left_series: list[dict[str, Any]] | None = None
    right_series: list[dict[str, Any]] | None = None
    rule_config: dict[str, Any] | None = None


class DataSourceDefinitionUpsert(BaseModel):
    id: str
    name: str
    system: str
    source_type: str
    environment: str = "prod"
    status: str = "ACTIVE"
    owner: str = "risk-data-quality"
    credential_ref: str | None = None
    endpoint: str | None = None
    config: dict[str, Any] = {}
    tags: list[str] | dict[str, Any] = []


class CompareRuleDefinitionUpsert(BaseModel):
    id: str
    name: str
    rule_type: str
    description: str = ""
    config: dict[str, Any] = {}
    severity_policy: dict[str, Any] = {}
    tags: list[str] | dict[str, Any] = []


class MetricDefinitionUpsert(BaseModel):
    id: str
    name: str
    title: str
    domain: str
    metric_type: str
    unit: str = ""
    status: str = "ACTIVE"
    owner: str = "risk-data-quality"
    description: str = ""
    dimensions: list[str] | dict[str, Any] = []
    datasets: list[dict[str, Any]] | dict[str, Any] = []
    compare_rule_ids: list[str] | dict[str, Any] = []
    monitor_ids: list[str] | dict[str, Any] = []
    report_config: dict[str, Any] = {}
    tags: list[str] | dict[str, Any] = []


class AutomationDefinitionUpsert(BaseModel):
    id: str
    name: str
    description: str = ""
    enabled: bool = True
    trigger_type: str = "run_completed"
    priority: int = 100
    conditions: dict[str, Any] = {}
    actions: list[dict[str, Any]] | dict[str, Any] = []
    tags: list[str] | dict[str, Any] = []


class AutomationPreviewRequest(BaseModel):
    run_id: str | None = None
    context: dict[str, Any] | None = None
