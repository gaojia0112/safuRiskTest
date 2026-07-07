from __future__ import annotations

import sys
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.engines.comparator import compare_time_series  # noqa: E402
from app.engines.normalizer import (  # noqa: E402
    NormalizedSeries,
    TimeSeriesPoint,
    normalize_riskhub_time_decay,
    normalize_safurisk_time_decay,
)


TARGET = {
    "target_id": "time_decay_9900584_53_4_GBPUSD",
    "login": "9900584",
    "safurisk_mt": 53,
    "riskhub_server_id": 4,
    "symbol": "GBPUSD",
}

RULE = {
    "window": {"min_time_inclusive": -30, "max_time_inclusive": 480},
    "thresholds": {"abs_diff_normal_lte": 40},
    "missing_policy": {"missing_point_status": "WARN"},
    "count_policy": {"status": "report_only"},
}


def test_time_decay_compares_same_time_points_only() -> None:
    safurisk_response = {
        "x_axis": ["-30s", "0s", "480s", "540s"],
        "data": {
            "average": [-10.0, 0.0, 12.0, 20.0],
            "all": [{"ticket": 1}, {"ticket": 2}],
        },
        "_symbols": [{"symbol": "GBPUSD", "count": 27}],
    }
    riskhub_response = {
        "code": 200,
        "message": "success",
        "data": {
            "series": [
                {
                    "name": "GBPUSD",
                    "count": 88,
                    "data": [
                        {"time": -30, "value": -12.0},
                        {"time": 0, "value": 1.0},
                        {"time": 540, "value": 20.0},
                    ],
                }
            ]
        },
    }

    left = normalize_safurisk_time_decay(safurisk_response, TARGET)
    right = normalize_riskhub_time_decay(riskhub_response, TARGET)
    result = compare_time_series(left, right, RULE)

    assert result.status == "WARN"
    assert result.summary["comparison_basis"] == "same_time_points_only"
    assert result.summary["compared_points"] == 2
    assert result.summary["missing_points"] == 1
    assert result.summary["max_abs_diff"] == 2.0
    assert [detail.time for detail in result.details if detail.status == "missing_in_riskhub"] == [480]


def test_time_decay_count_mismatch_is_report_only() -> None:
    left = NormalizedSeries(
        system="safurisk",
        dataset="safurisk_time_decay_curve",
        target_id="target",
        login="9900584",
        server="53",
        symbol="GBPUSD",
        source_count=15,
        points=[TimeSeriesPoint(-30, 1.0), TimeSeriesPoint(0, 2.0)],
        metadata={},
    )
    right = NormalizedSeries(
        system="riskhub",
        dataset="riskhub_time_decay_curve",
        target_id="target",
        login="9900584",
        server="4",
        symbol="GBPUSD",
        source_count=27,
        points=[TimeSeriesPoint(-30, 1.0), TimeSeriesPoint(0, 2.0)],
        metadata={},
    )

    result = compare_time_series(left, right, RULE)

    assert result.status == "PASS"
    assert result.summary["count_mismatch"] is True
    assert result.summary["count_mismatch_policy"] == "report_only"
    count_detail = next(detail for detail in result.details if detail.status == "count_mismatch")
    assert count_detail.severity == "OK"
