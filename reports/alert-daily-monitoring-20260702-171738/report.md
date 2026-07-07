# Alert Daily Monitoring 自动化测试报告

- 执行时间: `2026-07-02 17:17:48`
- HTTP: `https://mercury-test.mohicanstech.com/api/risk-alert/cases`
- DB: `3.28.136.233:5432/postgres`
- 结果: `PASS`

| Status | API Rows | DB Rows | Diff Rows | Result | Diff File |
|---|---:|---:|---:|---|---|
| `monitoring` | 29 | 29 | 0 | PASS | `monitoring-diff.csv` |
| `non_risk` | 4 | 4 | 0 | PASS | `non_risk-diff.csv` |
| `resolved` | 1 | 1 | 0 | PASS | `resolved-diff.csv` |

## 校验字段

`last_trigger_at`, `login`, `id`, `name`, `first_trigger_at`, `rule_name`, `trigger_count`, `status`, `mt`, `case_key`, `entity_type`, `group_name`, `book`, `level`, `rule_id`, `rule_code`, `ai_context_json`

## 判定规则

- API 和 DB 以 `id` 作为 case 主键对齐。
- 任一侧缺失 case 判定为失败。
- 字段值标准化后不一致判定为失败。
- `ai_context_json` 会按 JSON key 排序后再比较，避免 key 顺序造成误报。
