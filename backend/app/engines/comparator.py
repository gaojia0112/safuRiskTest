from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.engines.normalizer import NormalizedSeries


@dataclass
class CompareDetail:
    target_id: str
    time: int
    left_value: float | None
    right_value: float | None
    diff: float | None
    abs_diff: float | None
    status: str
    severity: str
    flags: list[str] = field(default_factory=list)


@dataclass
class CompareResult:
    status: str
    details: list[CompareDetail]
    summary: dict[str, Any]


def compare_time_series(
    left: NormalizedSeries,
    right: NormalizedSeries,
    rule: dict[str, Any],
) -> CompareResult:
    min_time, max_time, max_exclusive = _time_window(rule)
    threshold = float((rule.get("thresholds") or {}).get("abs_diff_normal_lte", 40))
    extreme_abs = float((rule.get("anomaly_flags") or {}).get("extreme_abs_value_gte", 1000))
    baseline_time = int((rule.get("anomaly_flags") or {}).get("baseline_time", 0))
    missing_policy = rule.get("missing_policy") or {}
    missing_point_status = str(missing_policy.get("missing_point_status") or "WARN").upper()
    count_policy = rule.get("count_policy") or {}
    count_mismatch_status = str(count_policy.get("status") or "report_only").lower()

    left_points = {point.time: point.value for point in left.points if _time_in_window(point.time, min_time, max_time, max_exclusive)}
    right_points = {point.time: point.value for point in right.points if _time_in_window(point.time, min_time, max_time, max_exclusive)}
    all_times = sorted(set(left_points) | set(right_points))
    common_times = sorted(set(left_points) & set(right_points))

    details: list[CompareDetail] = []
    abnormal_times: list[int] = []
    missing_points = 0
    max_abs_diff = 0.0

    for time_value in all_times:
        if time_value not in left_points:
            missing_points += 1
            details.append(
                CompareDetail(
                    target_id=left.target_id,
                    time=time_value,
                    left_value=None,
                    right_value=right_points[time_value],
                    diff=None,
                    abs_diff=None,
                    status="missing_in_safurisk",
                    severity="P3",
                    flags=["missing_point"],
                )
            )
            continue
        if time_value not in right_points:
            missing_points += 1
            details.append(
                CompareDetail(
                    target_id=left.target_id,
                    time=time_value,
                    left_value=left_points[time_value],
                    right_value=None,
                    diff=None,
                    abs_diff=None,
                    status="missing_in_riskhub",
                    severity="P3",
                    flags=["missing_point"],
                )
            )
            continue

        left_value = left_points[time_value]
        right_value = right_points[time_value]
        diff = left_value - right_value
        abs_diff = abs(diff)
        max_abs_diff = max(max_abs_diff, abs_diff)
        flags: list[str] = []
        if abs(left_value) >= extreme_abs and abs(right_value) >= extreme_abs:
            flags.append("shared_extreme")
        elif abs(left_value) >= extreme_abs or abs(right_value) >= extreme_abs:
            flags.append("single_side_extreme")
        if time_value == baseline_time and abs_diff >= threshold:
            flags.append("baseline_shift")
        if left_value * right_value < 0 and abs_diff >= threshold:
            flags.append("sign_reversal")

        status = "normal" if abs_diff < threshold else "abnormal"
        severity = "OK" if status == "normal" else "P2"
        if status == "abnormal":
            abnormal_times.append(time_value)
        details.append(
            CompareDetail(
                target_id=left.target_id,
                time=time_value,
                left_value=left_value,
                right_value=right_value,
                diff=diff,
                abs_diff=abs_diff,
                status=status,
                severity=severity,
                flags=flags,
            )
        )

    consecutive = _consecutive_values_by_axis(common_times, abnormal_times)
    for detail in details:
        if detail.time in consecutive and detail.status == "abnormal":
            detail.flags.append("consecutive_abnormal")

    status_by_time = {detail.time: detail.status for detail in details if detail.time in common_times}
    for index, time_value in enumerate(common_times):
        if status_by_time.get(time_value) != "abnormal":
            continue
        previous_status = status_by_time.get(common_times[index - 1]) if index > 0 else None
        next_status = status_by_time.get(common_times[index + 1]) if index < len(common_times) - 1 else None
        if previous_status in {None, "normal"} and next_status in {None, "normal"}:
            for detail in details:
                if detail.time == time_value and detail.status == "abnormal":
                    detail.flags.append("isolated_spike")
                    break

    count_mismatch = (
        left.source_count is not None
        and right.source_count is not None
        and left.source_count != right.source_count
    )
    if count_mismatch:
        count_severity = "OK"
        if count_mismatch_status == "warn":
            count_severity = "P3"
        elif count_mismatch_status == "fail":
            count_severity = "P2"
        details.append(
            CompareDetail(
                target_id=left.target_id,
                time=-999999,
                left_value=float(left.source_count or 0),
                right_value=float(right.source_count or 0),
                diff=float((left.source_count or 0) - (right.source_count or 0)),
                abs_diff=abs(float((left.source_count or 0) - (right.source_count or 0))),
                status="count_mismatch",
                severity=count_severity,
                flags=["count_mismatch", f"count_policy:{count_mismatch_status}"],
            )
        )

    if not common_times:
        status = "FAIL"
    elif abnormal_times:
        status = "FAIL"
    elif missing_points and missing_point_status == "FAIL":
        status = "FAIL"
    elif count_mismatch and count_mismatch_status == "fail":
        status = "FAIL"
    elif missing_points and missing_point_status == "WARN":
        status = "WARN"
    elif count_mismatch and count_mismatch_status == "warn":
        status = "WARN"
    else:
        status = "PASS"

    summary = {
        "target_id": left.target_id,
        "login": left.login,
        "symbol": left.symbol,
        "left_system": left.system,
        "right_system": right.system,
        "left_count": left.source_count,
        "right_count": right.source_count,
        "left_points_in_window": len(left_points),
        "right_points_in_window": len(right_points),
        "common_points": len(common_times),
        "compared_points": len(common_times),
        "comparison_basis": "same_time_points_only",
        "missing_points": missing_points,
        "abnormal_points": len(abnormal_times),
        "max_abs_diff": max_abs_diff if common_times else None,
        "threshold": threshold,
        "window": {"min": min_time, "max": max_time, "max_exclusive": max_exclusive},
        "count_mismatch": count_mismatch,
        "count_mismatch_policy": count_mismatch_status,
        "missing_point_policy": missing_point_status,
    }
    return CompareResult(status=status, details=details, summary=summary)


def _time_window(rule: dict[str, Any]) -> tuple[int, int, bool]:
    window = rule.get("window") or {}
    min_time = int(window.get("min_time_inclusive", -30))
    if "max_time_exclusive" in window:
        return min_time, int(window.get("max_time_exclusive", 480)), True
    return min_time, int(window.get("max_time_inclusive", 480)), False


def _time_in_window(time_value: int, min_time: int, max_time: int, max_exclusive: bool) -> bool:
    if time_value < min_time:
        return False
    return time_value < max_time if max_exclusive else time_value <= max_time


def compare_keyed_records(
    left_records: list[dict[str, Any]],
    right_records: list[dict[str, Any]],
    rule: dict[str, Any],
    target_id: str,
) -> CompareResult:
    primary_key = [str(key) for key in rule.get("primary_key") or []]
    value_fields = [str(field) for field in rule.get("value_fields") or []]
    thresholds = rule.get("thresholds") or {}
    abs_threshold = float(thresholds.get("abs_diff_normal_lte", 0))
    relative_threshold = thresholds.get("relative_diff_normal_lte")
    relative_threshold_value = float(relative_threshold) if relative_threshold is not None else None
    missing_policy = rule.get("missing_policy") or {}
    missing_row_status = str(missing_policy.get("missing_row_status") or "FAIL").upper()

    if not primary_key:
        raise ValueError("keyed comparison requires primary_key")
    if not value_fields:
        raise ValueError("keyed comparison requires value_fields")

    left_by_key = {_row_key(record, primary_key): record for record in left_records}
    right_by_key = {_row_key(record, primary_key): record for record in right_records}
    all_keys = sorted(set(left_by_key) | set(right_by_key), key=lambda item: "|".join(item))

    details: list[CompareDetail] = []
    abnormal_points = 0
    missing_rows = 0
    max_abs_diff: float | None = None

    for key in all_keys:
        left_record = left_by_key.get(key)
        right_record = right_by_key.get(key)
        flags = [f"key:{_format_key(primary_key, key)}"]
        if left_record is None:
            missing_rows += 1
            details.append(
                CompareDetail(
                    target_id=target_id,
                    time=-999999,
                    left_value=None,
                    right_value=None,
                    diff=None,
                    abs_diff=None,
                    status="missing_in_left",
                    severity="P2" if missing_row_status == "FAIL" else "P3",
                    flags=[*flags, "missing_row"],
                )
            )
            continue
        if right_record is None:
            missing_rows += 1
            details.append(
                CompareDetail(
                    target_id=target_id,
                    time=-999999,
                    left_value=None,
                    right_value=None,
                    diff=None,
                    abs_diff=None,
                    status="missing_in_right",
                    severity="P2" if missing_row_status == "FAIL" else "P3",
                    flags=[*flags, "missing_row"],
                )
            )
            continue

        for field in value_fields:
            left_value = _number_or_none(left_record.get(field))
            right_value = _number_or_none(right_record.get(field))
            field_flags = [*flags, f"field:{field}"]
            if left_value is None or right_value is None:
                missing_rows += 1
                details.append(
                    CompareDetail(
                        target_id=target_id,
                        time=-999999,
                        left_value=left_value,
                        right_value=right_value,
                        diff=None,
                        abs_diff=None,
                        status="missing_value",
                        severity="P3",
                        flags=[*field_flags, "missing_value"],
                    )
                )
                continue

            diff = left_value - right_value
            abs_diff = abs(diff)
            max_abs_diff = abs_diff if max_abs_diff is None else max(max_abs_diff, abs_diff)
            relative_diff = _relative_diff(abs_diff, left_value, right_value)
            within_abs = abs_diff <= abs_threshold
            within_relative = relative_threshold_value is not None and relative_diff <= relative_threshold_value
            normal = within_abs or within_relative
            if not normal:
                abnormal_points += 1
                if relative_threshold_value is not None:
                    field_flags.append(f"relative_diff:{relative_diff:.8f}")

            details.append(
                CompareDetail(
                    target_id=target_id,
                    time=-999999,
                    left_value=left_value,
                    right_value=right_value,
                    diff=diff,
                    abs_diff=abs_diff,
                    status="normal" if normal else "abnormal",
                    severity="OK" if normal else "P2",
                    flags=field_flags,
                )
            )

    if abnormal_points:
        status = "FAIL"
    elif missing_rows and missing_row_status == "FAIL":
        status = "FAIL"
    elif missing_rows:
        status = "WARN"
    else:
        status = "PASS"

    common_keys = sorted(set(left_by_key) & set(right_by_key), key=lambda item: "|".join(item))
    summary = {
        "target_id": target_id,
        "left_rows": len(left_records),
        "right_rows": len(right_records),
        "common_rows": len(common_keys),
        "missing_points": missing_rows,
        "missing_rows": missing_rows,
        "abnormal_points": abnormal_points,
        "field_diffs": abnormal_points,
        "max_abs_diff": max_abs_diff,
        "threshold": abs_threshold,
        "relative_threshold": relative_threshold_value,
        "primary_key": primary_key,
        "value_fields": value_fields,
    }
    return CompareResult(status=status, details=details, summary=summary)


def _consecutive_values_by_axis(axis: list[int], values: list[int]) -> set[int]:
    value_set = set(values)
    if len(value_set) < 2:
        return set()
    result: set[int] = set()
    run: list[int] = []
    for time_value in axis:
        if time_value in value_set:
            run.append(time_value)
        else:
            if len(run) >= 2:
                result.update(run)
            run = []
    if len(run) >= 2:
        result.update(run)
    return result


def _status_for_time(details: list[CompareDetail], time_value: int) -> str | None:
    for detail in details:
        if detail.time == time_value:
            return detail.status
    return None


def _row_key(record: dict[str, Any], primary_key: list[str]) -> tuple[str, ...]:
    return tuple(str(record.get(key, "")) for key in primary_key)


def _format_key(primary_key: list[str], values: tuple[str, ...]) -> str:
    return ",".join(f"{key}={value}" for key, value in zip(primary_key, values))


def _number_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _relative_diff(abs_diff: float, left_value: float, right_value: float) -> float:
    denominator = max(abs(left_value), abs(right_value), 1.0)
    return abs_diff / denominator
