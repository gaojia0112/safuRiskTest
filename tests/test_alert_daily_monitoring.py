from __future__ import annotations

from risk_data_tests.alert_daily_monitoring import (
    compare_case_frames,
    normalize_api_rows,
    normalize_db_rows,
)


def test_alert_daily_monitoring_compare_passes_for_equivalent_rows() -> None:
    api_df = normalize_api_rows(
        [
            {
                "id": 25,
                "rule_id": 1,
                "rule_code": "CUS_1",
                "rule_name": "Big lots",
                "status": "monitoring",
                "entity_type": "account",
                "case_key": "ACCOUNT:41:2000098448",
                "mt": 41,
                "login": 2000098448,
                "name": "for mthub TEST",
                "group_name": "F_STD_P00S",
                "book": "B",
                "level": 1,
                "trigger_count": 2,
                "first_trigger_at": "2026-06-30 03:43:40",
                "last_trigger_at": "2026-07-02 11:49:40",
                "ai_context_json": {"rule": {"id": 1, "name": "Big lots"}, "metrics": {"close_lots": 0.8}},
            }
        ]
    )
    db_df = normalize_db_rows(
        [
            {
                "id": 25,
                "rule_id": 1,
                "rule_code": "CUS_1",
                "rule_name": "Big lots",
                "status": "monitoring",
                "entity_type": "account",
                "case_key": "ACCOUNT:41:2000098448",
                "mt": 41,
                "login": 2000098448,
                "name": "for mthub TEST",
                "group_name": "F_STD_P00S",
                "book": "B",
                "level": 1,
                "trigger_count": 2,
                "first_trigger_at": "2026-06-30 03:43:40",
                "last_trigger_at": "2026-07-02 11:49:40",
                "ai_context_json": {"metrics": {"close_lots": 0.8}, "rule": {"name": "Big lots", "id": 1}},
            }
        ]
    )

    diff = compare_case_frames(api_df, db_df)

    assert diff.empty


def test_alert_daily_monitoring_compare_reports_field_diff() -> None:
    api_df = normalize_api_rows(
        [
            {
                "id": 25,
                "rule_id": 1,
                "rule_code": "CUS_1",
                "rule_name": "Big lots",
                "status": "monitoring",
                "login": 2000098448,
                "trigger_count": 2,
            }
        ]
    )
    db_df = normalize_db_rows(
        [
            {
                "id": 25,
                "rule_id": 1,
                "rule_code": "CUS_1",
                "rule_name": "Big lots",
                "status": "monitoring",
                "login": 2000098448,
                "trigger_count": 3,
            }
        ]
    )

    diff = compare_case_frames(api_df, db_df)

    assert not diff.empty
    assert diff.iloc[0]["case_id"] == 25
    assert diff.iloc[0]["field"] == "trigger_count"
