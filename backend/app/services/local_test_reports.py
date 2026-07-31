from __future__ import annotations

import html
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings


SAFU_ALTER_FIELD_LABELS = {
    "last_trigger_at": "LAST TRIGGER",
    "login": "LOGIN",
    "case_number": "CASE NUMBER",
    "name": "NAME",
    "source": "SOURCE",
    "first_trigger_at": "FIRST TRIGGER",
    "rule_name": "RULE NAME",
}
from app.db.models import Monitor, MonitorRun, ReportSnapshot


TIME_DECAY_MONITOR_ID = "monitor_time_decay_balance_curve"
RISKHUB_NO_EXACT_SERIES_ERROR = "riskhub response has no exact series for"
RISKHUB_NO_EXACT_SERIES_NOTICE = "执行错误：riskhub response has no exact series for"
LOCAL_REPORT_ROOT = Path("/tmp/risk-data-tests-exports") / "reports"


def write_active_traders_test_report(result: dict[str, Any]) -> dict[str, str]:
    report_dir = _local_report_dir("active-traders")
    report_dir.mkdir(parents=True, exist_ok=True)

    run_id = str(result.get("run_id") or "active_traders")
    filename = f"{_safe_filename(run_id)}.html"
    report_path = report_dir / filename
    latest_path = report_dir / "latest.html"
    latest_json_path = report_dir / "latest.json"

    html_content = _render_active_traders_html(result)
    report_path.write_text(html_content, encoding="utf-8")
    shutil.copyfile(report_path, latest_path)
    latest_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "type": "active_traders_html_report",
        "path": str(report_path),
        "latest_path": str(latest_path),
        "latest_json_path": str(latest_json_path),
        "host_path": _host_artifact_path(report_path),
        "host_latest_path": _host_artifact_path(latest_path),
        "host_latest_json_path": _host_artifact_path(latest_json_path),
    }


def write_safu_alter_test_report(result: dict[str, Any]) -> dict[str, str]:
    report_dir = _local_report_dir("safu-alter")
    report_dir.mkdir(parents=True, exist_ok=True)

    run_id = str(result.get("run_id") or "safu_alter")
    filename = f"{_safe_filename(run_id)}.html"
    report_path = report_dir / filename
    latest_path = report_dir / "latest.html"
    latest_json_path = report_dir / "latest.json"

    html_content = _render_safu_alter_html(result)
    report_path.write_text(html_content, encoding="utf-8")
    shutil.copyfile(report_path, latest_path)
    latest_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "type": "safu_alter_html_report",
        "path": str(report_path),
        "latest_path": str(latest_path),
        "latest_json_path": str(latest_json_path),
        "host_path": _host_artifact_path(report_path),
        "host_latest_path": _host_artifact_path(latest_path),
        "host_latest_json_path": _host_artifact_path(latest_json_path),
    }


def write_safu_trade_records_test_report(result: dict[str, Any]) -> dict[str, str]:
    report_dir = _local_report_dir("safu-trade-records")
    report_dir.mkdir(parents=True, exist_ok=True)

    run_id = str(result.get("run_id") or "safu_trade_records")
    filename = f"{_safe_filename(run_id)}.html"
    report_path = report_dir / filename
    latest_path = report_dir / "latest.html"
    latest_json_path = report_dir / "latest.json"

    html_content = _render_safu_trade_records_html(result)
    report_path.write_text(html_content, encoding="utf-8")
    shutil.copyfile(report_path, latest_path)
    latest_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "type": "safu_trade_records_html_report",
        "path": str(report_path),
        "latest_path": str(latest_path),
        "latest_json_path": str(latest_json_path),
        "host_path": _host_artifact_path(report_path),
        "host_latest_path": _host_artifact_path(latest_path),
        "host_latest_json_path": _host_artifact_path(latest_json_path),
    }


def write_safu_overview_test_report(result: dict[str, Any]) -> dict[str, str]:
    report_dir = _local_report_dir("safu-overview")
    report_dir.mkdir(parents=True, exist_ok=True)

    filename = _safu_overview_report_filename(result)
    report_path = report_dir / filename
    latest_path = report_dir / "latest.html"
    latest_json_path = report_dir / "latest.json"

    html_content = _render_safu_overview_html(result)
    report_path.write_text(html_content, encoding="utf-8")
    shutil.copyfile(report_path, latest_path)
    latest_json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "type": "safu_overview_html_report",
        "filename": filename,
        "path": str(report_path),
        "latest_path": str(latest_path),
        "latest_json_path": str(latest_json_path),
        "host_path": _host_artifact_path(report_path),
        "host_latest_path": _host_artifact_path(latest_path),
        "host_latest_json_path": _host_artifact_path(latest_json_path),
    }


def write_latest_test_report(run: MonitorRun, monitor: Monitor, report: ReportSnapshot | None) -> dict[str, str] | None:
    if monitor.id != TIME_DECAY_MONITOR_ID:
        return None
    if report is None:
        return None

    report_dir = _local_report_dir("time-decay")
    report_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{_safe_filename(run.id)}.html"
    report_path = report_dir / filename
    latest_path = report_dir / "latest.html"
    latest_json_path = report_dir / "latest.json"

    payload = _time_decay_payload(run, monitor, report)
    html_content = _render_time_decay_html(payload)
    report_path.write_text(html_content, encoding="utf-8")
    shutil.copyfile(report_path, latest_path)
    latest_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "type": "time_decay_html_report",
        "path": str(report_path),
        "latest_path": str(latest_path),
        "latest_json_path": str(latest_json_path),
        "host_path": _host_artifact_path(report_path),
        "host_latest_path": _host_artifact_path(latest_path),
        "host_latest_json_path": _host_artifact_path(latest_json_path),
    }


def _render_active_traders_html(payload: dict[str, Any]) -> str:
    rows = list(payload.get("rows") or [])
    failures = [row for row in rows if row.get("result") != "PASS"]
    sorted_rows = sorted(rows, key=lambda row: (0 if row.get("result") != "PASS" else 1, str(row.get("login") or "")))
    generated_at = datetime.utcnow().isoformat(timespec="seconds")

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Active Traders Report - {_escape(payload.get("run_id"))}</title>
  <style>
    body {{ margin: 0; background: #f6f8fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; }}
    .page {{ max-width: 1480px; margin: 0 auto; padding: 28px; }}
    .hero, .panel, .metric {{ background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 10px 30px rgba(15, 23, 42, .05); }}
    .hero {{ padding: 24px; display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }}
    h1, h2 {{ margin: 0; }}
    h1 {{ font-size: 28px; }}
    h2 {{ font-size: 18px; margin-bottom: 12px; }}
    .muted {{ color: #667085; font-size: 13px; }}
    .status {{ display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px; font-size: 12px; font-weight: 800; }}
    .status-PASS {{ background: #e9f8ef; color: #16794c; }}
    .status-FAIL {{ background: #ffecec; color: #b42318; }}
    .grid {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ padding: 14px; }}
    .metric span {{ display: block; color: #667085; font-size: 12px; }}
    .metric strong {{ display: block; margin-top: 7px; font-size: 22px; }}
    .panel {{ padding: 18px; margin-top: 16px; overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; min-width: 1320px; }}
    th, td {{ border-bottom: 1px solid #edf1f7; padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ color: #536074; background: #f8fafc; font-weight: 800; white-space: nowrap; }}
    td.num, th.num {{ text-align: right; }}
    .diffs {{ display: grid; gap: 6px; min-width: 300px; }}
    .diff {{ display: grid; grid-template-columns: 82px minmax(0, 1fr) minmax(0, 1fr); gap: 8px; padding: 6px 8px; border: 1px solid rgba(180, 35, 24, .18); border-radius: 6px; background: rgba(180, 35, 24, .045); }}
    .diff strong {{ color: #b42318; }}
    .diff span, .diff strong, .note {{ overflow-wrap: anywhere; }}
    .note {{ max-width: 420px; color: #667085; }}
    .footer {{ margin: 20px 0 4px; color: #667085; font-size: 12px; }}
    @media (max-width: 1100px) {{ .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .hero {{ display: block; }} }}
  </style>
</head>
<body>
  <main class="page">
    <section class="hero">
      <div>
        <div class="muted">Allure-style Local HTML Report</div>
        <h1>Active Traders Report</h1>
        <p class="muted">Run: {_escape(payload.get("run_id"))} · Generated: {_escape(generated_at)}</p>
      </div>
      <div><span class="status status-{_escape(payload.get("status"))}">{_escape(payload.get("status"))}</span></div>
    </section>

    <section class="grid">
      {_metric("Test Cases", payload.get("total_rows", 0))}
      {_metric("Passed", payload.get("pass_rows", 0))}
      {_metric("Failed", payload.get("fail_rows", 0))}
      {_metric("Groups", payload.get("group_count", 0))}
      {_metric("MT Servers", payload.get("mt_server_count", 0))}
      {_metric("Duration", f"{payload.get('duration_ms', 0)}ms")}
    </section>

    <section class="panel">
      <h2>Overview</h2>
      <p class="muted">
        Started: {_escape(payload.get("started_at"))} · Finished: {_escape(payload.get("finished_at"))} ·
        Data Source: {_escape(payload.get("data_source"))} · API: {_escape(payload.get("api_url"))}
      </p>
      <p class="muted">
        对比字段：account_id、account_name、mt_group、leverage、register、profit。字段差异会同时展示 Safu 值和 CRM 值。
      </p>
    </section>

    <section class="panel">
      <h2>Test Cases</h2>
      <table>
        <thead>
          <tr>
            <th>结果</th><th>Login</th><th>Safu Name</th><th>CRM Name</th><th>Safu Group</th><th>CRM Group</th>
            <th class="num">Safu Lev</th><th class="num">CRM Lev</th><th>Safu Register</th><th>CRM Register</th>
            <th class="num">Safu Profit</th><th class="num">CRM Profit</th><th>字段差异</th><th>说明</th>
          </tr>
        </thead>
        <tbody>
          {''.join(_active_traders_case_row(row) for row in sorted_rows)}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Failure Details</h2>
      <table>
        <thead>
          <tr><th>Login</th><th>结果</th><th>字段差异</th><th>说明</th></tr>
        </thead>
        <tbody>
          {''.join(_active_traders_failure_row(row) for row in failures) or '<tr><td colspan="4" class="muted">暂无失败明细</td></tr>'}
        </tbody>
      </table>
    </section>

    <div class="footer">Local file generated by safu自动化测试. Latest report is overwritten after every Active Traders run.</div>
  </main>
</body>
</html>"""


def _render_safu_alter_html(payload: dict[str, Any]) -> str:
    statuses = list(payload.get("statuses") or [])
    diffs = [
        {**diff, "status": status.get("status")}
        for status in statuses
        for diff in (status.get("diffs") or [])
        if isinstance(diff, dict)
    ]
    cases = [
        {**case, "status": case.get("status") or status.get("status")}
        for status in statuses
        for case in (status.get("cases") or [])
        if isinstance(case, dict)
    ]
    field_rows = [
        {**field, "status": case.get("status"), "case_id": case.get("case_id")}
        for case in cases
        for field in (case.get("fields") or [])
        if isinstance(field, dict)
    ]
    total = len(statuses)
    passed = len([item for item in statuses if item.get("result") == "PASS"])
    failed = len([item for item in statuses if item.get("result") == "FAIL"])
    pass_rate = round((passed / total) * 100) if total else 0
    generated_at = datetime.utcnow().isoformat(timespec="seconds")
    dimension_label = " + ".join(str(item) for item in (payload.get("group_by_labels") or payload.get("group_by") or [])) or "Symbol"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Safu Alter Report - {_escape(payload.get("run_id"))}</title>
  <style>
    body {{ margin: 0; background: #f6f8fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; }}
    .page {{ max-width: 1320px; margin: 0 auto; padding: 28px; }}
    .hero, .panel, .metric {{ background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 10px 30px rgba(15, 23, 42, .05); }}
    .hero {{ padding: 24px; display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }}
    h1, h2 {{ margin: 0; }}
    h1 {{ font-size: 28px; }}
    h2 {{ font-size: 18px; margin-bottom: 12px; }}
    .muted {{ color: #667085; font-size: 13px; }}
    .status {{ display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px; font-size: 12px; font-weight: 800; }}
    .status-PASS {{ background: #e9f8ef; color: #16794c; }}
    .status-FAIL {{ background: #ffecec; color: #b42318; }}
    .grid {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ padding: 14px; }}
    .metric span {{ display: block; color: #667085; font-size: 12px; }}
    .metric strong {{ display: block; margin-top: 7px; font-size: 22px; }}
    .panel {{ padding: 18px; margin-top: 16px; overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    th, td {{ border-bottom: 1px solid #edf1f7; padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ color: #536074; background: #f8fafc; font-weight: 800; white-space: nowrap; }}
    td.num, th.num {{ text-align: right; }}
    .value {{ max-width: 360px; overflow-wrap: anywhere; }}
    .footer {{ margin: 20px 0 4px; color: #667085; font-size: 12px; }}
    @media (max-width: 1100px) {{ .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .hero {{ display: block; }} }}
  </style>
</head>
<body>
  <main class="page">
    <section class="hero">
      <div>
        <div class="muted">Allure-style Local HTML Report</div>
        <h1>Safu Alter Report</h1>
        <p class="muted">Run: {_escape(payload.get("run_id"))} · Generated: {_escape(generated_at)}</p>
      </div>
      <div><span class="status status-{_escape(payload.get("status"))}">{_escape(payload.get("status"))}</span></div>
    </section>

    <section class="grid">
      {_metric("Test Cases", total)}
      {_metric("Passed", passed)}
      {_metric("Failed", failed)}
      {_metric("Pass Rate", f"{pass_rate}%")}
      {_metric("API Rows", payload.get("total_api_rows", 0))}
      {_metric("Diff Rows", payload.get("total_diff_rows", 0))}
    </section>

    <section class="panel">
      <h2>Overview</h2>
      <p class="muted">
        Started: {_escape(payload.get("started_at"))} · Finished: {_escape(payload.get("finished_at"))} ·
        Duration: {_escape(payload.get("duration_ms"))}ms · API: {_escape(payload.get("api_url"))}
      </p>
      <p class="muted">对比字段：{_escape(", ".join(_safu_alter_field_label(field) for field in (payload.get("compare_fields") or [])))}</p>
    </section>

    <section class="panel">
      <h2>Test Cases</h2>
      <table>
        <thead>
          <tr><th>Status</th><th>测试结果</th><th class="num">API Rows</th><th class="num">DB Rows</th><th class="num">Diff Rows</th><th>结论</th></tr>
        </thead>
        <tbody>
          {''.join(_safu_alter_status_row(row) for row in statuses)}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Case Details</h2>
      <table>
        <thead>
          <tr><th>Status</th><th>Case ID</th><th>测试结果</th><th class="num">Diff Rows</th><th>结论</th></tr>
        </thead>
        <tbody>
          {''.join(_safu_alter_case_row(case) for case in cases) or '<tr><td colspan="5" class="muted">暂无 case 明细</td></tr>'}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Field Compare Details</h2>
      <table>
        <thead>
          <tr><th>Status</th><th>Case ID</th><th>字段</th><th>测试结果</th><th>API</th><th>DB</th><th>说明</th></tr>
        </thead>
        <tbody>
          {''.join(_safu_alter_field_row(field) for field in field_rows) or '<tr><td colspan="7" class="muted">暂无字段对比明细，请重新执行 Safu Alter 对比。</td></tr>'}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Field Diff Details</h2>
      <table>
        <thead>
          <tr><th>Status</th><th>Case ID</th><th>字段</th><th>API</th><th>DB</th><th>说明</th></tr>
        </thead>
        <tbody>
          {''.join(_safu_alter_diff_row(diff) for diff in diffs[:300]) or '<tr><td colspan="6" class="muted">暂无字段差异</td></tr>'}
        </tbody>
      </table>
    </section>

    <div class="footer">Local file generated by safu自动化测试. This file can be sent directly to developers.</div>
  </main>
</body>
</html>"""


def _safu_alter_status_row(row: dict[str, Any]) -> str:
    result = row.get("result") or "UNKNOWN"
    conclusion = "API / DB 存在字段差异" if int(row.get("diff_count") or 0) > 0 else "通过"
    return (
        "<tr>"
        f"<td>{_escape(row.get('status'))}</td>"
        f"<td><span class=\"status status-{_escape(result)}\">{_escape(result)}</span></td>"
        f"<td class=\"num\">{_escape(row.get('api_count'))}</td>"
        f"<td class=\"num\">{_escape(row.get('db_count'))}</td>"
        f"<td class=\"num\">{_escape(row.get('diff_count'))}</td>"
        f"<td>{_escape(conclusion)}</td>"
        "</tr>"
    )


def _safu_alter_case_row(row: dict[str, Any]) -> str:
    result = row.get("result") or "UNKNOWN"
    return (
        "<tr>"
        f"<td>{_escape(row.get('status'))}</td>"
        f"<td>{_escape(row.get('case_id'))}</td>"
        f"<td><span class=\"status status-{_escape(result)}\">{_escape(result)}</span></td>"
        f"<td class=\"num\">{_escape(row.get('diff_count'))}</td>"
        f"<td>{_escape(row.get('message'))}</td>"
        "</tr>"
    )


def _safu_alter_field_row(field: dict[str, Any]) -> str:
    result = field.get("result") or "UNKNOWN"
    return (
        "<tr>"
        f"<td>{_escape(field.get('status'))}</td>"
        f"<td>{_escape(field.get('case_id'))}</td>"
        f"<td>{_escape(_safu_alter_field_label(field.get('field')))}</td>"
        f"<td><span class=\"status status-{_escape(result)}\">{_escape(result)}</span></td>"
        f"<td class=\"value\">{_escape(_jsonish(field.get('api')))}</td>"
        f"<td class=\"value\">{_escape(_jsonish(field.get('db')))}</td>"
        f"<td>{_escape(field.get('message'))}</td>"
        "</tr>"
    )


def _safu_alter_diff_row(diff: dict[str, Any]) -> str:
    return (
        "<tr>"
        f"<td>{_escape(diff.get('status'))}</td>"
        f"<td>{_escape(diff.get('case_id'))}</td>"
        f"<td>{_escape(_safu_alter_field_label(diff.get('field')))}</td>"
        f"<td class=\"value\">{_escape(_jsonish(diff.get('api')))}</td>"
        f"<td class=\"value\">{_escape(_jsonish(diff.get('db')))}</td>"
        f"<td>{_escape(diff.get('message'))}</td>"
        "</tr>"
    )


def _safu_alter_field_label(field: Any) -> str:
    value = str(field or "")
    return SAFU_ALTER_FIELD_LABELS.get(value, value)


def _render_safu_trade_records_html(payload: dict[str, Any]) -> str:
    rows = list(payload.get("rows") or [])
    failures = [row for row in rows if row.get("result") != "PASS"]
    sorted_rows = sorted(rows, key=lambda row: (0 if row.get("result") != "PASS" else 1, str(row.get("login") or "")))
    generated_at = datetime.utcnow().isoformat(timespec="seconds")
    window = payload.get("trade_window") or {}
    start = window.get("api_start_date") or window.get("close_time_from") or "-"
    end = window.get("api_end_date") or "-"
    total = len(rows)
    pass_rate = round((int(payload.get("pass_rows") or 0) / total) * 100) if total else 0
    verdict = "Safu 平仓交易记录与 MT4 / MT5 数据一致。" if payload.get("status") == "PASS" else "平仓交易记录自动化测试发现 Safu / MT 数据差异。"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>平仓交易记录测试报告 - {_escape(payload.get("run_id"))}</title>
  <style>
    :root {{ --ink: #172033; --muted: #667386; --line: #dbe4ee; --panel: #ffffff; --teal: #0f8f83; --red: #d64545; --green: #16875a; --blue: #2f6fed; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: linear-gradient(135deg, #eef4f2 0%, #f8fbfa 48%, #edf3f6 100%); color: var(--ink); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; letter-spacing: 0; }}
    .page {{ max-width: 1480px; margin: 0 auto; padding: 28px; }}
    .kicker {{ color: var(--teal); font-size: 13px; font-weight: 850; text-transform: uppercase; }}
    h1, h2, h3 {{ margin: 0; color: var(--ink); }}
    h1 {{ margin-top: 8px; font-size: 34px; line-height: 1.15; }}
    .subtitle {{ max-width: 760px; margin-top: 9px; color: var(--muted); font-size: 15px; line-height: 1.6; }}
    .status {{ display: inline-flex; align-items: center; justify-content: center; border-radius: 999px; padding: 5px 10px; font-size: 12px; font-weight: 850; white-space: nowrap; }}
    .status-PASS {{ background: #e9f8ef; color: #16794c; border: 1px solid rgba(22, 135, 90, .22); }}
    .status-FAIL {{ background: #ffecec; color: #b42318; border: 1px solid rgba(214, 69, 69, .22); }}
    .hero-card, .panel, .metric, .case-card {{ overflow: hidden; border: 1px solid rgba(188, 200, 214, .72); border-radius: 8px; background: rgba(255,255,255,.96); box-shadow: 0 8px 26px rgba(18, 44, 41, .08); }}
    .hero {{ display: flex; justify-content: space-between; gap: 18px; align-items: stretch; padding: 20px; border-bottom: 1px solid rgba(222, 229, 237, .88); background: linear-gradient(180deg, rgba(248,251,253,.96), rgba(255,255,255,.98)); }}
    .hero h2 {{ font-size: 26px; line-height: 1.15; }}
    .hero p {{ margin: 8px 0 0; color: #465368; font-weight: 700; line-height: 1.5; }}
    .verdict {{ min-width: 150px; display: grid; place-items: center; padding: 14px; border-radius: 8px; text-align: center; }}
    .verdict-PASS {{ color: #16794c; background: #e9f8ef; border: 1px solid rgba(22,135,90,.22); }}
    .verdict-FAIL {{ color: #b42318; background: #fff1f1; border: 1px solid rgba(214,69,69,.25); }}
    .verdict span {{ display: block; color: #667386; font-size: 12px; font-weight: 850; }}
    .verdict strong {{ display: block; margin: 6px 0 2px; font-size: 32px; color: #172033; }}
    .meta-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 18px; padding: 0 20px 16px; }}
    .info {{ min-width: 0; padding: 14px 0; border-top: 1px solid rgba(222, 229, 237, .88); }}
    .info span {{ display: block; color: #7a8699; font-size: 12px; font-weight: 800; }}
    .info strong {{ display: block; margin-top: 7px; overflow-wrap: anywhere; color: #172033; font-size: 14px; font-weight: 820; }}
    .summary-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ padding: 16px; }}
    .metric span {{ display: block; color: #667386; font-size: 12px; font-weight: 800; }}
    .metric strong {{ display: block; margin-top: 9px; color: #172033; font-size: 28px; line-height: 1; }}
    .metric small {{ display: block; margin-top: 8px; color: #738094; font-size: 12px; font-weight: 700; }}
    .metric-passed {{ background: #edf9f3; border-color: rgba(22, 135, 90, .22); }}
    .metric-failed {{ background: #fff1f1; border-color: rgba(214, 69, 69, .24); }}
    .panel {{ margin-top: 16px; }}
    .panel-head {{ display: flex; justify-content: space-between; gap: 12px; align-items: center; padding: 18px 20px; border-bottom: 1px solid rgba(222, 229, 237, .88); }}
    .panel-head h3 {{ font-size: 18px; }}
    .panel-head span {{ display: block; margin-top: 5px; color: #667386; font-size: 13px; }}
    .table-wrap {{ overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; min-width: 1180px; }}
    th, td {{ border-bottom: 1px solid #edf1f7; padding: 12px 10px; text-align: left; vertical-align: top; }}
    th {{ color: #536074; background: #f8fafc; font-weight: 850; white-space: nowrap; }}
    td.num, th.num {{ text-align: right; }}
    .primary {{ color: #172033; font-weight: 820; }}
    .secondary {{ display: block; margin-top: 3px; color: #738094; font-size: 11px; font-weight: 700; }}
    .pair {{ display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 3px 8px; min-width: 120px; padding: 5px 7px; border: 1px solid transparent; border-radius: 6px; }}
    .pair-mismatch {{ border-color: rgba(214,69,69,.24); background: rgba(214,69,69,.055); }}
    .pair span {{ color: #738094; font-size: 11px; font-weight: 800; }}
    .pair b {{ overflow-wrap: anywhere; color: #172033; font-size: 12px; text-align: right; }}
    .diff-list {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .diff-chip {{ display: inline-flex; gap: 6px; align-items: center; padding: 5px 8px; border: 1px solid rgba(214,69,69,.2); border-radius: 999px; background: rgba(214,69,69,.055); color: #c53030; font-size: 12px; font-weight: 800; }}
    .note {{ color: #667386; line-height: 1.45; overflow-wrap: anywhere; }}
    .case-card {{ margin: 14px 20px 20px; }}
    details.case-card {{ display: block; }}
    details.case-card summary {{ list-style: none; cursor: pointer; }}
    details.case-card summary::-webkit-details-marker {{ display: none; }}
    .case-card-head {{ display: flex; justify-content: space-between; gap: 14px; padding: 16px; border-bottom: 1px solid rgba(222,229,237,.88); background: #fbfdff; }}
    .case-card-head::after {{ content: "展开 / 收起"; flex: 0 0 auto; align-self: flex-start; color: #667386; font-size: 12px; font-weight: 800; }}
    .case-title {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }}
    .case-title h4 {{ margin: 0; font-size: 18px; }}
    .case-stats {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; padding: 14px 16px; border-bottom: 1px solid rgba(222,229,237,.88); }}
    .case-stat {{ padding: 10px; border: 1px solid #e5eaf2; border-radius: 8px; background: #fff; }}
    .case-stat span {{ display: block; color: #738094; font-size: 11px; font-weight: 800; }}
    .case-stat strong {{ display: block; margin-top: 5px; font-size: 18px; }}
    .trade-table {{ min-width: 2360px; }}
    .diff-message-list {{ display: grid; gap: 8px; padding: 12px 16px; border-bottom: 1px solid rgba(222,229,237,.88); background: #fff; }}
    .diff-message {{ display: grid; grid-template-columns: 112px 120px minmax(0, 1fr); gap: 8px; align-items: start; padding: 8px 10px; border: 1px solid rgba(214,69,69,.2); border-radius: 6px; background: rgba(214,69,69,.045); color: #465368; font-size: 12px; line-height: 1.4; }}
    .diff-message strong {{ color: #c53030; }}
    .diff-message b {{ color: #172033; }}
    .diff-message span {{ overflow-wrap: anywhere; }}
    .footer {{ margin: 20px 0 4px; color: #667085; font-size: 12px; }}
    @media (max-width: 1100px) {{ .page {{ padding: 18px; }} .page-heading, .hero {{ display: block; }} .meta-grid, .summary-grid, .case-stats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  </style>
</head>
<body>
  <main class="page">
    <section class="hero-card">
      <div class="hero">
        <div>
          <div class="kicker">Local Test Report</div>
          <h2>平仓交易记录测试报告</h2>
          <p>{_escape(verdict)}</p>
        </div>
        <div class="verdict verdict-{_escape(payload.get("status"))}">
          <span>{'PASSED' if payload.get("status") == 'PASS' else 'FAILED'}</span>
          <strong>{pass_rate}%</strong>
          <small>Pass Rate</small>
        </div>
      </div>
      <div class="meta-grid">
        {_info("Run", payload.get("run_id"))}
        {_info("子模块", "平仓交易记录对比")}
        {_info("Source", payload.get("source_filter"))}
        {_info("Position", "close")}
        {_info("时间范围", f"{start} ~ {end}")}
        {_info("Generated", generated_at)}
      </div>
    </section>

    <section class="summary-grid">
      {_report_metric("Test Cases", len(rows), "login / MT 维度")}
      {_report_metric("Passed", payload.get("pass_rows", 0), "逐笔一致", "metric-passed")}
      {_report_metric("Failed", payload.get("fail_rows", 0), "存在缺失或字段差异", "metric-failed")}
      {_report_metric("Safu Trades", payload.get("total_api_trade_rows", 0), "接口平仓订单")}
      {_report_metric("DB Trades", payload.get("total_trade_rows", 0), "MT4 / MT5 平仓订单")}
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3>Test Cases</h3>
          <span>每一行代表一个 login / MT 平仓交易记录对比结果</span>
        </div>
        <span class="status status-{_escape(payload.get("status"))}">{_escape(payload.get("status"))}</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>结果</th><th>Login / MT</th><th>Cases</th><th>Symbols</th>
              <th>Trades</th><th class="num">Matched</th><th>缺失</th><th>差异字段</th><th>最后触发</th>
            </tr>
          </thead>
          <tbody>
            {''.join(_safu_trade_record_case_row(row) for row in sorted_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3>Failure Details</h3>
          <span>仅展示未通过的 login，并展开 trade / ticket 级别字段差异，方便直接发给开发定位</span>
        </div>
        <span class="status status-{'FAIL' if failures else 'PASS'}">{'FAIL' if failures else 'PASS'}</span>
      </div>
      {''.join(_safu_trade_record_failure_card(row, index) for index, row in enumerate(failures)) or '<div class="case-card"><div class="case-card-head"><div class="note">暂无失败明细</div></div></div>'}
    </section>

    <div class="footer">Local file generated by safu自动化测试. This report belongs to Safu Alter / 平仓交易记录对比.</div>
  </main>
</body>
</html>"""


def _safu_trade_record_case_row(row: dict[str, Any]) -> str:
    result = row.get("result") or "UNKNOWN"
    mt_source = f"{row.get('source') or '-'} · MT {row.get('mt') or '-'} · {row.get('db_source') or 'DB'}"
    cases = ", ".join(map(str, row.get("case_ids") or [])) or "-"
    symbols = row.get("symbol") or ", ".join(map(str, row.get("symbols") or [])) or "-"
    return (
        "<tr>"
        f"<td><span class=\"status status-{_escape(result)}\">{_escape(result)}</span></td>"
        f"<td><span class=\"primary\">{_escape(row.get('login'))}</span><span class=\"secondary\">{_escape(mt_source)}</span></td>"
        f"<td><span class=\"primary\">{_escape(len(row.get('case_ids') or []))}</span><span class=\"secondary\">{_escape(cases)}</span></td>"
        f"<td><span class=\"primary\">{_escape(symbols)}</span><span class=\"secondary\">{_escape(row.get('rule_name') or '-')}</span></td>"
        f"<td>{_pair_html('API', row.get('api_trade_count'), 'DB', row.get('db_trade_count'), row.get('api_trade_count') != row.get('db_trade_count'))}</td>"
        f"<td class=\"num\">{_escape(row.get('matched_trade_count'))}</td>"
        f"<td>{_pair_html('DB', row.get('missing_db_count'), 'API', row.get('missing_api_count'), bool(row.get('missing_db_count') or row.get('missing_api_count')))}</td>"
        f"<td>{_safu_trade_record_diff_html(row.get('compare_diffs') or [])}</td>"
        f"<td><span class=\"primary\">{_escape(row.get('last_trigger_at') or '-')}</span><span class=\"secondary\">{_escape(row.get('summary') or row.get('message'))}</span></td>"
        "</tr>"
    )


def _safu_trade_record_failure_card(row: dict[str, Any], index: int = 0) -> str:
    result = row.get("result") or "UNKNOWN"
    diff_trades = [trade for trade in (row.get("trades") or []) if trade.get("result") != "PASS" or trade.get("diffs")]
    visible_trades = diff_trades[:40]
    hidden = max(0, len(diff_trades) - len(visible_trades))
    open_attr = " open" if index < 5 else ""
    return (
        f"<details class=\"case-card\"{open_attr}>"
        "<summary class=\"case-card-head\">"
        "<div>"
        f"<div class=\"case-title\"><h4>Login { _escape(row.get('login')) }</h4><span class=\"status status-{_escape(result)}\">{_escape(result)}</span></div>"
        f"<div class=\"note\">{_escape(row.get('source') or '-')} · MT {_escape(row.get('mt') or '-')} · {_escape(row.get('db_source') or 'DB')} · Symbol {_escape(row.get('symbol') or '-')} · {_escape(row.get('summary') or row.get('message'))}</div>"
        "</div>"
        f"<div>{_safu_trade_record_diff_html(row.get('compare_diffs') or [])}</div>"
        "</summary>"
        "<div class=\"case-stats\">"
        f"{_case_stat('Cases', len(row.get('case_ids') or []))}"
        f"{_case_stat('Safu Trades', row.get('api_trade_count'))}"
        f"{_case_stat('DB Trades', row.get('db_trade_count'))}"
        f"{_case_stat('Matched', row.get('matched_trade_count'))}"
        f"{_case_stat('Diff Trades', len(diff_trades))}"
        "</div>"
        f"{_safu_trade_record_diff_messages(row.get('compare_diffs') or [])}"
        "<div class=\"table-wrap\">"
        "<table class=\"trade-table\">"
        "<thead><tr>"
        "<th>结果</th><th>Trade</th><th>Symbol</th><th>Volume</th><th>Entry Time</th><th>Exit Time</th><th>Entry Price</th><th>Exit Price</th><th>SL</th><th>TP</th><th>Reason</th><th>Commission</th><th>Swaps</th><th>Profit</th><th>Remark</th><th>差异字段</th>"
        "</tr></thead><tbody>"
        + ("".join(_safu_trade_detail_row(trade) for trade in visible_trades) or '<tr><td colspan="16" class="note">暂无 trade 级别差异</td></tr>')
        + (f'<tr><td colspan="16" class="note">还有 {hidden} 条差异 trade 未在静态报告中展开，请到页面查看完整明细。</td></tr>' if hidden else "")
        + "</tbody></table></div></details>"
    )


def _safu_trade_record_diff_html(diffs: list[dict[str, Any]]) -> str:
    if not diffs:
        return '<span class="muted">无</span>'
    return (
        '<div class="diff-list">'
        + "".join(
            f"<span class=\"diff-chip\">{_escape(diff.get('field'))}</span>"
            for diff in diffs[:8]
        )
        + (f"<span class=\"diff-chip\">+{len(diffs) - 8}</span>" if len(diffs) > 8 else "")
        + "</div>"
    )


def _safu_trade_record_diff_messages(diffs: list[dict[str, Any]]) -> str:
    if not diffs:
        return '<div class="diff-message-list"><div class="note">暂无字段差异。</div></div>'
    visible_diffs = diffs[:12]
    hidden = max(0, len(diffs) - len(visible_diffs))
    return (
        '<div class="diff-message-list">'
        + "".join(
            "<div class=\"diff-message\">"
            f"<strong>{_escape(diff.get('field'))}</strong>"
            f"<b>Trade {_escape(diff.get('trade') or '-')}</b>"
            f"<span>{_escape(diff.get('message') or '')}；API: {_escape(_jsonish(diff.get('api')))}；DB: {_escape(_jsonish(diff.get('db')))}</span>"
            "</div>"
            for diff in visible_diffs
        )
        + (f'<div class="note">还有 {hidden} 条字段差异未在此处展开，下面的逐笔表格会继续标红展示。</div>' if hidden else "")
        + "</div>"
    )


def _safu_trade_detail_row(trade: dict[str, Any]) -> str:
    api = trade.get("api") if isinstance(trade.get("api"), dict) else {}
    db = trade.get("db") if isinstance(trade.get("db"), dict) else {}
    diffs = trade.get("diffs") or []
    return (
        "<tr>"
        f"<td><span class=\"status status-{_escape(trade.get('result') or 'UNKNOWN')}\">{_escape(trade.get('result') or 'UNKNOWN')}</span></td>"
        f"<td><span class=\"primary\">{_escape(trade.get('trade') or api.get('ticket') or db.get('ticket'))}</span></td>"
        f"<td>{_pair_html('API', api.get('symbol'), 'DB', db.get('symbol'), _trade_has_diff(diffs, 'symbol'))}</td>"
        f"<td>{_pair_html('API', api.get('volume_lots'), 'DB', db.get('volume_lots'), _trade_has_diff(diffs, 'volume'))}</td>"
        f"<td>{_pair_html('API', api.get('open_time'), 'DB', db.get('open_time'), _trade_has_diff(diffs, 'entryDateTime'))}</td>"
        f"<td>{_pair_html('API', api.get('close_time'), 'DB', db.get('close_time'), _trade_has_diff(diffs, 'exitDateTime'))}</td>"
        f"<td>{_pair_html('API', api.get('open_price'), 'DB', db.get('open_price'), _trade_has_diff(diffs, 'entryPrice'))}</td>"
        f"<td>{_pair_html('API', api.get('close_price'), 'DB', db.get('close_price'), _trade_has_diff(diffs, 'exitPrice'))}</td>"
        f"<td>{_pair_html('API', api.get('sl'), 'DB', db.get('sl'), _trade_has_diff(diffs, 'sl'))}</td>"
        f"<td>{_pair_html('API', api.get('tp'), 'DB', db.get('tp'), _trade_has_diff(diffs, 'tp'))}</td>"
        f"<td>{_pair_html('API', api.get('reason'), 'DB', _mt4_reason_label(db.get('reason')), _trade_has_diff(diffs, 'reason'))}</td>"
        f"<td>{_pair_html('API', api.get('commission'), 'DB', db.get('commission'), _trade_has_diff(diffs, 'commission'))}</td>"
        f"<td>{_pair_html('API', api.get('swaps'), 'DB', db.get('swaps'), _trade_has_diff(diffs, 'swaps'))}</td>"
        f"<td>{_pair_html('API', api.get('profit'), 'DB', db.get('profit'), _trade_has_diff(diffs, 'profit'))}</td>"
        f"<td>{_pair_html('API', api.get('comment'), 'DB', db.get('comment'), _trade_has_diff(diffs, 'remark'))}</td>"
        f"<td>{_safu_trade_record_diff_html(diffs)}</td>"
        "</tr>"
    )


def _trade_has_diff(diffs: list[dict[str, Any]], field: str) -> bool:
    return any(diff.get("field") == field for diff in diffs if isinstance(diff, dict))


def _mt4_reason_label(value: Any) -> Any:
    labels = {
        0: "Client",
        1: "Expert",
        2: "Dealer",
        3: "Signal",
        4: "Gateway",
        5: "Mobile",
        6: "Web",
        7: "API",
    }
    try:
        reason = int(value)
    except (TypeError, ValueError):
        return value
    return labels.get(reason, value)


def _pair_html(left_label: str, left_value: Any, right_label: str, right_value: Any, mismatch: bool = False) -> str:
    return (
        f"<div class=\"pair{' pair-mismatch' if mismatch else ''}\">"
        f"<span>{_escape(left_label)}</span><b>{_escape(_jsonish(left_value))}</b>"
        f"<span>{_escape(right_label)}</span><b>{_escape(_jsonish(right_value))}</b>"
        "</div>"
    )


def _info(label: str, value: Any) -> str:
    return f'<div class="info"><span>{_escape(label)}</span><strong>{_escape(value)}</strong></div>'


def _report_metric(label: str, value: Any, caption: str, class_name: str = "") -> str:
    return f'<div class="metric {class_name}"><span>{_escape(label)}</span><strong>{_escape(value)}</strong><small>{_escape(caption)}</small></div>'


def _case_stat(label: str, value: Any) -> str:
    return f'<div class="case-stat"><span>{_escape(label)}</span><strong>{_escape(value)}</strong></div>'


def _active_traders_case_row(row: dict[str, Any]) -> str:
    return (
        "<tr>"
        f"<td><span class=\"status status-{_escape(row.get('result'))}\">{_escape(row.get('result'))}</span></td>"
        f"<td>{_escape(row.get('login'))}</td>"
        f"<td>{_escape(row.get('safu_account_name'))}</td>"
        f"<td>{_escape(row.get('crm_account_name'))}</td>"
        f"<td>{_escape(row.get('safu_group') or row.get('api_group'))}</td>"
        f"<td>{_escape(row.get('crm_mt_group_name'))}</td>"
        f"<td class=\"num\">{_escape(row.get('leverage'))}</td>"
        f"<td class=\"num\">{_escape(row.get('crm_leverage'))}</td>"
        f"<td>{_escape(row.get('register_date'))}</td>"
        f"<td>{_escape(row.get('crm_register'))}</td>"
        f"<td class=\"num\">{_escape(_format_number(row.get('safu_profit')))}</td>"
        f"<td class=\"num\">{_escape(_format_number(row.get('crm_profit')))}</td>"
        f"<td>{_active_traders_diff_html(row.get('compare_diffs') or [])}</td>"
        f"<td class=\"note\">{_escape(row.get('message'))}</td>"
        "</tr>"
    )


def _active_traders_failure_row(row: dict[str, Any]) -> str:
    return (
        "<tr>"
        f"<td>{_escape(row.get('login'))}</td>"
        f"<td><span class=\"status status-{_escape(row.get('result'))}\">{_escape(row.get('result'))}</span></td>"
        f"<td>{_active_traders_diff_html(row.get('compare_diffs') or [])}</td>"
        f"<td class=\"note\">{_escape(row.get('message'))}</td>"
        "</tr>"
    )


def _active_traders_diff_html(diffs: list[dict[str, Any]]) -> str:
    if not diffs:
        return '<span class="muted">无</span>'
    return (
        '<div class="diffs">'
        + "".join(
            "<div class=\"diff\">"
            f"<strong>{_escape(diff.get('field'))}</strong>"
            f"<span>Safu: {_escape(diff.get('safu'))}</span>"
            f"<span>CRM: {_escape(diff.get('crm'))}</span>"
            "</div>"
            for diff in diffs
        )
        + "</div>"
    )


def _time_decay_payload(run: MonitorRun, monitor: Monitor, report: ReportSnapshot) -> dict[str, Any]:
    report_summary = report.summary or {}
    time_decay = report_summary.get("time_decay") or {}
    targets = list((run.summary or {}).get("targets") or [])
    target_reports = {
        str(target.get("target_id")): target
        for target in time_decay.get("targets") or []
        if isinstance(target, dict)
    }
    rows = [
        row
        for target in targets
        if not _is_no_trade_symbol_target(target)
        for row in [_report_row(target, target_reports.get(str(target.get("target_id") or "")))]
    ]
    counts = _status_counts(rows)
    threshold = time_decay.get("threshold")
    window = time_decay.get("window") or {}
    started_at = run.started_at.isoformat(timespec="seconds") if run.started_at else "-"
    finished_at = run.finished_at.isoformat(timespec="seconds") if run.finished_at else "-"
    generated_at = datetime.utcnow().isoformat(timespec="seconds")
    login_count = len({row["login"] for row in rows if row["login"] and row["login"] != "-"})
    multi_symbol_logins = {
        login: count
        for login, count in _login_symbol_counts(rows).items()
        if count > 1
    }

    return {
        "title": "Time Decay Report",
        "monitor_id": monitor.id,
        "monitor_title": monitor.title,
        "run_id": run.id,
        "run_status": run.status,
        "trigger": run.trigger,
        "generated_at": generated_at,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": run.duration_ms,
        "threshold": threshold,
        "window": window,
        "total_targets": len(rows),
        "login_count": login_count,
        "counts": counts,
        "max_abs_diff": run.max_abs_diff,
        "missing_points": run.missing_points,
        "abnormal_points": run.abnormal_points,
        "multi_symbol_logins": multi_symbol_logins,
        "rows": rows,
        "failure_rows": [
            row for row in rows if row["status"] in {"FAIL", "ERROR"} or row["over_threshold_points"] > 0 or row["missing_points"] > 0
        ],
    }


def _report_row(target: dict[str, Any], target_report: dict[str, Any] | None) -> dict[str, Any]:
    dimensions = target.get("dimensions") or {}
    search_conditions = target.get("search_conditions") or {}
    summary = (target_report or {}).get("summary") or {}
    login = str(search_conditions.get("login") or dimensions.get("login") or target.get("login") or "-")
    symbol = str(search_conditions.get("symbol") or dimensions.get("symbol") or target.get("symbol") or "-")
    status = str(target.get("status") or "UNKNOWN").upper()
    max_abs_diff = _number(target.get("max_abs_diff") if target.get("max_abs_diff") is not None else summary.get("max_abs_diff"))
    p95_abs_diff = _number(target.get("p95_abs_diff"))
    over_threshold_points = int(target.get("abnormal_points") or summary.get("abnormal_points") or 0)
    missing_points = int(target.get("missing_points") or summary.get("missing_points") or 0)
    selected_symbol_count = (
        target.get("selected_symbol_count")
        or target.get("selected_symbol_close_count")
        or dimensions.get("selected_symbol_count")
        or dimensions.get("selected_symbol_close_count")
    )
    safurisk_symbol_close_count = (
        target.get("safurisk_symbol_close_count")
        or target.get("selected_symbol_close_count")
        or dimensions.get("safurisk_symbol_close_count")
        or dimensions.get("selected_symbol_close_count")
    )
    notice = str(target.get("notice") or target.get("skip_reason") or dimensions.get("notice") or "")
    error_message = str(target.get("error_message") or summary.get("error_message") or "")
    if _is_riskhub_no_exact_series(error_message or notice):
        status = "PASS"
        notice = RISKHUB_NO_EXACT_SERIES_NOTICE
        error_message = ""
    start_date = search_conditions.get("start_date") or target.get("start_date") or "-"
    end_date = search_conditions.get("end_date") or target.get("end_date") or "-"
    conclusion = _row_conclusion(status, over_threshold_points, missing_points, notice, error_message)

    return {
        "target_id": str(target.get("target_id") or "-"),
        "login": login,
        "symbol": symbol,
        "status": status,
        "position": str(search_conditions.get("position") or target.get("position") or "close"),
        "date_range": f"{start_date} ~ {end_date}",
        "safurisk_mt": search_conditions.get("safurisk_mt") or dimensions.get("safurisk_mt") or target.get("safurisk_mt") or "-",
        "riskhub_server_id": search_conditions.get("riskhub_server_id") or dimensions.get("riskhub_server_id") or target.get("riskhub_server_id") or "-",
        "selected_symbol_close_count": _int_or_dash(selected_symbol_count),
        "selected_symbol_count": _int_or_dash(selected_symbol_count),
        "safurisk_symbol_close_count": _int_or_dash(safurisk_symbol_close_count),
        "points": int(summary.get("points") or target.get("compared_points") or 0),
        "max_abs_diff": max_abs_diff,
        "p95_abs_diff": p95_abs_diff,
        "over_threshold_points": over_threshold_points,
        "missing_points": missing_points,
        "notice": notice,
        "error_message": error_message,
        "conclusion": conclusion,
    }


def _is_no_trade_symbol_target(target: dict[str, Any]) -> bool:
    dimensions = target.get("dimensions") if isinstance(target.get("dimensions"), dict) else {}
    symbol = str(
        target.get("symbol")
        or dimensions.get("symbol")
        or (target.get("search_conditions") or {}).get("symbol")
        or ""
    ).strip()
    return bool(
        target.get("skip_time_decay")
        or target.get("no_trade_symbol")
        or target.get("overview_symbol_missing")
        or dimensions.get("overview_symbol_missing")
        or symbol == "__NO_SYMBOL__"
    )


def _render_time_decay_html(payload: dict[str, Any]) -> str:
    rows = payload["rows"]
    failure_rows = payload["failure_rows"]
    login_symbol_counts = _login_symbol_counts(rows)
    sorted_rows = sorted(
        rows,
        key=lambda row: (
            -_status_priority(row["status"]),
            -_number_or_negative(row["max_abs_diff"]),
            row["login"],
            row["symbol"],
        ),
    )
    symbol_positions = _symbol_positions(sorted_rows)
    threshold = payload.get("threshold")
    window = payload.get("window") or {}

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{_escape(payload["title"])} - {_escape(payload["run_id"])}</title>
  <style>
    body {{ margin: 0; background: #f6f8fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; }}
    .page {{ max-width: 1320px; margin: 0 auto; padding: 28px; }}
    .hero, .panel {{ background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 10px 30px rgba(15, 23, 42, .05); }}
    .hero {{ padding: 24px; display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }}
    h1, h2 {{ margin: 0; }}
    h1 {{ font-size: 28px; }}
    h2 {{ font-size: 18px; margin-bottom: 12px; }}
    .muted {{ color: #667085; font-size: 13px; }}
    .status {{ display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px; font-size: 12px; font-weight: 800; }}
    .status-PASS {{ background: #e9f8ef; color: #16794c; }}
    .status-WARN {{ background: #fff6df; color: #9a6400; }}
    .status-FAIL, .status-ERROR {{ background: #ffecec; color: #b42318; }}
    .status-UNKNOWN {{ background: #eef2f7; color: #475467; }}
    .grid {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; padding: 14px; }}
    .metric span {{ display: block; color: #667085; font-size: 12px; }}
    .metric strong {{ display: block; margin-top: 7px; font-size: 22px; }}
    .panel {{ padding: 18px; margin-top: 16px; }}
    .table-tools {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 0 0 10px; color: #667085; font-size: 12px; }}
    .pager {{ display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
    .pager button {{ border: 1px solid #d6deeb; background: #fff; color: #344054; border-radius: 7px; padding: 6px 10px; font-weight: 800; cursor: pointer; }}
    .pager button:hover:not(:disabled) {{ border-color: #1677d2; color: #1677d2; }}
    .pager button.active {{ background: #1677d2; border-color: #1677d2; color: #fff; }}
    .pager button:disabled {{ opacity: .45; cursor: not-allowed; }}
    .table-scroll {{ overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    th, td {{ border-bottom: 1px solid #edf1f7; padding: 10px 8px; text-align: left; vertical-align: top; }}
    th {{ color: #536074; background: #f8fafc; font-weight: 800; white-space: nowrap; }}
    td.num, th.num {{ text-align: right; }}
    .flag {{ display: inline-flex; border-radius: 999px; padding: 4px 8px; font-size: 11px; font-weight: 800; white-space: nowrap; }}
    .flag-single {{ background: #ebf9f4; color: #24765a; border: 1px solid rgba(40,155,115,.24); }}
    .flag-multi {{ background: #e8f3ff; color: #1d5f9f; border: 1px solid rgba(43,122,197,.28); }}
    .note {{ max-width: 260px; color: #667085; }}
    .footer {{ margin: 20px 0 4px; color: #667085; font-size: 12px; }}
    @media (max-width: 1100px) {{ .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .hero {{ display: block; }} }}
  </style>
</head>
<body>
  <main class="page">
    <section class="hero">
      <div>
        <div class="muted">Allure-style Local HTML Report</div>
        <h1>{_escape(payload["title"])}</h1>
        <p class="muted">Run: {_escape(payload["run_id"])} · Generated: {_escape(payload["generated_at"])}</p>
      </div>
      <div><span class="status status-{_escape(payload["run_status"])}">{_escape(payload["run_status"])}</span></div>
    </section>

    <section class="grid">
      {_metric("Test Cases", payload["total_targets"])}
      {_metric("Logins", payload["login_count"])}
      {_metric("Passed", payload["counts"].get("PASS", 0))}
      {_metric("Warn", payload["counts"].get("WARN", 0))}
      {_metric("Failed", payload["counts"].get("FAIL", 0))}
      {_metric("Errors", payload["counts"].get("ERROR", 0))}
    </section>

    <section class="panel">
      <h2>Overview</h2>
      <p class="muted">
        Started: {_escape(payload["started_at"])} · Finished: {_escape(payload["finished_at"])} · Duration: {_escape(payload["duration_ms"])}ms ·
        Window: {_escape(_time_window_text(window))} · Threshold: abs diff &lt; {_escape(threshold)}
      </p>
      <p class="muted">
        Max Abs Diff: {_escape(_format_number(payload.get("max_abs_diff")))} · Missing Points: {_escape(payload.get("missing_points"))} ·
        Multi-symbol Logins: {_escape(len(payload["multi_symbol_logins"]))}
      </p>
    </section>

    <section class="panel">
      <h2>Test Cases</h2>
      <div class="table-tools">
        <span data-page-info-for="time-decay-cases"></span>
        <div class="pager" data-pager-for="time-decay-cases"></div>
      </div>
      <div class="table-scroll">
        <table data-paginated-table="time-decay-cases" data-page-size="12">
          <thead>
            <tr>
              <th>测试结果</th><th>Login</th><th>Symbol</th><th>Symbol 标志</th><th class="num">Safu close数量</th>
              <th class="num">Max Abs Diff</th><th class="num">P95</th>
              <th class="num">缺失点</th><th>结论</th><th>提示</th>
            </tr>
          </thead>
          <tbody>
            {''.join(_case_row(row, login_symbol_counts, symbol_positions) for row in sorted_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel">
      <h2>Failure Details</h2>
      <div class="table-tools">
        <span data-page-info-for="time-decay-failures"></span>
        <div class="pager" data-pager-for="time-decay-failures"></div>
      </div>
      <div class="table-scroll">
        <table data-paginated-table="time-decay-failures" data-page-size="8">
          <thead>
            <tr><th>Login</th><th>Symbol</th><th>状态</th><th class="num">Max Abs Diff</th><th class="num">缺失点</th><th>说明</th></tr>
          </thead>
          <tbody>
            {''.join(_failure_row(row) for row in failure_rows) or '<tr><td colspan="6" class="muted">暂无失败或告警明细</td></tr>'}
          </tbody>
        </table>
      </div>
    </section>

    <div class="footer">Local file generated by safu自动化测试. Latest report is overwritten after every Time Decay run.</div>
  </main>
  {_pagination_script()}
</body>
</html>"""


def _case_row(row: dict[str, Any], login_symbol_counts: dict[str, int], symbol_positions: dict[str, int]) -> str:
    symbol_count = login_symbol_counts.get(row["login"], 1)
    position = symbol_positions.get(row["target_id"], 1)
    is_multi = symbol_count > 1
    flag = f"多 symbol {position}/{symbol_count}" if is_multi else "单 symbol"
    flag_class = "flag-multi" if is_multi else "flag-single"
    return (
        "<tr>"
        f"<td><span class=\"status status-{_escape(row['status'])}\">{_escape(row['status'])}</span></td>"
        f"<td>{_escape(row['login'])}</td>"
        f"<td>{_escape(row['symbol'])}</td>"
        f"<td><span class=\"flag {flag_class}\">{_escape(flag)}</span></td>"
        f"<td class=\"num\">{_escape(row['safurisk_symbol_close_count'])}</td>"
        f"<td class=\"num\">{_escape(_format_number(row['max_abs_diff']))}</td>"
        f"<td class=\"num\">{_escape(_format_number(row['p95_abs_diff']))}</td>"
        f"<td class=\"num\">{_escape(row['missing_points'])}</td>"
        f"<td>{_escape(row['conclusion'])}</td>"
        f"<td class=\"note\">{_escape(row['notice'] or row['error_message'] or '-')}</td>"
        "</tr>"
    )


def _time_window_text(window: dict[str, Any]) -> str:
    min_time = window.get("min", "-")
    max_time = window.get("max", "-")
    if window.get("max_exclusive"):
        return f"{min_time}s ~ <{max_time}s"
    return f"{min_time}s ~ {max_time}s"


def _pagination_script() -> str:
    return """<script>
(function () {
  function setupTable(table) {
    var id = table.getAttribute('data-paginated-table');
    var tbody = table.tBodies && table.tBodies[0];
    if (!id || !tbody) return;
    var rows = Array.prototype.slice.call(tbody.rows);
    var pageSize = parseInt(table.getAttribute('data-page-size') || '12', 10);
    if (!Number.isFinite(pageSize) || pageSize <= 0) pageSize = 12;
    var pager = document.querySelector('[data-pager-for="' + id + '"]');
    var info = document.querySelector('[data-page-info-for="' + id + '"]');
    if (!pager || !info) return;
    var currentPage = 1;
    var pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

    function button(label, page, disabled, active) {
      var node = document.createElement('button');
      node.type = 'button';
      node.textContent = label;
      node.disabled = Boolean(disabled);
      if (active) node.className = 'active';
      node.addEventListener('click', function () {
        currentPage = page;
        render();
      });
      return node;
    }

    function pageNumbers() {
      var pages = [];
      var start = Math.max(1, currentPage - 2);
      var end = Math.min(pageCount, currentPage + 2);
      if (start > 1) pages.push(1);
      if (start > 2) pages.push('...');
      for (var page = start; page <= end; page += 1) pages.push(page);
      if (end < pageCount - 1) pages.push('...');
      if (end < pageCount) pages.push(pageCount);
      return pages;
    }

    function renderPager() {
      pager.innerHTML = '';
      pager.appendChild(button('上一页', Math.max(1, currentPage - 1), currentPage === 1, false));
      pageNumbers().forEach(function (page) {
        if (page === '...') {
          var dot = document.createElement('span');
          dot.textContent = '...';
          pager.appendChild(dot);
          return;
        }
        pager.appendChild(button(String(page), page, false, page === currentPage));
      });
      pager.appendChild(button('下一页', Math.min(pageCount, currentPage + 1), currentPage === pageCount, false));
    }

    function render() {
      pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
      if (currentPage > pageCount) currentPage = pageCount;
      var start = (currentPage - 1) * pageSize;
      var end = start + pageSize;
      rows.forEach(function (row, index) {
        row.style.display = index >= start && index < end ? '' : 'none';
      });
      var from = rows.length ? start + 1 : 0;
      var to = Math.min(end, rows.length);
      info.textContent = '共 ' + rows.length + ' 条，每页 ' + pageSize + ' 条，当前 ' + from + '-' + to + ' 条';
      renderPager();
    }

    render();
  }

  document.querySelectorAll('[data-paginated-table]').forEach(setupTable);
}());
</script>"""


def _render_safu_overview_html_legacy(payload: dict[str, Any]) -> str:
    rows = sorted(
        list(payload.get("rows") or []),
        key=lambda row: (0 if row.get("result") == "FAIL" else 1, str(row.get("symbol") or "")),
    )
    failures = [row for row in rows if row.get("result") != "PASS"]
    total = len(rows)
    passed = int(payload.get("pass_rows") or 0)
    failed = int(payload.get("fail_rows") or 0)
    pass_rate = round((passed / total) * 100) if total else 0
    generated_at = datetime.utcnow().isoformat(timespec="seconds")
    dimensions = payload.get("group_by_labels") or payload.get("group_by") or []
    dimension_label = " + ".join(str(value) for value in dimensions) or "-"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Safu Overview Report - {_escape(payload.get("run_id"))}</title>
  <style>
    body {{ margin: 0; background: #f6f8fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; }}
    .page {{ max-width: 1480px; margin: 0 auto; padding: 28px; }}
    .hero, .panel, .metric {{ background: #fff; border: 1px solid #e5eaf2; border-radius: 10px; box-shadow: 0 10px 30px rgba(15, 23, 42, .05); }}
    .hero {{ padding: 24px; display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }}
    h1, h2 {{ margin: 0; }}
    h1 {{ font-size: 28px; }}
    h2 {{ font-size: 18px; margin-bottom: 12px; }}
    .muted {{ color: #667085; font-size: 13px; }}
    .status {{ display: inline-flex; align-items: center; border-radius: 999px; padding: 5px 10px; font-size: 12px; font-weight: 800; }}
    .status-PASS {{ background: #e9f8ef; color: #16794c; }}
    .status-FAIL {{ background: #ffecec; color: #b42318; }}
    .status-ERROR {{ background: #f1e8ff; color: #6a35c9; }}
    .grid {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ padding: 14px; }}
    .metric span {{ display: block; color: #667085; font-size: 12px; }}
    .metric strong {{ display: block; margin-top: 7px; font-size: 22px; }}
    .panel {{ padding: 18px; margin-top: 16px; overflow: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; min-width: 1830px; }}
    th, td {{ border-bottom: 1px solid #edf1f7; padding: 9px 8px; text-align: left; vertical-align: top; }}
    th {{ color: #536074; background: #f8fafc; font-weight: 800; white-space: nowrap; }}
    td.num, th.num {{ text-align: right; }}
    .pair {{ display: grid; grid-template-columns: 44px minmax(0, 1fr); gap: 3px 7px; }}
    .pair span {{ color: #667085; }}
    .pair b {{ overflow-wrap: anywhere; }}
    .pair-mismatch {{ color: #b42318; }}
    .diffs {{ display: grid; gap: 5px; min-width: 220px; }}
    .diff {{ padding: 6px 8px; border: 1px solid rgba(180, 35, 24, .18); border-radius: 6px; background: rgba(180, 35, 24, .045); }}
    .diff strong {{ color: #b42318; display: block; margin-bottom: 3px; }}
    .footer {{ margin: 20px 0 4px; color: #667085; font-size: 12px; }}
    @media (max-width: 1100px) {{ .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .hero {{ display: block; }} }}
  </style>
</head>
<body>
  <main class="page">
    <section class="hero">
      <div>
        <div class="muted">Allure-style Local HTML Report</div>
        <h1>Safu Overview Report</h1>
        <p class="muted">Run: {_escape(payload.get("run_id"))} · Generated: {_escape(generated_at)}</p>
      </div>
      <div><span class="status status-{_escape(payload.get("status"))}">{_escape(payload.get("status"))}</span></div>
    </section>

    <section class="grid">
      {_metric("Test Cases", total)}
      {_metric("Passed", passed)}
      {_metric("Failed", failed)}
      {_metric("Pass Rate", f"{pass_rate}%")}
      {_metric("WS Frames", payload.get("websocket_frame_count", 0))}
      {_metric("Duration", f"{payload.get('duration_ms', 0)}ms")}
    </section>

    <section class="panel">
      <h2>Overview</h2>
      <p class="muted">
        Started: {_escape(payload.get("started_at"))} · Finished: {_escape(payload.get("finished_at"))} ·
        Page: {_escape(payload.get("page_url"))} · Data Source: {_escape(payload.get("data_source"))}
      </p>
      <p class="muted">
        对比维度：{_escape(dimension_label)}；字段：NET LOTS、LONG LOTS、SHORT LOTS、NET VOLUME、UNREALISED EOD、REALISED MT、VOLUME TRADED USD、COMPANY P&amp;L。
      </p>
    </section>

    <section class="panel">
      <h2>Test Cases</h2>
      <table>
        <thead>
          <tr>
            <th>结果</th><th>Symbol</th><th>Source</th>
            <th class="num">NET LOTS</th><th class="num">LONG LOTS</th><th class="num">SHORT LOTS</th>
            <th class="num">NET VOLUME</th><th class="num">COMPANY P&amp;L</th><th class="num">MARKET VOLUME USD</th><th class="num">LAST QUOTE</th><th class="num">CLOSE LOTS</th><th class="num">LONG VWAP</th><th class="num">SHORT VWAP</th><th class="num">PROFIT PER MILLION</th><th class="num">UNREALISED EOD</th><th class="num">REALISED EOD</th><th class="num">UNREALISED MT</th><th class="num">REALISED MT</th><th class="num">SWAP EOD</th><th class="num">VOLUME TRADED USD</th><th class="num">COMMISSION</th><th>REBATE</th>
            <th>字段差异</th><th>说明</th>
          </tr>
        </thead>
        <tbody>
          {''.join(_safu_overview_case_row(row) for row in rows) or '<tr><td colspan="19" class="muted">暂无数据</td></tr>'}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h2>Failure Details</h2>
      <table>
        <thead>
          <tr><th>Symbol</th><th>Source</th><th>结果</th><th>字段差异</th><th>说明</th></tr>
        </thead>
        <tbody>
          {''.join(_safu_overview_failure_row(row) for row in failures) or '<tr><td colspan="5" class="muted">暂无失败明细</td></tr>'}
        </tbody>
      </table>
    </section>

    <div class="footer">Local file generated by safu自动化测试.</div>
  </main>
</body>
</html>"""


def _render_safu_overview_html(payload: dict[str, Any]) -> str:
    rows = sorted(
        list(payload.get("rows") or []),
        key=lambda row: (0 if row.get("result") != "PASS" else 1, str(row.get("symbol") or "")),
    )
    total = len(rows)
    passed = sum(1 for row in rows if row.get("result") == "PASS")
    failed = total - passed
    pass_rate = round((passed / total) * 100, 2) if total else 0
    generated_at = datetime.utcnow().isoformat(timespec="seconds")
    dimensions = payload.get("group_by_labels") or payload.get("group_by") or []
    dimension_label = " + ".join(str(value) for value in dimensions) or "-"
    sources = sorted({str(row.get("source") or "") for row in rows if row.get("source")})
    source_options = "".join(f'<option value="{_escape(source)}">{_escape(source)}</option>' for source in sources)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Safu Overview Report - {_escape(payload.get('run_id'))}</title>
  <style>
    :root {{ --green:#0f8f83; --green-soft:#eaf7f4; --red:#d64545; --red-soft:#fff0f0; --border:#dfe8e4; --text:#14201f; --muted:#66736f; --head:#f5f8f7; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:#eef4f2; color:var(--text); font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif; }}
    .page {{ width:100%; padding:18px 22px 24px; }}
    .hero,.panel,.metric {{ background:#fff; border:1px solid var(--border); border-radius:8px; box-shadow:0 8px 24px rgba(19,45,42,.05); }}
    .hero {{ padding:16px 18px; display:flex; justify-content:space-between; gap:16px; align-items:center; }}
    h1,h2,p {{ margin:0; }} h1 {{ font-size:22px; }} h2 {{ font-size:16px; }}
    .muted {{ color:var(--muted); font-size:12px; line-height:1.65; }}
    .status {{ display:inline-flex; align-items:center; justify-content:center; border-radius:999px; padding:4px 9px; font-size:11px; font-weight:800; }}
    .status-PASS {{ background:#e9f8ef; color:#16794c; }} .status-FAIL {{ background:var(--red-soft); color:#b42318; }} .status-ERROR {{ background:#f1e8ff; color:#6a35c9; }}
    .grid {{ display:grid; grid-template-columns:repeat(6,minmax(130px,1fr)); gap:10px; margin:12px 0; }}
    .metric {{ padding:11px 13px; }} .metric span {{ color:var(--muted); font-size:11px; }} .metric strong {{ display:block; margin-top:4px; font-size:19px; }}
    .panel {{ padding:14px; margin-top:12px; }}
    .panel-head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; margin-bottom:10px; }}
    .filters {{ display:grid; grid-template-columns:minmax(260px,360px) 160px 130px 130px auto; gap:10px; align-items:end; justify-content:start; margin-bottom:10px; }}
    label {{ display:grid; gap:5px; color:#263a36; font-size:12px; font-weight:750; }}
    input,select,button {{ height:34px; border:1px solid #b9cbc6; border-radius:7px; background:#fff; color:#172b27; padding:0 10px; font:inherit; font-weight:600; }}
    input::placeholder {{ color:#687d77; opacity:1; font-weight:500; }}
    select option {{ color:#172b27; background:#fff; }}
    input:focus,select:focus {{ outline:2px solid rgba(15,143,131,.18); border-color:var(--green); }}
    button {{ cursor:pointer; font-weight:650; }} button:hover {{ border-color:var(--green); color:var(--green); }} button:disabled {{ cursor:not-allowed; opacity:.45; }}
    .table-shell {{ border:1px solid var(--border); border-radius:8px; overflow-x:scroll; overflow-y:auto; max-height:66vh; scrollbar-gutter:stable both-edges; }}
    .top-scrollbar {{ overflow-x:scroll; overflow-y:hidden; height:16px; margin-bottom:5px; border:1px solid var(--border); border-radius:7px; background:#edf4f2; }}
    .top-scrollbar-content {{ width:2440px; height:1px; }}
    .top-scrollbar::-webkit-scrollbar {{ height:12px; }}
    .top-scrollbar::-webkit-scrollbar-thumb {{ background:#789e95; border:2px solid #edf4f2; border-radius:999px; }}
    .top-scrollbar::-webkit-scrollbar-thumb:hover {{ background:#4f7f75; }}
    .top-scrollbar::-webkit-scrollbar-track {{ background:#edf4f2; }}
    .table-shell::-webkit-scrollbar {{ width:12px; height:12px; }}
    .table-shell::-webkit-scrollbar-thumb {{ background:#9fb8b2; border:3px solid #edf4f2; border-radius:999px; }}
    .table-shell::-webkit-scrollbar-thumb:hover {{ background:#6f948b; }}
    .table-shell::-webkit-scrollbar-track {{ background:#edf4f2; }}
    table {{ width:max-content; min-width:2440px; border-collapse:separate; border-spacing:0; font-size:12px; }}
    th,td {{ min-width:104px; padding:8px 7px; border-right:1px solid #dfe9e5; border-bottom:1px solid #dfe9e5; text-align:left; vertical-align:top; background:#fff; }}
    th {{ position:sticky; top:0; z-index:4; background:#eaf2ef; color:#263a36; font-size:11px; font-weight:850; letter-spacing:.01em; white-space:nowrap; }}
    th:nth-child(1),td:nth-child(1) {{ position:sticky; left:0; min-width:72px; z-index:3; }}
    th:nth-child(2),td:nth-child(2) {{ position:sticky; left:72px; min-width:120px; z-index:3; }}
    th:nth-child(1),th:nth-child(2) {{ z-index:6; background:var(--head); }}
    tr:nth-child(even) td {{ background:#f8fbfa; }} tr:nth-child(even) td:nth-child(1),tr:nth-child(even) td:nth-child(2) {{ background:#f8fbfa; }}
    tr:hover td, tr:hover td:nth-child(1), tr:hover td:nth-child(2) {{ background:#eaf7f4; }}
    td.num,th.num {{ text-align:right; }}
    .pair {{ display:grid; grid-template-columns:30px minmax(60px,1fr); gap:3px 4px; text-align:right; line-height:1.35; }} .pair span {{ color:#5c716b; font-size:10px; font-weight:650; }} .pair b {{ color:#20332f; font-size:12px; font-weight:750; overflow-wrap:anywhere; }}
    .pair-mismatch b {{ color:var(--red); }}
    .result-cell {{ display:grid; justify-items:start; gap:4px; }}
    .detail-toggle {{ height:auto; padding:1px 0; border:0; background:transparent; color:var(--green); font-size:10px; font-weight:700; white-space:nowrap; }}
    .detail-row[hidden] {{ display:none; }} .detail-row td {{ position:static!important; padding:10px 14px; background:#f8fbfa!important; }}
    .detail-content {{ max-width:1180px; }} .detail-title {{ display:flex; justify-content:space-between; gap:12px; margin-bottom:7px; }}
    .diffs {{ display:grid; gap:4px; min-width:210px; }} .diff {{ padding:5px 6px; border:1px solid rgba(214,69,69,.18); border-radius:5px; background:#fff7f7; }} .diff strong {{ display:block; color:#b42318; }}
    .pager-row {{ display:flex; justify-content:space-between; align-items:center; gap:12px; margin-top:10px; }} .pager {{ display:flex; align-items:center; gap:6px; }} .pager button.active {{ background:var(--green); border-color:var(--green); color:#fff; }}
    .empty {{ padding:26px; text-align:center; color:var(--muted); }} .footer {{ margin-top:12px; color:var(--muted); font-size:11px; }}
    @media(max-width:1100px) {{ .filters {{ grid-template-columns:minmax(240px,1fr) 1fr 1fr; }} }}
    @media(max-width:900px) {{ .grid {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} .filters {{ grid-template-columns:1fr 1fr; }} .hero {{ align-items:flex-start; }} }}
    @media print {{ body {{ background:#fff; }} .page {{ padding:0; }} .filters,.pager-row {{ display:none; }} .table-shell {{ max-height:none; overflow:visible; }} th {{ position:static; }} }}
  </style>
</head>
<body>
<main class="page">
  <section class="hero">
    <div><div class="muted">PLAYWRIGHT UI AUTOMATION · Safu Overview</div><h1>Safu Overview 测试报告</h1><p class="muted">Run: {_escape(payload.get('run_id'))} · 生成时间: {_escape(generated_at)}</p></div>
    <span class="status status-{_escape(payload.get('status'))}">{_escape(payload.get('status'))}</span>
  </section>
  <section class="grid">
    {_metric('测试用例', total)}{_metric('通过', passed)}{_metric('失败', failed)}{_metric('通过率', f'{pass_rate}%')}{_metric('WS Frames', payload.get('websocket_frame_count', 0))}{_metric('耗时', f"{payload.get('duration_ms', 0)}ms")}
  </section>
  <section class="panel">
    <div class="panel-head"><div><h2>对比结果</h2><p class="muted">失败数据在前，成功数据在后；维度：{_escape(dimension_label)}。列表支持筛选、双向滚动和本地分页。</p></div><span id="visibleSummary" class="muted"></span></div>
    <div class="filters">
      <label>按 Symbol 查询<input id="symbolFilter" type="search" placeholder="输入完整或部分 Symbol" /></label>
      <label>Source<select id="sourceFilter"><option value="">全部 Source</option>{source_options}</select></label>
      <label>结果<select id="resultFilter"><option value="">全部结果</option><option value="FAIL">FAIL</option><option value="PASS">PASS</option><option value="ERROR">ERROR</option></select></label>
      <label>每页条数<select id="pageSize"><option>10</option><option selected>20</option><option>50</option><option>100</option></select></label>
      <button id="resetFilters" type="button">重置条件</button>
    </div>
    <div id="topScrollbar" class="top-scrollbar" aria-label="表格横向滚动轴"><div class="top-scrollbar-content"></div></div>
    <div class="table-shell">
      <table id="overviewTable">
        <thead><tr>
          <th>结果</th><th>Symbol</th><th>Source</th><th class="num">NET LOTS</th><th class="num">LONG LOTS</th><th class="num">SHORT LOTS</th><th class="num">NET VOLUME</th><th class="num">COMPANY P&amp;L</th><th class="num">MARKET VOLUME USD</th><th class="num">LAST QUOTE</th><th class="num">CLOSE LOTS</th><th class="num">LONG VWAP</th><th class="num">SHORT VWAP</th><th class="num">PROFIT PER MILLION</th><th class="num">UNREALISED EOD</th><th class="num">REALISED EOD</th><th class="num">UNREALISED MT</th><th class="num">REALISED MT</th><th class="num">SWAP EOD</th><th class="num">VOLUME TRADED USD</th><th class="num">COMMISSION</th>
        </tr></thead>
        <tbody>{''.join(_safu_overview_case_row(row) for row in rows)}</tbody>
      </table>
      <div id="emptyState" class="empty" hidden>没有符合当前条件的数据</div>
    </div>
    <div class="pager-row"><span id="pageInfo" class="muted"></span><div id="pager" class="pager"></div></div>
  </section>
  <div class="footer">该 HTML 为独立离线报告；筛选和分页在浏览器本地执行，不会修改测试结果。</div>
</main>
<script>
(() => {{
  const table=document.getElementById('overviewTable'), shell=document.querySelector('.table-shell'), topScrollbar=document.getElementById('topScrollbar'), allRows=[...table.tBodies[0].querySelectorAll('.result-row')];
  const symbol=document.getElementById('symbolFilter'), source=document.getElementById('sourceFilter'), result=document.getElementById('resultFilter'), size=document.getElementById('pageSize');
  const pager=document.getElementById('pager'), info=document.getElementById('pageInfo'), summary=document.getElementById('visibleSummary'), empty=document.getElementById('emptyState');
  let page=1, filtered=[];
  const button=(text,target,disabled=false,active=false)=>{{ const b=document.createElement('button'); b.type='button'; b.textContent=text; b.disabled=disabled; if(active)b.className='active'; b.onclick=()=>{{page=target;render();}}; return b; }};
  function apply() {{
    const q=symbol.value.trim().toUpperCase(), src=source.value, res=result.value;
    filtered=allRows.filter(row=>(!q||row.dataset.symbol.includes(q))&&(!src||row.dataset.source===src)&&(!res||row.dataset.result===res));
    page=1; render();
  }}
  function render() {{
    const pageSize=Number(size.value)||20, pages=Math.max(1,Math.ceil(filtered.length/pageSize)); page=Math.min(page,pages);
    const start=(page-1)*pageSize, end=Math.min(start+pageSize,filtered.length), visible=new Set(filtered.slice(start,end));
    allRows.forEach(row=>{{row.hidden=!visible.has(row);const detail=row.nextElementSibling;if(detail&&detail.classList.contains('detail-row'))detail.hidden=true;}}); empty.hidden=filtered.length!==0; table.hidden=filtered.length===0;
    info.textContent=`共 ${{filtered.length}} 条 · 第 ${{page}}/${{pages}} 页 · 当前 ${{filtered.length?start+1:0}}-${{end}} 条`;
    summary.textContent=`筛选结果 ${{filtered.length}} / 总计 ${{allRows.length}}`;
    pager.replaceChildren(); pager.append(button('上一页',Math.max(1,page-1),page===1));
    let from=Math.max(1,page-2),to=Math.min(pages,page+2); if(from>1)pager.append(button('1',1,false,page===1));
    if(from>2){{const s=document.createElement('span');s.textContent='…';pager.append(s);}}
    for(let p=from;p<=to;p++)pager.append(button(String(p),p,false,p===page));
    if(to<pages-1){{const s=document.createElement('span');s.textContent='…';pager.append(s);}}
    if(to<pages)pager.append(button(String(pages),pages,false,page===pages)); pager.append(button('下一页',Math.min(pages,page+1),page===pages));
  }}
  [symbol,source,result].forEach(el=>el.addEventListener(el===symbol?'input':'change',apply)); size.addEventListener('change',()=>{{page=1;render();}});
  document.getElementById('resetFilters').onclick=()=>{{symbol.value='';source.value='';result.value='';size.value='20';apply();}};
  table.addEventListener('click',event=>{{const trigger=event.target.closest('.detail-toggle');if(!trigger)return;const row=trigger.closest('.result-row'),detail=row&&row.nextElementSibling;if(!detail||!detail.classList.contains('detail-row'))return;detail.hidden=!detail.hidden;trigger.textContent=detail.hidden?'查看明细':'收起明细';}});
  let syncingScroll=false;
  function syncHorizontalScroll(source,target){{if(syncingScroll)return;syncingScroll=true;target.scrollLeft=source.scrollLeft;requestAnimationFrame(()=>{{syncingScroll=false;}});}}
  topScrollbar.addEventListener('scroll',()=>syncHorizontalScroll(topScrollbar,shell));
  shell.addEventListener('scroll',()=>syncHorizontalScroll(shell,topScrollbar));
  filtered=allRows.slice(); render();
}})();
</script>
</body></html>"""


def _safu_overview_case_row_legacy(row: dict[str, Any]) -> str:
    return (
        "<tr>"
        f"<td><span class=\"status status-{_escape(row.get('result'))}\">{_escape(row.get('result'))}</span></td>"
        f"<td>{_escape(row.get('symbol'))}</td>"
        f"<td>{_escape(row.get('source'))}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'net_lots')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'long_lots')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'short_lots')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'net_volume')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'company_pnl')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'market_volume_usd')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'last_quote')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'close_lots')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'long_vwap')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'short_vwap')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'profit_per_million')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'unrealised_eod')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'realised_eod')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'unrealised_mt')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'realised_mt')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'swap_eod')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'volume_traded_usd')}</td>"
        f"<td class=\"num\">{_overview_pair(row, 'commission')}</td>"
        "<td>开发正在优化中，待接入</td>"
        f"<td>{_overview_diffs(row.get('diffs') or [])}</td>"
        f"<td>{_escape(row.get('message'))}</td>"
        "</tr>"
    )


def _safu_overview_case_row(row: dict[str, Any]) -> str:
    symbol = str(row.get("symbol") or "")
    source = str(row.get("source") or "")
    result = str(row.get("result") or "")
    metric_fields = (
        "net_lots", "long_lots", "short_lots", "net_volume", "company_pnl",
        "market_volume_usd", "last_quote", "close_lots", "long_vwap", "short_vwap",
        "profit_per_million", "unrealised_eod", "realised_eod", "unrealised_mt",
        "realised_mt", "swap_eod", "volume_traded_usd", "commission",
    )
    metrics = "".join(f'<td class="num">{_overview_pair(row, field)}</td>' for field in metric_fields)
    detail = _overview_diffs(row.get("diffs") or [])
    detail_button = '<button type="button" class="detail-toggle">查看明细</button>' if row.get("diffs") else ""
    return (
        f'<tr class="result-row" data-symbol="{_escape(symbol.upper())}" data-source="{_escape(source)}" data-result="{_escape(result)}">'
        f'<td><div class="result-cell"><span class="status status-{_escape(result)}">{_escape(result)}</span>{detail_button}</div></td>'
        f'<td>{_escape(symbol)}</td><td>{_escape(source)}</td>'
        f'{metrics}</tr>'
        f'<tr class="detail-row" hidden><td colspan="21"><div class="detail-content">'
        f'<div class="detail-title"><strong>{_escape(symbol)} / {_escape(source)} · 不一致字段明细</strong>'
        f'<span class="muted">{len(row.get("diffs") or [])} 个字段未通过</span></div>{detail}</div></td></tr>'
    )


def _safu_overview_failure_row(row: dict[str, Any]) -> str:
    return (
        "<tr>"
        f"<td>{_escape(row.get('symbol'))}</td>"
        f"<td>{_escape(row.get('source'))}</td>"
        f"<td><span class=\"status status-{_escape(row.get('result'))}\">{_escape(row.get('result'))}</span></td>"
        f"<td>{_overview_diffs(row.get('diffs') or [])}</td>"
        f"<td>{_escape(row.get('message'))}</td>"
        "</tr>"
    )


def _overview_pair(row: dict[str, Any], field: str) -> str:
    safu = (row.get("safu") or {}).get(field) if isinstance(row.get("safu"), dict) else None
    db = (row.get("db") or {}).get(field) if isinstance(row.get("db"), dict) else None
    mismatch = any(diff.get("field") == field for diff in (row.get("diffs") or []) if isinstance(diff, dict))
    class_name = "pair pair-mismatch" if mismatch else "pair"
    return (
        f"<div class=\"{class_name}\">"
        f"<span>Safu</span><b>{_escape(_format_overview_number(safu, field))}</b>"
        f"<span>DB</span><b>{_escape(_format_overview_number(db, field))}</b>"
        "</div>"
    )


def _overview_diffs_legacy(diffs: list[dict[str, Any]]) -> str:
    if not diffs:
        return "无"
    items = []
    for diff in diffs[:8]:
        field = str(diff.get("field") or "")
        items.append(
            "<div class=\"diff\">"
            f"<strong>{_escape(diff.get('label') or diff.get('field'))}</strong>"
            f"<span>Safu: {_escape(_format_overview_number(diff.get('safu'), field))} / DB: {_escape(_format_overview_number(diff.get('db'), field))} / Diff: {_escape(_format_overview_number(diff.get('diff'), field))}</span>"
            "</div>"
        )
    if len(diffs) > 8:
        items.append(f"<div class=\"diff\"><strong>+{len(diffs) - 8}</strong></div>")
    return f"<div class=\"diffs\">{''.join(items)}</div>"


def _overview_diffs(diffs: list[dict[str, Any]]) -> str:
    if not diffs:
        return '<span class="muted">无</span>'
    items: list[str] = []
    for diff in diffs[:8]:
        field = str(diff.get("field") or "")
        label = diff.get("label") or field
        items.append(
            '<div class="diff">'
            f'<strong>{_escape(label)}</strong>'
            f'<span>Safu: {_escape(_format_overview_number(diff.get("safu"), field))} / '
            f'DB: {_escape(_format_overview_number(diff.get("db"), field))} / '
            f'Diff: {_escape(_format_overview_number(diff.get("diff"), field))}</span></div>'
        )
    if len(diffs) > 8:
        items.append(f'<div class="diff"><strong>另有 {len(diffs) - 8} 项差异</strong></div>')
    return f'<div class="diffs">{"".join(items)}</div>'


def _failure_row(row: dict[str, Any]) -> str:
    message = row["error_message"] or row["notice"] or row["conclusion"]
    return (
        "<tr>"
        f"<td>{_escape(row['login'])}</td>"
        f"<td>{_escape(row['symbol'])}</td>"
        f"<td><span class=\"status status-{_escape(row['status'])}\">{_escape(row['status'])}</span></td>"
        f"<td class=\"num\">{_escape(_format_number(row['max_abs_diff']))}</td>"
        f"<td class=\"num\">{_escape(row['missing_points'])}</td>"
        f"<td>{_escape(message)}</td>"
        "</tr>"
    )


def _metric(label: str, value: Any) -> str:
    return f'<div class="metric"><span>{_escape(label)}</span><strong>{_escape(value)}</strong></div>'


def _row_conclusion(status: str, over_threshold_points: int, missing_points: int, notice: str, error_message: str) -> str:
    if _is_riskhub_no_exact_series(error_message or notice):
        return RISKHUB_NO_EXACT_SERIES_NOTICE
    if error_message:
        return "执行错误"
    if notice:
        return notice
    if status == "FAIL":
        return f"{over_threshold_points} 个X轴时间到达/超过阈值" if over_threshold_points > 0 else "未通过"
    if status == "WARN":
        return "存在缺失点或数量差异"
    if over_threshold_points > 0:
        return f"{over_threshold_points} 个X轴时间到达/超过阈值"
    if missing_points > 0:
        return "存在缺失点"
    return "通过"


def _is_riskhub_no_exact_series(value: Any) -> bool:
    return RISKHUB_NO_EXACT_SERIES_ERROR in str(value or "").lower()


def _login_symbol_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    symbols_by_login: dict[str, set[str]] = {}
    for row in rows:
        login = row["login"]
        if not login or login == "-":
            continue
        symbols_by_login.setdefault(login, set()).add(row["symbol"])
    return {login: len(symbols) for login, symbols in symbols_by_login.items()}


def _symbol_positions(rows: list[dict[str, Any]]) -> dict[str, int]:
    positions: dict[str, int] = {}
    counters: dict[str, int] = {}
    for row in sorted(rows, key=lambda item: (item["login"], item["symbol"], item["target_id"])):
        login = row["login"]
        counters[login] = counters.get(login, 0) + 1
        positions[row["target_id"]] = counters[login]
    return positions


def _status_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "ERROR": 0, "UNKNOWN": 0}
    for row in rows:
        status = row["status"] if row["status"] in counts else "UNKNOWN"
        counts[status] += 1
    return counts


def _status_priority(status: str) -> int:
    return {"ERROR": 4, "FAIL": 3, "WARN": 2, "UNKNOWN": 1, "PASS": 0}.get(status, 1)


def _number(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _number_or_negative(value: Any) -> float:
    number = _number(value)
    return number if number is not None else -1.0


def _int_or_dash(value: Any) -> int | str:
    if value in {None, ""}:
        return "-"
    try:
        return int(value)
    except (TypeError, ValueError):
        return "-"


def _format_number(value: Any) -> str:
    number = _number(value)
    if number is None:
        return "-"
    return f"{number:.4f}".rstrip("0").rstrip(".")


def _format_overview_number(value: Any, field: str) -> str:
    number = _number(value)
    if number is None:
        return "-"
    if field in {"realised_mt", "volume_traded_usd"}:
        return f"{number:.2f}"
    return _format_number(number)


def _jsonish(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return "-"
    return str(value)


def _escape(value: Any) -> str:
    if value is None:
        return "-"
    return html.escape(str(value), quote=True)


def _safe_filename(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"_", "-"} else "_" for char in value)[:120] or "latest"


def _safu_overview_report_filename(result: dict[str, Any]) -> str:
    dimensions = result.get("group_by_labels") or result.get("group_by") or ["symbol"]
    if not isinstance(dimensions, list):
        dimensions = [dimensions]
    dimension_part = "_".join(
        _safe_filename(str(value).strip().lower()).strip("_")
        for value in dimensions
        if str(value).strip()
    ) or "symbol"

    raw_time = str(result.get("finished_at") or result.get("started_at") or "").strip()
    try:
        report_time = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        if report_time.tzinfo is None:
            report_time = report_time.replace(tzinfo=timezone.utc)
        report_time = report_time.astimezone(timezone(timedelta(hours=8)))
    except ValueError:
        report_time = datetime.utcnow() + timedelta(hours=8)
    time_part = report_time.strftime("%Y%m%d_%H%M%S")
    return f"safu_overview_{dimension_part}_{time_part}.html"


def _local_report_dir(module: str) -> Path:
    return LOCAL_REPORT_ROOT / module


def _host_artifact_path(path: Any) -> str:
    container_path = Path(path)
    host_dir = settings.host_artifact_dir
    if not host_dir:
        return str(container_path)
    try:
        relative_path = container_path.relative_to(settings.artifact_dir)
    except ValueError:
        return str(container_path)
    return str(host_dir / relative_path)
