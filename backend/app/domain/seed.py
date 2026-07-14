from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AutomationDefinition, CompareRuleDefinition, DataSourceDefinition, MetricDefinition, Monitor


TIME_DECAY_MONITOR_ID = "monitor_time_decay_balance_curve"
WALLET_BALANCE_MONITOR_ID = "monitor_wallet_balance_reconciliation"
TIME_DECAY_MONITOR_TITLE = "Time Decay平仓交易走势一致性监控"
TIME_DECAY_TARGET_LOGIN_LIMIT = 30
TIME_DECAY_TARGET_CONCURRENCY = 4


def seed_default_monitor(db: Session) -> None:
    seed_platform_catalog(db)

    existing = db.get(Monitor, TIME_DECAY_MONITOR_ID)
    if existing:
        _upgrade_existing_monitor(existing)
        db.add(existing)
    else:
        db.add(
            Monitor(
                id=TIME_DECAY_MONITOR_ID,
                name="time_decay_balance_curve_compare",
                title=TIME_DECAY_MONITOR_TITLE,
                domain="risk",
                monitor_type="time_series_compare",
                enabled=True,
                status="UNKNOWN",
                owner="risk-data-quality",
                tags=["time-decay", "safurisk", "riskhub", "multi-account"],
                schema_definition=_schema_definition(),
                compare_rule=_compare_rule(),
                alert_policy=_alert_policy(),
                targets=[],
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
        )

    wallet_monitor = db.get(Monitor, WALLET_BALANCE_MONITOR_ID)
    wallet_values = _wallet_balance_monitor_values()
    if wallet_monitor:
        for key, value in wallet_values.items():
            if key in {"created_at", "status"}:
                continue
            setattr(wallet_monitor, key, value)
        wallet_monitor.updated_at = datetime.utcnow()
        db.add(wallet_monitor)
    else:
        db.add(Monitor(**wallet_values))
    db.commit()


def _upgrade_existing_monitor(monitor: Monitor) -> None:
    monitor.title = TIME_DECAY_MONITOR_TITLE
    schema = dict(monitor.schema_definition or {})
    default_schema = _schema_definition()
    schema.setdefault("metric_id", default_schema["metric_id"])
    schema.setdefault("version", default_schema["version"])
    schema.setdefault("datasets", default_schema["datasets"])
    schema["target_resolution"] = _merge_target_resolution(
        current=schema.get("target_resolution"),
        fallback_targets=[],
    )
    monitor.schema_definition = schema
    monitor.targets = []

    compare_rule = dict(monitor.compare_rule or {})
    compare_rule.setdefault("dimensions", _compare_rule()["dimensions"])
    compare_rule.setdefault("aggregation", _compare_rule()["aggregation"])
    compare_rule["window"] = _compare_rule()["window"]
    compare_rule["thresholds"] = _compare_rule()["thresholds"]
    compare_rule["missing_policy"] = _compare_rule()["missing_policy"]
    compare_rule["alignment"] = _compare_rule()["alignment"]
    compare_rule["count_policy"] = _compare_rule()["count_policy"]
    compare_rule["anomaly_flags"] = _compare_rule()["anomaly_flags"]
    monitor.compare_rule = compare_rule

    alert_policy = dict(monitor.alert_policy or {})
    alert_policy.setdefault("routing_dimensions", _alert_policy()["routing_dimensions"])
    alert_policy.setdefault("incident_dimensions", _alert_policy()["incident_dimensions"])
    monitor.alert_policy = alert_policy

    if "multi-account" not in (monitor.tags or []):
        monitor.tags = [*(monitor.tags or []), "multi-account"]
    monitor.updated_at = datetime.utcnow()


def _schema_definition() -> dict[str, Any]:
    return {
        "version": "v1",
        "metric_id": "metric_time_decay_balance_curve",
        "target_resolution": _merge_target_resolution(
            current=None,
            fallback_targets=[],
        ),
        "datasets": {
            "left": {
                "name": "safurisk_time_decay_curve",
                "system": "safurisk",
                "record_type": "time_series",
                "extract": {
                    "x_path": "$.x_axis[*]",
                    "y_path": "$.data.average[*]",
                    "count_path": "$.data.all.length()",
                },
                "normalize": {
                    "time": ["strip_suffix:s", "int"],
                    "value": ["float"],
                },
            },
            "right": {
                "name": "riskhub_time_decay_curve",
                "system": "riskhub",
                "record_type": "time_series",
                "extract": {
                    "series_path": "$.data.series[?name==symbol]",
                    "x_path": "$.data[*].time",
                    "y_path": "$.data[*].value",
                    "count_path": "$.count",
                },
                "normalize": {
                    "time": ["int"],
                    "value": ["float"],
                },
            },
        },
    }


def _wallet_balance_monitor_values() -> dict[str, Any]:
    return {
        "id": WALLET_BALANCE_MONITOR_ID,
        "name": "wallet_balance_reconciliation_compare",
        "title": "币种余额对账一致性监控",
        "domain": "finance",
        "monitor_type": "keyed_balance_reconciliation",
        "enabled": True,
        "status": "UNKNOWN",
        "owner": "risk-data-quality",
        "tags": ["wallet", "balance", "reconciliation", "multi-account"],
        "schema_definition": _wallet_balance_schema_definition(),
        "compare_rule": _wallet_compare_rule(),
        "alert_policy": _wallet_alert_policy(),
        "targets": _wallet_targets(),
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }


def _wallet_balance_schema_definition() -> dict[str, Any]:
    return {
        "version": "v1",
        "metric_id": "metric_wallet_balance_reconciliation",
        "target_resolution": {
            "version": "v1",
            "strategy": "source_order",
            "target_key": ["account_id", "wallet_type", "business_time"],
            "defaults": {
                "wallet_type": "spot",
                "business_time": "2026-06-26T00:00:00Z",
                "currency": "multi",
                "account_group": "default",
                "priority": "normal",
                "dimensions": {
                    "business_domain": "finance",
                    "monitor_scene": "wallet_balance_reconciliation",
                },
            },
            "sources": [
                {
                    "id": "manual_static_wallet_accounts",
                    "type": "static",
                    "enabled": True,
                    "description": "当前阶段用静态账户样本跑通第二类指标。后续可替换为账户接口或账户注册表查询。",
                    "targets": _wallet_targets(),
                },
                {
                    "id": "account_registry_api_future",
                    "type": "http",
                    "enabled": False,
                    "description": "预留：从账户服务拉取需要做余额对账的账户、钱包和币种集合。",
                    "request_template": {
                        "method": "GET",
                        "url": "{{ account_service_base_url }}/data-consistency/wallet-targets",
                        "params": {"enabled": True, "metric": "wallet_balance_reconciliation"},
                    },
                    "mapping": {
                        "account_id": "$.account_id",
                        "wallet_type": "$.wallet_type",
                        "currencies": "$.currencies",
                        "account_group": "$.account_group",
                        "priority": "$.priority",
                    },
                },
                {
                    "id": "account_registry_db_future",
                    "type": "sql",
                    "enabled": False,
                    "description": "预留：从业务库或数据仓库查询对账账户。",
                    "connection_ref": "account_registry_readonly",
                    "query_template": (
                        "select account_id, wallet_type, currencies, account_group, priority "
                        "from monitor_account_registry "
                        "where metric = :metric and enabled = true"
                    ),
                    "params": {"metric": "wallet_balance_reconciliation"},
                },
            ],
            "dimension_model": {
                "required": ["account_id", "wallet_type", "business_time"],
                "optional": ["currency", "account_group", "account_source", "priority", "region", "business_unit"],
                "rollups": ["status", "account_group", "currency", "wallet_type", "priority", "account_source"],
            },
        },
        "datasets": {
            "left": {
                "name": "wallet_primary_balance_snapshot",
                "source_id": "ds_wallet_balance_primary",
                "record_type": "balance_snapshot",
                "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
                "value_fields": ["available", "frozen", "total"],
            },
            "right": {
                "name": "wallet_secondary_balance_snapshot",
                "source_id": "ds_wallet_balance_secondary",
                "record_type": "balance_snapshot",
                "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
                "value_fields": ["available", "frozen", "total"],
            },
        },
    }


def _wallet_compare_rule() -> dict[str, Any]:
    return {
        "version": "v1",
        "type": "keyed_balance_reconciliation",
        "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
        "value_fields": ["available", "frozen", "total"],
        "thresholds": {
            "abs_diff_normal_lte": 0.01,
            "relative_diff_normal_lte": 0.0001,
        },
        "missing_policy": {"missing_row_status": "FAIL"},
        "aggregation": ["currency", "wallet_type", "account_group", "priority"],
    }


def _wallet_alert_policy() -> dict[str, Any]:
    return {
        "version": "v1",
        "severity_rules": [
            {"severity": "P1", "when": ["run_error", "connector_error"]},
            {"severity": "P2", "when": ["missing_row", "field_diff_exceeds_threshold"]},
            {"severity": "P3", "when": ["late_data", "single_side_extra_row"]},
        ],
        "routing_dimensions": ["account_group", "priority", "currency", "wallet_type"],
        "incident_dimensions": ["monitor_id", "target_id", "account_id", "wallet_type", "severity"],
        "dedup": {"keys": ["monitor_id", "target_id", "severity"], "window_minutes": 60},
        "channels": ["local_incident_center"],
    }


def _wallet_targets() -> list[dict[str, Any]]:
    return [
        {
            "target_id": "wallet_10001_spot",
            "account_id": "10001",
            "wallet_type": "spot",
            "currency": "multi",
            "currencies": ["USDT", "GBP", "EUR"],
            "business_time": "2026-06-26T00:00:00Z",
            "account_group": "pilot",
            "priority": "normal",
            "base_balance": 1200,
            "drifts": {"USDT": 0.000002},
            "dimensions": {"region": "AU", "business_unit": "retail"},
        },
        {
            "target_id": "wallet_10002_spot",
            "account_id": "10002",
            "wallet_type": "spot",
            "currency": "multi",
            "currencies": ["USDT", "BTC", "AUD"],
            "business_time": "2026-06-26T00:00:00Z",
            "account_group": "vip",
            "priority": "high",
            "base_balance": 5400,
            "drifts": {"USDT": 12.5},
            "dimensions": {"region": "AU", "business_unit": "vip"},
        },
        {
            "target_id": "wallet_10003_margin",
            "account_id": "10003",
            "wallet_type": "margin",
            "currency": "multi",
            "currencies": ["USDT", "EUR", "JPY"],
            "business_time": "2026-06-26T00:00:00Z",
            "account_group": "pilot",
            "priority": "normal",
            "base_balance": 860,
            "missing_in_right": ["EUR"],
            "extra_right_currencies": ["CAD"],
            "dimensions": {"region": "AU", "business_unit": "retail"},
        },
    ]


def seed_platform_catalog(db: Session) -> None:
    for source in _data_sources():
        _upsert(db, DataSourceDefinition, source)
    for rule in _compare_rules():
        _upsert(db, CompareRuleDefinition, rule)
    for metric in _metric_definitions():
        _upsert(db, MetricDefinition, metric)
    for automation in _automation_definitions():
        _upsert(db, AutomationDefinition, automation)
    db.commit()


def _upsert(db: Session, model: type, values: dict[str, Any]) -> None:
    existing = db.get(model, values["id"])
    if existing:
        for key, value in values.items():
            if key == "created_at":
                continue
            setattr(existing, key, value)
        existing.updated_at = datetime.utcnow()
        db.add(existing)
        return
    db.add(model(**values))


def _data_sources() -> list[dict[str, Any]]:
    return [
        {
            "id": "ds_safurisk_time_decay_api",
            "name": "Safurisk Time Decay API",
            "system": "safurisk",
            "source_type": "http_api",
            "environment": "prod",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "credential_ref": ".auth/safurisk-prod.json",
            "endpoint": "https://safurisk.com/api/reports/client-financials/time-decay",
            "config": {
                "method": "POST",
                "auth_mode": "browser_storage_state",
                "response_shapes": ["x_axis_average", "series"],
                "supported_metrics": ["metric_time_decay_balance_curve"],
            },
            "tags": ["safurisk", "time-decay", "risk"],
        },
        {
            "id": "ds_safurisk_overview_page",
            "name": "Safurisk Watch List Login Source",
            "system": "safurisk",
            "source_type": "page_backed_watchlist_api",
            "environment": "prod",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "credential_ref": ".auth/safurisk-prod.json",
            "endpoint": "https://safurisk.com/watch-list",
            "config": {
                "auth_mode": "browser_storage_state",
                "discovery_path": "/api/watchlist/page",
                "export_fallback_path": "/api/watchlist/export",
                "target_mapping": {
                    "login": "login",
                    "safurisk_mt": ["mt", "mtServer", "source"],
                    "riskhub_server_id": "server_mapping.safurisk_mt",
                    "symbol": ["symbol", "coreSym"],
                    "order_by": "watch-list page order",
                },
                "server_mapping": {"41": 1, "43": 3, "45": 7, "51": 2, "53": 4, "55": 6},
                "initial_limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                "supported_metrics": ["metric_time_decay_balance_curve"],
            },
            "tags": ["safurisk", "watch-list", "target-source"],
        },
        {
            "id": "ds_safurisk_client_financials_page",
            "name": "Safurisk Client Financials Login Source",
            "system": "safurisk",
            "source_type": "page_backed_http_api",
            "environment": "prod",
            "status": "DESIGNED",
            "owner": "risk-data-quality",
            "credential_ref": ".auth/safurisk-prod.json",
            "endpoint": "https://safurisk.com/dashboard/client-financials",
            "config": {
                "auth_mode": "browser_storage_state",
                "discovery_path_pattern": "/api/reports/client-financials",
                "target_mapping": {
                    "login": ["login", "account_login", "mt_login"],
                    "safurisk_mt": ["mt", "server", "server_id"],
                    "riskhub_server_id": "server_mapping.safurisk_mt",
                    "symbol": "default_symbol",
                },
                "default_symbol": "GBPUSD",
                "server_mapping": {"53": 4},
                "initial_limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                "supported_metrics": ["metric_time_decay_balance_curve"],
            },
            "tags": ["safurisk", "client-financials", "target-source"],
        },
        {
            "id": "ds_riskhub_time_decay_api",
            "name": "RiskHub Time Decay API",
            "system": "riskhub",
            "source_type": "http_api",
            "environment": "prod",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "credential_ref": ".auth/riskhub.json",
            "endpoint": "https://api-mh.sigmarisk.com.au/api/v1/time-decay/chart",
            "config": {
                "method": "GET",
                "auth_mode": "browser_storage_state",
                "response_shapes": ["series", "x_axis_average"],
                "supported_metrics": ["metric_time_decay_balance_curve"],
            },
            "tags": ["riskhub", "time-decay", "risk"],
        },
        {
            "id": "ds_wallet_balance_primary",
            "name": "Wallet Balance Primary Ledger",
            "system": "ledger_primary",
            "source_type": "static_dataset",
            "environment": "local",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "credential_ref": "credential_ref:wallet_primary_readonly",
            "endpoint": "embedded://demo/wallet-primary-balance",
            "config": {
                "record_type": "balance_snapshot",
                "execution_mode": "embedded_sample",
                "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
                "supported_metrics": ["metric_wallet_balance_reconciliation"],
                "future_connector_types": ["sql", "http_api"],
            },
            "tags": ["wallet", "balance", "template"],
        },
        {
            "id": "ds_wallet_balance_secondary",
            "name": "Wallet Balance Secondary Ledger",
            "system": "ledger_secondary",
            "source_type": "static_dataset",
            "environment": "local",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "credential_ref": "credential_ref:wallet_secondary_readonly",
            "endpoint": "embedded://demo/wallet-secondary-balance",
            "config": {
                "record_type": "balance_snapshot",
                "execution_mode": "embedded_sample",
                "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
                "supported_metrics": ["metric_wallet_balance_reconciliation"],
                "future_connector_types": ["sql", "http_api"],
            },
            "tags": ["wallet", "balance", "template"],
        },
        {
            "id": "ds_account_equity_snapshot",
            "name": "Account Equity Snapshot",
            "system": "account_risk_snapshot",
            "source_type": "sql_or_api",
            "environment": "template",
            "status": "DESIGNED",
            "owner": "risk-data-quality",
            "credential_ref": "credential_ref:account_snapshot_readonly",
            "endpoint": "to_be_configured",
            "config": {
                "record_type": "table_snapshot",
                "primary_key": ["login", "server", "business_date"],
                "supported_metrics": ["metric_account_equity_snapshot"],
            },
            "tags": ["account", "equity", "snapshot", "template"],
        },
        {
            "id": "ds_trade_fill_aggregation",
            "name": "Trade Fill Aggregation",
            "system": "trade_report",
            "source_type": "sql_or_api",
            "environment": "template",
            "status": "DESIGNED",
            "owner": "risk-data-quality",
            "credential_ref": "credential_ref:trade_report_readonly",
            "endpoint": "to_be_configured",
            "config": {
                "record_type": "aggregate_metric",
                "primary_key": ["login", "symbol", "business_date"],
                "supported_metrics": ["metric_trade_fill_aggregation"],
            },
            "tags": ["trade", "aggregation", "template"],
        },
    ]


def _compare_rules() -> list[dict[str, Any]]:
    return [
        {
            "id": "rule_time_series_abs_diff",
            "name": "时间序列同刻绝对偏差",
            "rule_type": "time_series_aligned",
            "description": "按同一时间点对齐两边曲线，使用绝对偏差阈值、缺失点和极值规则判定。",
            "config": _compare_rule(),
            "severity_policy": _alert_policy(),
            "tags": ["time-series", "abs-diff", "time-decay"],
        },
        {
            "id": "rule_balance_reconciliation_tolerance",
            "name": "币种余额容忍度对账",
            "rule_type": "keyed_balance_reconciliation",
            "description": "按账户、币种、钱包类型和业务时间对账，支持绝对容忍度和相对容忍度。",
            "config": {
                "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
                "value_fields": ["available", "frozen", "total"],
                "thresholds": {
                    "abs_diff_normal_lte": 0.01,
                    "relative_diff_normal_lte": 0.0001,
                },
                "missing_policy": {"missing_row_status": "FAIL"},
                "aggregation": ["currency", "wallet_type", "account_group"],
            },
            "severity_policy": {
                "P1": ["missing_currency", "large_total_diff"],
                "P2": ["row_diff_exceeds_threshold"],
                "P3": ["late_data", "single_side_extra_row"],
            },
            "tags": ["balance", "wallet", "reconciliation"],
        },
        {
            "id": "rule_primary_key_table_compare",
            "name": "主键表字段一致性",
            "rule_type": "primary_key_table_compare",
            "description": "按主键对齐两边表记录，比较字段值、缺失行和额外行。",
            "config": {
                "primary_key": ["business_key"],
                "compare_fields": [],
                "null_equal": True,
                "missing_policy": {"missing_row_status": "FAIL"},
            },
            "severity_policy": {"P2": ["field_diff"], "P3": ["extra_row"]},
            "tags": ["table", "field-compare"],
        },
        {
            "id": "rule_aggregate_metric_compare",
            "name": "聚合指标一致性",
            "rule_type": "aggregate_metric_compare",
            "description": "比较 count、sum、avg、max、min 等聚合指标，可按维度 rollup。",
            "config": {
                "group_by": [],
                "metrics": ["count", "sum"],
                "thresholds": {"abs_diff_normal_lte": 0.01},
            },
            "severity_policy": {"P2": ["aggregate_diff"], "P3": ["group_missing"]},
            "tags": ["aggregate", "report"],
        },
    ]


def _metric_definitions() -> list[dict[str, Any]]:
    return [
        {
            "id": "metric_time_decay_balance_curve",
            "name": "time_decay_balance_curve",
            "title": "平仓资金余额走势图一致性",
            "domain": "risk",
            "metric_type": "time_series",
            "unit": "balance",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "description": "比较 Safurisk 与 RiskHub 在用户平仓窗口内的资金余额曲线。",
            "dimensions": ["login", "symbol", "safurisk_mt", "riskhub_server_id", "account_group", "account_source"],
            "datasets": [
                {"side": "left", "source_id": "ds_safurisk_time_decay_api", "record_type": "time_series"},
                {"side": "right", "source_id": "ds_riskhub_time_decay_api", "record_type": "time_series"},
            ],
            "compare_rule_ids": ["rule_time_series_abs_diff"],
            "monitor_ids": [TIME_DECAY_MONITOR_ID],
            "report_config": {
                "default_view": "curve_with_diff",
                "sections": ["summary", "target_matrix", "curve", "findings", "artifacts"],
            },
            "tags": ["active", "time-decay", "curve"],
        },
        {
            "id": "metric_wallet_balance_reconciliation",
            "name": "wallet_balance_reconciliation",
            "title": "币种余额对账一致性",
            "domain": "finance",
            "metric_type": "keyed_balance_reconciliation",
            "unit": "currency_amount",
            "status": "ACTIVE",
            "owner": "risk-data-quality",
            "description": "按账户、币种、钱包类型和业务时间对齐两套账本余额，监控余额差异、缺失币种和单边账户。",
            "dimensions": ["account_id", "currency", "wallet_type", "business_time", "account_group", "source_system"],
            "datasets": [
                {"side": "left", "source_id": "ds_wallet_balance_primary", "record_type": "balance_snapshot"},
                {"side": "right", "source_id": "ds_wallet_balance_secondary", "record_type": "balance_snapshot"},
            ],
            "compare_rule_ids": ["rule_balance_reconciliation_tolerance"],
            "monitor_ids": [WALLET_BALANCE_MONITOR_ID],
            "report_config": {
                "default_view": "balance_breakdown",
                "sections": ["summary", "currency_matrix", "top_diff", "missing_rows", "trend"],
            },
            "tags": ["active", "wallet", "balance"],
        },
        {
            "id": "metric_account_equity_snapshot",
            "name": "account_equity_snapshot",
            "title": "账户权益快照一致性",
            "domain": "account",
            "metric_type": "primary_key_table_compare",
            "unit": "money",
            "status": "DESIGNED",
            "owner": "risk-data-quality",
            "description": "按 login、server、business_date 对齐账户权益快照，比较 equity、balance、margin 等字段。",
            "dimensions": ["login", "server", "business_date", "account_group"],
            "datasets": [
                {"side": "left", "source_id": "ds_account_equity_snapshot", "record_type": "table_snapshot"},
                {"side": "right", "source_id": "ds_wallet_balance_secondary", "record_type": "table_snapshot"},
            ],
            "compare_rule_ids": ["rule_primary_key_table_compare"],
            "monitor_ids": [],
            "report_config": {
                "default_view": "field_diff_table",
                "sections": ["summary", "field_diff", "missing_accounts", "server_rollup"],
            },
            "tags": ["designed", "account", "snapshot"],
        },
        {
            "id": "metric_trade_fill_aggregation",
            "name": "trade_fill_aggregation",
            "title": "订单成交聚合一致性",
            "domain": "trade",
            "metric_type": "aggregate_metric_compare",
            "unit": "trade_count_amount",
            "status": "DESIGNED",
            "owner": "risk-data-quality",
            "description": "按账户、产品和业务日比较成交数量、成交金额、手续费等聚合指标。",
            "dimensions": ["login", "symbol", "business_date", "server"],
            "datasets": [
                {"side": "left", "source_id": "ds_trade_fill_aggregation", "record_type": "aggregate_metric"},
                {"side": "right", "source_id": "ds_account_equity_snapshot", "record_type": "aggregate_metric"},
            ],
            "compare_rule_ids": ["rule_aggregate_metric_compare"],
            "monitor_ids": [],
            "report_config": {
                "default_view": "aggregate_rollup",
                "sections": ["summary", "group_diff", "top_symbol", "daily_trend"],
            },
            "tags": ["designed", "trade", "aggregate"],
        },
    ]


def _automation_definitions() -> list[dict[str, Any]]:
    return [
        {
            "id": "automation_run_error_p1",
            "name": "运行错误 P1 处理",
            "description": "任意 monitor run 进入 ERROR 时，创建或更新 P1 incident，并生成证据报表。",
            "enabled": True,
            "trigger_type": "run_completed",
            "priority": 10,
            "conditions": {
                "operator": "ALL",
                "conditions": [
                    {"field": "run.status", "op": "eq", "value": "ERROR"},
                ],
            },
            "actions": [
                {"type": "set_severity", "value": "P1"},
                {
                    "type": "create_incident",
                    "title": "{{ monitor.title }} ERROR",
                    "message": "{{ metric.title }} run={{ run.id }} 运行失败，需要先检查认证、接口、连接器或解析配置。",
                    "dedup_keys": ["automation_id", "monitor_id", "run.status", "severity"],
                },
                {"type": "notify", "channel": "local_incident_center", "template": "run_error_p1"},
                {"type": "generate_report", "report_type": "run_summary"},
            ],
            "tags": ["p1", "run-error", "default"],
        },
        {
            "id": "automation_wallet_high_priority_fail",
            "name": "高优先级余额对账失败",
            "description": "余额对账 run FAIL 且存在 high priority 异常 target 时，创建 P2 incident。",
            "enabled": True,
            "trigger_type": "run_completed",
            "priority": 20,
            "conditions": {
                "operator": "ALL",
                "conditions": [
                    {"field": "metric_id", "op": "eq", "value": "metric_wallet_balance_reconciliation"},
                    {"field": "run.status", "op": "eq", "value": "FAIL"},
                    {"field": "targets.high_priority_failing", "op": "gt", "value": 0},
                ],
            },
            "actions": [
                {"type": "set_severity", "value": "P2"},
                {
                    "type": "create_incident",
                    "title": "{{ metric.title }} high priority target FAIL",
                    "message": "高优先级账户余额对账失败，failing={{ targets.failing }}，max_abs_diff={{ run.max_abs_diff }}。",
                    "dedup_keys": ["automation_id", "monitor_id", "severity"],
                },
                {"type": "notify", "channel": "local_incident_center", "template": "wallet_balance_p2"},
                {"type": "generate_report", "report_type": "run_summary"},
            ],
            "tags": ["p2", "wallet", "condition-action"],
        },
        {
            "id": "automation_any_fail_create_incident",
            "name": "普通一致性失败处理",
            "description": "任意 monitor run FAIL 时创建 P2 incident，作为通用兜底自动化。",
            "enabled": True,
            "trigger_type": "run_completed",
            "priority": 90,
            "conditions": {
                "operator": "ALL",
                "conditions": [
                    {"field": "run.status", "op": "eq", "value": "FAIL"},
                ],
            },
            "actions": [
                {"type": "set_severity", "value": "P2"},
                {
                    "type": "create_incident",
                    "title": "{{ monitor.title }} FAIL",
                    "message": "{{ metric.title }} run={{ run.id }} 发现一致性失败，failing={{ targets.failing }}，max_abs_diff={{ run.max_abs_diff }}。",
                    "dedup_keys": ["automation_id", "monitor_id", "severity"],
                },
                {"type": "notify", "channel": "local_incident_center", "template": "generic_fail_p2"},
            ],
            "tags": ["p2", "default", "fallback"],
        },
    ]


def _merge_target_resolution(
    current: dict[str, Any] | None,
    fallback_targets: list[dict[str, Any]],
) -> dict[str, Any]:
    targets = deepcopy(fallback_targets or [])
    return {
        "version": "v1",
        "strategy": (current or {}).get("strategy", "source_order"),
        "target_concurrency": TIME_DECAY_TARGET_CONCURRENCY,
        "target_key": ["login", "safurisk_mt", "riskhub_server_id", "symbol"],
        "defaults": {
            "start_date": None,
            "end_date": None,
            "date_range": {
                "mode": "previous_days_ending_yesterday",
                "days": 6,
                "end_offset_days": 2,
            },
            "symbol": "GBPUSD",
            "position": "close",
            "account_group": "default",
            "priority": "normal",
            "safurisk": {
                "analysis_type": 0,
                "direction": 0,
                "order_type": 2,
                "position": "close",
                "validate_symbols": True,
            },
            "riskhub": {
                "mode": "DPM",
                "action": 0,
                "cmd": "0,1",
                "position": "close",
                "time_decay_min": -30,
                "time_decay_max": 480,
            },
            "dimensions": {
                "business_domain": "risk",
                "monitor_scene": "time_decay_balance_curve",
            },
        },
        "sources": [
            {
                "id": "safurisk_watchlist_top_n",
                "type": "safurisk_overview_api",
                "enabled": True,
                "description": "从 Safurisk Watch List 实时读取 login 列表数据，按页面列表顺序去重取指定数量的 login。",
                "data_source_id": "ds_safurisk_overview_page",
                "page_url": "https://safurisk.com/watch-list",
                "endpoint_discovery": {
                    "known_path_pattern": "/api/watchlist/page",
                    "export_fallback_path": "/api/watchlist/export",
                    "method": "http_watchlist_with_export_fallback",
                    "auth_state_ref": ".auth/safurisk-prod.json",
                    "status": "requires_valid_auth_or_refresh_token",
                },
                "resolver_mode": "live_watchlist_page_order",
                "endpoint_path": "/api/watchlist/page",
                "export_endpoint_path": "/api/watchlist/export",
                "preserve_order": True,
                "request_params": {"page": 1, "isArchived": 0},
                "page_size_param": "size",
                "source_param": "source",
                "source_request_values": {"MT4Live": 41, "MT5Live": 51},
                "target_limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                "target_selection": {
                    "order_by": "watch-list page order",
                    "limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                    "dedupe_by": ["login"],
                },
                "safurisk_mt": 53,
                "riskhub_server_mapping": {"41": 1, "43": 3, "45": 7, "51": 2, "53": 4, "55": 6},
                "riskhub_server_lookup_enabled": True,
                "default_symbol": "GBPUSD",
                "account_group": "watchlist_top_n",
                "priority": "normal",
            },
            {
                "id": "safurisk_client_financials_top_n",
                "type": "safurisk_client_financials_api",
                "enabled": True,
                "description": "通过 Playwright 操作 Safurisk Client Financials 页面导出表格，读取 login/source 维度数据，按导出列表顺序取指定数量。",
                "data_source_id": "ds_safurisk_client_financials_page",
                "page_url": "https://safurisk.com/dashboard/client-financials",
                "resolver_mode": "playwright_client_financials_export_login_source",
                "target_limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                "target_selection": {
                    "order_by": "client-financials export order",
                    "limit": TIME_DECAY_TARGET_LOGIN_LIMIT,
                    "dedupe_by": ["login", "source"],
                },
                "riskhub_server_mapping": {"41": 1, "43": 3, "45": 7, "51": 2, "53": 4, "55": 6},
                "riskhub_server_lookup_enabled": True,
                "default_symbol": "GBPUSD",
                "account_group": "client_financials_top_n",
                "priority": "normal",
            },
            {
                "id": "manual_static_accounts",
                "type": "static",
                "enabled": False,
                "description": "降级兜底：手工维护账户列表。Overview source 异常时可临时启用。",
                "targets": targets,
            },
            {
                "id": "account_api_future",
                "type": "http",
                "enabled": False,
                "description": "预留：从账户服务接口拉取待监控账户。",
                "request_template": {
                    "method": "GET",
                    "url": "{{ account_service_base_url }}/risk-monitor/accounts",
                    "params": {
                        "scene": "time_decay_balance_curve",
                        "enabled": True,
                    },
                },
                "mapping": {
                    "login": "$.login",
                    "safurisk_mt": "$.safurisk_mt",
                    "riskhub_server_id": "$.riskhub_server_id",
                    "symbol": "$.symbol",
                    "account_group": "$.group",
                    "priority": "$.priority",
                },
            },
            {
                "id": "account_db_future",
                "type": "sql",
                "enabled": False,
                "description": "预留：从业务库或数据仓库查询待监控账户。",
                "connection_ref": "account_registry_readonly",
                "query_template": (
                    "select login, safurisk_mt, riskhub_server_id, symbol, account_group, priority "
                    "from monitor_account_registry "
                    "where scene = :scene and enabled = true"
                ),
                "params": {
                    "scene": "time_decay_balance_curve",
                },
            },
        ],
        "dimension_model": {
            "required": ["login", "symbol", "safurisk_mt", "riskhub_server_id"],
            "optional": [
                "account_group",
                "account_source",
                "priority",
                "region",
                "platform",
                "source_rank",
                "target_source_mode",
            ],
            "rollups": [
                "status",
                "symbol",
                "safurisk_mt",
                "riskhub_server_id",
                "account_group",
                "account_source",
                "priority",
                "target_source_mode",
            ],
        },
    }

def _compare_rule() -> dict[str, Any]:
    return {
        "version": "v1",
        "type": "time_series_aligned",
        "window": {"min_time_inclusive": -30, "max_time_exclusive": 480},
        "thresholds": {"abs_diff_normal_lte": 40.0},
        "missing_policy": {
            "missing_point_status": "WARN",
            "fail_on_no_common_points": True,
            "interpolation": "disabled",
        },
        "alignment": {
            "mode": "same_time_only",
            "time_key": "seconds_after_close",
            "missing_points": "record_but_do_not_calculate_diff",
        },
        "count_policy": {
            "status": "report_only",
            "reason": "chart consistency is judged by same-time curve deviation; trade-count differences are evidence only",
        },
        "anomaly_flags": {
            "baseline_time": 0,
            "baseline_expected_value": 0,
            "extreme_abs_value_gte": 1000,
            "consecutive_abnormal_min_points": 2,
        },
        "dimensions": {
            "target_level": ["login", "symbol", "safurisk_mt", "riskhub_server_id"],
            "rollup_level": ["account_group", "account_source", "priority"],
        },
        "aggregation": {
            "status_rollup": "ERROR > FAIL > WARN > PASS",
            "metrics": [
                "target_count",
                "pass_targets",
                "warn_targets",
                "fail_targets",
                "error_targets",
                "max_abs_diff",
                "missing_points",
                "abnormal_points",
            ],
        },
    }


def _alert_policy() -> dict[str, Any]:
    return {
        "version": "v1",
        "severity_rules": [
            {"severity": "P1", "when": ["auth_error", "run_error"]},
            {"severity": "P2", "when": ["abnormal_points_gte_1", "consecutive_abnormal"]},
            {"severity": "P3", "when": ["missing_points_gte_1", "count_mismatch", "isolated_spike"]},
        ],
        "routing_dimensions": ["account_group", "priority", "symbol"],
        "incident_dimensions": ["monitor_id", "target_id", "login", "symbol", "severity"],
        "dedup": {
            "keys": ["monitor_id", "target_id", "severity"],
            "window_minutes": 60,
        },
        "channels": ["local_incident_center"],
    }
