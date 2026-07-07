from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
from typing import Any

import pandas as pd

from risk_data_tests.browser import WebAppBrowserSession
from risk_data_tests.collectors.time_decay import (
    RiskhubTimeDecayCollector,
    SafuriskTimeDecayCollector,
    TimeDecayCapture,
    TimeDecayQuery,
    compare_best_series,
    first_numeric_column,
    normalize_time_key,
)
from risk_data_tests.config import (
    ROOT_DIR,
    get_riskhub_settings,
    get_safurisk_account_settings,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare Safurisk Account Details Trades Time Decay with RiskHub Time Decay.",
    )
    parser.add_argument("--login", default="9900584", help="Account login/user ID.")
    parser.add_argument("--mt", default="53", help="MT server id used by Safurisk account details URL.")
    parser.add_argument("--symbol", required=True, help="Symbol to select in both systems.")
    parser.add_argument(
        "--side",
        action="append",
        help="Optional side to compare. Use multiple --side values, or comma-separated values. Default keeps page default.",
    )
    parser.add_argument(
        "--position",
        action="append",
        help="Optional position to compare. Use multiple --position values, or comma-separated values. Default keeps page default.",
    )
    parser.add_argument(
        "--start-time",
        required=True,
        help="Start time to fill in both systems. Use the same format the page input accepts.",
    )
    parser.add_argument(
        "--end-time",
        required=True,
        help="End time to fill in both systems. Use the same format the page input accepts.",
    )
    parser.add_argument(
        "--artifacts-dir",
        default=str(ROOT_DIR / "artifacts" / "time_decay"),
        help="Directory for screenshots, network JSON, extracted series, and report.",
    )
    parser.add_argument(
        "--observe",
        action="store_true",
        help="Run visibly with slower steps so you can observe the page operations.",
    )
    parser.add_argument(
        "--manual-login",
        action="store_true",
        help="Pause for manual login/MFA when a login page is shown.",
    )
    parser.add_argument(
        "--step-delay-ms",
        type=int,
        default=0,
        help="Delay after key page steps, in milliseconds.",
    )
    parser.add_argument(
        "--tolerance",
        type=float,
        default=0.000001,
        help="Deprecated alias for --abs-diff-threshold when --abs-diff-threshold is not set.",
    )
    parser.add_argument(
        "--abs-diff-threshold",
        type=float,
        default=40.0,
        help="Y-axis absolute difference threshold. Points with |Safurisk - RiskHub| <= this value are normal.",
    )
    parser.add_argument(
        "--max-time-exclusive",
        type=float,
        default=480.0,
        help="Only compare X-axis time values before this value. Default compares points with time < 480.",
    )
    parser.add_argument(
        "--value-column",
        help="Optional normalized value column to compare when both extracted series use the same column name.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    symbols = parse_multi_values([args.symbol])
    sides = [normalize_side_arg(value) for value in parse_multi_values(args.side)] or ["Default"]
    positions = [normalize_position_arg(value) for value in parse_multi_values(args.position)] or ["Default"]
    run_dir = Path(args.artifacts_dir) / f"login_{args.login}_mt_{args.mt}"
    run_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    for symbol in symbols:
        for side in sides:
            for position in positions:
                query = TimeDecayQuery(
                    login=args.login,
                    mt=args.mt,
                    symbol=symbol,
                    side=side,
                    position=position,
                    start_time=args.start_time,
                    end_time=args.end_time,
                )
                print(f"Running {query.symbol} / {query.side} / {query.position} ...")
                results.append(run_single_compare(args=args, query=query, run_dir=run_dir))

    summary_path = run_dir / "summary_report.html"
    write_summary_report(summary_path, results)
    print(f"Summary report: {summary_path}")
    if any(not result["passed"] for result in results):
        raise SystemExit(1)


def run_single_compare(args: argparse.Namespace, query: TimeDecayQuery, run_dir: Path) -> dict[str, Any]:
    artifacts_dir = run_dir / _combo_dir_name(query)
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    safurisk_settings = get_safurisk_account_settings()
    riskhub_settings = get_riskhub_settings()
    if args.observe:
        safurisk_settings = replace(safurisk_settings, headless=False)
        riskhub_settings = replace(riskhub_settings, headless=False)

    step_delay_ms = args.step_delay_ms or (1500 if args.observe else 0)
    manual_login = args.manual_login or args.observe

    safurisk_url = (
        f"{safurisk_settings.base_url}/dashboard/account-details?login={query.login}&mt={query.mt}"
    )
    riskhub_url = f"{riskhub_settings.base_url}/time-decay"

    with WebAppBrowserSession(safurisk_settings) as session:
        page = session.open_ready_page(safurisk_url, manual_login=manual_login)
        safurisk_capture = SafuriskTimeDecayCollector(
            page=page,
            base_url=safurisk_settings.base_url,
            step_delay_ms=step_delay_ms,
        ).capture(query=query, artifacts_dir=artifacts_dir)

    with WebAppBrowserSession(riskhub_settings) as session:
        page = session.open_ready_page(riskhub_url, manual_login=manual_login)
        riskhub_capture = RiskhubTimeDecayCollector(
            page=page,
            base_url=riskhub_settings.base_url,
            step_delay_ms=step_delay_ms,
        ).capture(query=query, artifacts_dir=artifacts_dir)

    diff_path = artifacts_dir / "time_decay_diff.csv"
    abs_diff_threshold = args.abs_diff_threshold if args.abs_diff_threshold is not None else args.tolerance
    passed, compare_message = compare_best_series(
        safurisk_capture.best_series_path,
        riskhub_capture.best_series_path,
        diff_path=diff_path,
        tolerance=abs_diff_threshold,
        value_column=args.value_column,
        max_time_exclusive=args.max_time_exclusive,
    )
    report_path = artifacts_dir / "report.md"
    detailed = write_detailed_time_decay_outputs(
        artifacts_dir=artifacts_dir,
        query=query,
        safurisk_capture=safurisk_capture,
        riskhub_capture=riskhub_capture,
        tolerance=abs_diff_threshold,
        value_column=args.value_column,
        max_time_exclusive=args.max_time_exclusive,
    )
    write_report(
        report_path=report_path,
        query=query,
        safurisk_capture=safurisk_capture,
        riskhub_capture=riskhub_capture,
        passed=passed,
        compare_message=compare_message,
        diff_path=diff_path,
        detailed=detailed,
    )
    write_html_report(
        html_path=artifacts_dir / "report.html",
        query=query,
        passed=passed,
        compare_message=compare_message,
        safurisk_capture=safurisk_capture,
        riskhub_capture=riskhub_capture,
        detailed=detailed,
    )

    print(compare_message)
    print(f"Report: {report_path}")
    print(f"Safurisk screenshot: {safurisk_capture.screenshot_path}")
    print(f"RiskHub screenshot: {riskhub_capture.screenshot_path}")
    return {
        "query": query,
        "passed": passed,
        "message": compare_message,
        "report_path": report_path,
        "html_path": artifacts_dir / "report.html",
        "detailed": detailed,
    }


def write_report(
    report_path: Path,
    query: TimeDecayQuery,
    safurisk_capture: TimeDecayCapture,
    riskhub_capture: TimeDecayCapture,
    passed: bool,
    compare_message: str,
    diff_path: Path,
    detailed: dict[str, Any],
) -> None:
    status = "PASS" if passed else "NEEDS_REVIEW"
    counts = detailed["counts"]
    summary = detailed["summary"]
    filters = detailed["filters"]
    lines = [
        f"# Time Decay Compare: {status}",
        "",
        f"- login: `{query.login}`",
        f"- mt: `{query.mt}`",
        f"- symbol: `{query.symbol}`",
        f"- side: `{query.side}`",
        f"- position: `{query.position}`",
        f"- start_time: `{query.start_time}`",
        f"- end_time: `{query.end_time}`",
        f"- result: {compare_message}",
        f"- Safurisk chart trade count: `{counts['safurisk_count']}`",
        f"- Safurisk `{query.symbol}` trade count: `{counts['safurisk_symbol_count']}`",
        f"- RiskHub selected trade count: `{counts['riskhub_count']}`",
        f"- Trade count diff: `{counts['count_diff']}`",
        f"- X-axis points compared: `{summary['points_compared']}`",
        f"- X-axis time filter: `< {summary['max_time_exclusive']}`",
        f"- MAE: `{summary['mae']}`",
        f"- Y-axis abs diff threshold: `{summary['abs_diff_threshold']}`",
        f"- Normal points within threshold: `{summary['normal_points']}`",
        f"- Abnormal points over threshold: `{summary['abnormal_points']}`",
        f"- Max absolute DPM diff: `{summary['max_abs_diff']}`",
        "",
        "## Page Filters",
        "",
        f"- Safurisk visible dates: `{filters['safurisk_dates']}`",
        f"- RiskHub visible dates: `{filters['riskhub_dates']}`",
        f"- Safurisk visible selects: `{filters['safurisk_visible_selects']}`",
        f"- RiskHub visible selects: `{filters['riskhub_visible_selects']}`",
        f"- Safurisk filters JSON: `{safurisk_capture.filters_path}`",
        f"- RiskHub filters JSON: `{riskhub_capture.filters_path}`",
        "",
        "## Screenshots",
        "",
        f"- Safurisk: `{safurisk_capture.screenshot_path}`",
        f"- RiskHub: `{riskhub_capture.screenshot_path}`",
        "",
        "## Captured Data",
        "",
        f"- Safurisk responses: `{safurisk_capture.responses_path}`",
        f"- RiskHub responses: `{riskhub_capture.responses_path}`",
        f"- Safurisk best series: `{safurisk_capture.best_series_path}`",
        f"- RiskHub best series: `{riskhub_capture.best_series_path}`",
        f"- Diff: `{diff_path}`",
        f"- Full X-Y DPM comparison: `{detailed['all_points_path']}`",
        f"- DPM mismatches only: `{detailed['mismatch_path']}`",
        f"- Summary JSON: `{detailed['summary_path']}`",
        f"- HTML report: `{report_path.with_suffix('.html')}`",
        "",
        "## Top DPM Comparison",
        "",
        "Top points by absolute DPM difference across all compared X-axis points.",
        "",
        detailed["top_dpm_markdown"],
        "",
        "## DPM Mismatches",
        "",
        detailed["top_mismatches_markdown"],
        "",
        "If the best series is not the intended Time Decay K-line data, inspect the candidate CSV files",
        "under each `series_candidates` directory and rerun with `--value-column` after confirming the",
        "correct shared numeric field.",
        "",
    ]
    report_path.write_text("\n".join(lines), encoding="utf-8")


def write_detailed_time_decay_outputs(
    artifacts_dir: Path,
    query: TimeDecayQuery,
    safurisk_capture: TimeDecayCapture,
    riskhub_capture: TimeDecayCapture,
    tolerance: float,
    value_column: str | None,
    max_time_exclusive: float | None,
) -> dict[str, Any]:
    all_points_path = artifacts_dir / "time_decay_xy_all.csv"
    mismatch_path = artifacts_dir / "time_decay_xy_mismatches.csv"
    summary_path = artifacts_dir / "time_decay_summary.json"

    safurisk_series = load_series(
        safurisk_capture.best_series_path,
        preferred=value_column,
        system="safurisk",
    )
    riskhub_series = load_series(
        riskhub_capture.best_series_path,
        preferred=value_column,
        system="riskhub",
    )

    safurisk_counts = extract_trade_counts(safurisk_capture.responses_path, query.symbol, "safurisk")
    riskhub_counts = extract_trade_counts(riskhub_capture.responses_path, query.symbol, "riskhub")
    filters = {
        "safurisk": read_filters(safurisk_capture.filters_path),
        "riskhub": read_filters(riskhub_capture.filters_path),
    }

    merged = safurisk_series.merge(riskhub_series, on="time", how="outer", indicator=True)
    merged["diff"] = merged["safurisk_dpm"] - merged["riskhub_dpm"]
    merged["abs_diff"] = merged["diff"].abs()
    merged["time_sort"] = merged["time"].map(time_sort_key)
    if max_time_exclusive is not None:
        merged = merged[merged["time_sort"] < max_time_exclusive].copy()
    matched_mask = merged["_merge"] == "both"
    merged["status"] = "normal"
    merged.loc[merged["_merge"] == "left_only", "status"] = "missing_in_riskhub"
    merged.loc[merged["_merge"] == "right_only", "status"] = "missing_in_safurisk"
    merged.loc[matched_mask & (merged["abs_diff"] > tolerance), "status"] = "abnormal_diff"
    merged = merged.sort_values(by="time_sort", kind="stable").drop(columns=["time_sort"])

    mismatches = merged[merged["status"] != "normal"].copy()
    all_points_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(all_points_path, index=False, encoding="utf-8-sig")
    mismatches.to_csv(mismatch_path, index=False, encoding="utf-8-sig")

    max_abs_diff = None
    if merged["abs_diff"].notna().any():
        max_abs_diff = float(merged["abs_diff"].max())
    mae = None
    if merged.loc[matched_mask, "abs_diff"].notna().any():
        mae = float(merged.loc[matched_mask, "abs_diff"].mean())

    counts = {
        "safurisk_count": safurisk_counts.get("count"),
        "safurisk_count_label": safurisk_counts.get("label"),
        "safurisk_symbol_count": safurisk_counts.get("symbol_count"),
        "safurisk_average_count": safurisk_counts.get("average_count"),
        "riskhub_count": riskhub_counts.get("count"),
        "riskhub_count_label": riskhub_counts.get("label"),
        "count_diff": _count_diff(safurisk_counts.get("count"), riskhub_counts.get("count")),
        "safurisk_count_source": safurisk_counts.get("source"),
        "riskhub_count_source": riskhub_counts.get("source"),
    }
    summary = {
        "login": query.login,
        "mt": query.mt,
        "symbol": query.symbol,
        "side": query.side,
        "position": query.position,
        "start_time": query.start_time,
        "end_time": query.end_time,
        "points_compared": int(len(merged)),
        "matching_points": int((merged["status"] == "normal").sum()),
        "mismatched_points": int(len(mismatches)),
        "normal_points": int((merged["status"] == "normal").sum()),
        "abnormal_points": int((merged["status"] == "abnormal_diff").sum()),
        "missing_in_safurisk": int((merged["status"] == "missing_in_safurisk").sum()),
        "missing_in_riskhub": int((merged["status"] == "missing_in_riskhub").sum()),
        "dpm_mismatch": int((merged["status"] == "abnormal_diff").sum()),
        "max_abs_diff": max_abs_diff,
        "mae": mae,
        "abs_diff_threshold": tolerance,
        "max_time_exclusive": max_time_exclusive,
        "tolerance": tolerance,
    }
    summary_payload = {"counts": counts, "summary": summary}
    summary_path.write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    top_dpm = merged.sort_values(by="abs_diff", ascending=False, na_position="last").head(15)
    top_dpm_markdown = dataframe_to_markdown(
        top_dpm[["time", "safurisk_dpm", "riskhub_dpm", "diff", "abs_diff", "status"]],
        empty_message="No compared DPM points.",
    )
    top_mismatches = mismatches.sort_values(by="abs_diff", ascending=False, na_position="last").head(15)
    top_mismatches_markdown = dataframe_to_markdown(
        top_mismatches[["time", "safurisk_dpm", "riskhub_dpm", "diff", "abs_diff", "status"]],
        empty_message="No mismatches.",
    )

    return {
        "counts": counts,
        "summary": summary,
        "filters": {
            "safurisk_dates": filters["safurisk"].get("dates", []),
            "riskhub_dates": filters["riskhub"].get("dates", []),
            "safurisk_visible_inputs": filters["safurisk"].get("visible_inputs", []),
            "riskhub_visible_inputs": filters["riskhub"].get("visible_inputs", []),
            "safurisk_visible_selects": filters["safurisk"].get("visible_selects", []),
            "riskhub_visible_selects": filters["riskhub"].get("visible_selects", []),
        },
        "all_points_path": all_points_path,
        "mismatch_path": mismatch_path,
        "summary_path": summary_path,
        "top_dpm": top_dpm,
        "top_dpm_markdown": top_dpm_markdown,
        "top_mismatches": top_mismatches,
        "top_mismatches_markdown": top_mismatches_markdown,
    }


def read_filters(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_series(path: Path | None, preferred: str | None, system: str) -> pd.DataFrame:
    system_column = f"{system}_dpm"
    if path is None:
        return pd.DataFrame(columns=["time", system_column])
    df = pd.read_csv(path)
    df.columns = [str(column).strip().lower() for column in df.columns]
    time_column = next((column for column in df.columns if "time" in column), None)
    if time_column is None:
        raise ValueError(f"Series file has no time column: {path}")

    value_column = None
    if preferred and preferred in df.columns:
        value_column = preferred
    elif "value" in df.columns:
        value_column = "value"
    elif "average" in df.columns:
        value_column = "average"
    else:
        value_column = first_numeric_column(df)
    if value_column is None:
        raise ValueError(f"Series file has no numeric DPM column: {path}")

    result = pd.DataFrame(
        {
            "time": df[time_column].map(normalize_time_key),
            system_column: pd.to_numeric(df[value_column], errors="coerce"),
        }
    )
    return result.drop_duplicates(subset=["time"], keep="first")


def extract_trade_counts(responses_path: Path, symbol: str, system: str) -> dict[str, Any]:
    if not responses_path.exists():
        return {"count": None, "source": "responses_missing"}
    responses = json.loads(responses_path.read_text(encoding="utf-8"))

    if system == "safurisk":
        for response in reversed(responses):
            url = response.get("url", "")
            payload = response.get("json")
            if (
                "client-financials/time-decay" not in url
                or "client-financials/time-decay/symbols" in url
                or not isinstance(payload, dict)
            ):
                continue
            data = payload.get("data")
            if not isinstance(data, dict):
                continue
            symbol_count = None
            average_count = None
            for series in data.get("series", []):
                if not isinstance(series, dict):
                    continue
                name = str(series.get("name"))
                if name.upper() == symbol.upper():
                    symbol_count = series.get("count")
                if name.lower() == "average":
                    average_count = series.get("count")
            if average_count is not None or symbol_count is not None:
                return {
                    "count": symbol_count if symbol_count is not None else average_count,
                    "label": symbol if symbol_count is not None else "Average",
                    "symbol_count": symbol_count,
                    "average_count": average_count,
                    "source": url,
                }

    if system == "riskhub":
        for response in reversed(responses):
            url = response.get("url", "")
            payload = response.get("json")
            if "trades-count" in url and isinstance(payload, dict):
                return {"count": payload.get("total_count"), "label": "selected", "source": url}
        for response in reversed(responses):
            url = response.get("url", "")
            payload = response.get("json")
            if "symbol-by-login-server" not in url or not isinstance(payload, list):
                continue
            for row in payload:
                if isinstance(row, dict) and str(row.get("symbol")).upper() == symbol.upper():
                    return {"count": row.get("count"), "label": symbol, "source": url}

    return {"count": None, "source": "not_found"}


def _count_diff(left: Any, right: Any) -> int | None:
    try:
        if left is None or right is None:
            return None
        return int(left) - int(right)
    except Exception:
        return None


def time_sort_key(value: object) -> float:
    text = normalize_time_key(value)
    try:
        return float(text)
    except ValueError:
        return float("inf")


def dataframe_to_markdown(df: pd.DataFrame, empty_message: str = "No rows.") -> str:
    if df.empty:
        return empty_message
    headers = list(df.columns)
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for _, row in df.iterrows():
        values = [format_report_value(row.get(column)) for column in headers]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def format_report_value(value: Any) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def write_html_report(
    html_path: Path,
    query: TimeDecayQuery,
    passed: bool,
    compare_message: str,
    safurisk_capture: TimeDecayCapture,
    riskhub_capture: TimeDecayCapture,
    detailed: dict[str, Any],
) -> None:
    counts = detailed["counts"]
    summary = detailed["summary"]
    filters = detailed["filters"]
    top_dpm = detailed["top_dpm"][
        ["time", "safurisk_dpm", "riskhub_dpm", "diff", "abs_diff", "status"]
    ].copy()
    top_dpm_html = top_dpm.to_html(index=False, classes="data-table", float_format=lambda value: f"{value:.6f}")
    top_mismatches = detailed["top_mismatches"][
        ["time", "safurisk_dpm", "riskhub_dpm", "diff", "abs_diff", "status"]
    ].copy()
    top_mismatches_html = (
        "<p>No mismatches.</p>"
        if top_mismatches.empty
        else top_mismatches.to_html(index=False, classes="data-table", float_format=lambda value: f"{value:.6f}")
    )
    status = "PASS" if passed else "NEEDS REVIEW"
    html_dir = html_path.parent
    safurisk_image = safurisk_capture.screenshot_path.relative_to(html_dir).as_posix()
    riskhub_image = riskhub_capture.screenshot_path.relative_to(html_dir).as_posix()
    html = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Time Decay Compare Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #17212b; }}
    h1 {{ margin-bottom: 8px; }}
    .status {{ display: inline-block; padding: 4px 8px; border-radius: 4px; background: #fff3cd; color: #7a4d00; }}
    .grid {{ display: grid; grid-template-columns: repeat(4, minmax(160px, 1fr)); gap: 12px; margin: 16px 0; }}
    .metric {{ border: 1px solid #ddd; padding: 12px; border-radius: 6px; background: #fafafa; }}
    .metric-label {{ color: #667; font-size: 12px; }}
    .metric-value {{ font-size: 22px; font-weight: 700; margin-top: 6px; }}
    .screens {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    .screens img {{ width: 100%; border: 1px solid #ddd; }}
    .data-table {{ border-collapse: collapse; width: 100%; margin-top: 12px; }}
    .data-table th, .data-table td {{ border: 1px solid #ddd; padding: 6px 8px; text-align: right; }}
    .data-table th:first-child, .data-table td:first-child, .data-table td:last-child {{ text-align: left; }}
    code {{ background: #f5f5f5; padding: 1px 4px; }}
  </style>
</head>
<body>
  <h1>Time Decay Compare Report <span class="status">{status}</span></h1>
  <p>{compare_message}</p>
  <p>login=<code>{query.login}</code>, mt=<code>{query.mt}</code>, symbol=<code>{query.symbol}</code>,
     side=<code>{query.side}</code>, position=<code>{query.position}</code>,
     time=<code>{query.start_time}</code> to <code>{query.end_time}</code></p>
  <div class="grid">
    <div class="metric"><div class="metric-label">Safurisk chart trades ({counts['safurisk_count_label']})</div><div class="metric-value">{counts['safurisk_count']}</div></div>
    <div class="metric"><div class="metric-label">RiskHub selected trades</div><div class="metric-value">{counts['riskhub_count']}</div></div>
    <div class="metric"><div class="metric-label">Trade count diff</div><div class="metric-value">{counts['count_diff']}</div></div>
    <div class="metric"><div class="metric-label">MAE before {format_report_value(summary['max_time_exclusive'])}</div><div class="metric-value">{format_report_value(summary['mae'])}</div></div>
    <div class="metric"><div class="metric-label">Compared X-axis points</div><div class="metric-value">{summary['points_compared']}</div></div>
    <div class="metric"><div class="metric-label">Normal points <= {format_report_value(summary['abs_diff_threshold'])}</div><div class="metric-value">{summary['normal_points']}</div></div>
    <div class="metric"><div class="metric-label">Abnormal points > {format_report_value(summary['abs_diff_threshold'])}</div><div class="metric-value">{summary['abnormal_points']}</div></div>
    <div class="metric"><div class="metric-label">Max abs DPM diff</div><div class="metric-value">{format_report_value(summary['max_abs_diff'])}</div></div>
  </div>
  <h2>Page Filters</h2>
  <table class="data-table">
    <thead><tr><th>System</th><th>Visible dates</th><th>Visible selects</th><th>Visible inputs</th></tr></thead>
    <tbody>
      <tr><td>Safurisk</td><td>{filters['safurisk_dates']}</td><td>{filters['safurisk_visible_selects']}</td><td>{filters['safurisk_visible_inputs']}</td></tr>
      <tr><td>RiskHub</td><td>{filters['riskhub_dates']}</td><td>{filters['riskhub_visible_selects']}</td><td>{filters['riskhub_visible_inputs']}</td></tr>
    </tbody>
  </table>
  <h2>Top DPM Comparison</h2>
  <p>Top points by absolute DPM difference across all compared X-axis points.</p>
  {top_dpm_html}
  <h2>DPM Mismatches</h2>
  {top_mismatches_html}
  <h2>Screenshots</h2>
  <div class="screens">
    <div><h3>Safurisk</h3><img src="{safurisk_image}"></div>
    <div><h3>RiskHub</h3><img src="{riskhub_image}"></div>
  </div>
  <h2>Artifacts</h2>
  <ul>
    <li>Full X-Y comparison: <code>{detailed['all_points_path']}</code></li>
    <li>Mismatches only: <code>{detailed['mismatch_path']}</code></li>
    <li>Summary JSON: <code>{detailed['summary_path']}</code></li>
  </ul>
</body>
</html>
"""
    html_path.write_text(html, encoding="utf-8")


def _safe(value: str) -> str:
    return "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)


def parse_multi_values(values: list[str] | None) -> list[str]:
    if not values:
        return []
    parsed: list[str] = []
    for value in values:
        parsed.extend(part.strip() for part in value.split(",") if part.strip())
    return parsed


def _combo_dir_name(query: TimeDecayQuery) -> str:
    if query.side == "Default" and query.position == "Default":
        return f"{_safe(query.symbol)}_default"
    return "_".join(
        [
            _safe(query.symbol),
            _safe(query.side.lower()),
            _safe(query.position.lower()),
        ]
    )


def write_summary_report(summary_path: Path, results: list[dict[str, Any]]) -> None:
    rows = []
    for result in results:
        query: TimeDecayQuery = result["query"]
        detailed = result["detailed"]
        counts = detailed["counts"]
        summary = detailed["summary"]
        rows.append(
            {
                "symbol": query.symbol,
                "side": query.side,
                "position": query.position,
                "status": "PASS" if result["passed"] else "NEEDS REVIEW",
                "safurisk_count": counts.get("safurisk_count"),
                "riskhub_count": counts.get("riskhub_count"),
                "count_diff": counts.get("count_diff"),
                "max_time_exclusive": summary.get("max_time_exclusive"),
                "mae": summary.get("mae"),
                "normal_points": summary.get("normal_points"),
                "abnormal_points": summary.get("abnormal_points"),
                "max_abs_diff": summary.get("max_abs_diff"),
                "report": result["html_path"].name,
                "report_path": result["html_path"],
            }
        )

    rows_path = summary_path.with_name("summary_results.csv")
    pd.DataFrame(rows).to_csv(rows_path, index=False, encoding="utf-8-sig")

    html_rows = []
    for row in rows:
        relative_report = Path(row["report_path"]).relative_to(summary_path.parent).as_posix()
        html_rows.append(
            "<tr>"
            f"<td>{row['symbol']}</td>"
            f"<td>{row['side']}</td>"
            f"<td>{row['position']}</td>"
            f"<td>{row['status']}</td>"
            f"<td>{row['safurisk_count']}</td>"
            f"<td>{row['riskhub_count']}</td>"
            f"<td>{row['count_diff']}</td>"
            f"<td>{format_report_value(row['max_time_exclusive'])}</td>"
            f"<td>{format_report_value(row['mae'])}</td>"
            f"<td>{row['normal_points']}</td>"
            f"<td>{row['abnormal_points']}</td>"
            f"<td>{format_report_value(row['max_abs_diff'])}</td>"
            f"<td><a href=\"{relative_report}\">open</a></td>"
            "</tr>"
        )

    html = f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Time Decay Summary Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #17212b; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
    th {{ background: #f5f5f5; }}
  </style>
</head>
<body>
  <h1>Time Decay Summary Report</h1>
  <p>Each row is one strongly matched filter combination across Safurisk and RiskHub.</p>
  <table>
    <thead>
      <tr>
        <th>Symbol</th><th>Side</th><th>Position</th><th>Status</th>
        <th>Safurisk Count</th><th>RiskHub Count</th><th>Count Diff</th>
        <th>Time &lt;</th><th>MAE</th><th>Normal Points</th><th>Abnormal Points</th><th>Max Abs Diff</th><th>Report</th>
      </tr>
    </thead>
    <tbody>
      {''.join(html_rows)}
    </tbody>
  </table>
  <p>CSV summary: <code>{rows_path.name}</code></p>
</body>
</html>
"""
    summary_path.write_text(html, encoding="utf-8")


def normalize_side_arg(side: str) -> str:
    normalized = side.strip().lower()
    if normalized in {"default", "all", "buy & sell", "buy and sell", "买入和卖出"}:
        return "Default"
    if normalized in {"buy", "买入"}:
        return "Buy"
    if normalized in {"sell", "卖出"}:
        return "Sell"
    raise ValueError(f"Unsupported side: {side}")


def normalize_position_arg(position: str) -> str:
    normalized = position.strip().lower()
    if normalized in {"default", "all", "open & close", "open and close", "close & open", "close and open", "开仓和平仓"}:
        return "Default"
    if normalized in {"open", "开仓"}:
        return "Open"
    if normalized in {"close", "平仓"}:
        return "Close"
    raise ValueError(f"Unsupported position: {position}")


if __name__ == "__main__":
    main()
