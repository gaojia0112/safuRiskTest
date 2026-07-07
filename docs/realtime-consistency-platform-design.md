# 通用实时数据一致性对比平台设计

## 1. 产品定位

平台目标不是做某一个 Time Decay 指标，也不是做一组固定接口的测试工具。

它应该是一套通用的数据实时一致性对比系统，适用于：

- 币种余额对账监控。
- 用户资金余额曲线一致性。
- 账户权益快照一致性。
- 订单成交聚合一致性。
- 报表数据与业务库一致性。
- 后续任何可以抽象为“左侧数据集 vs 右侧数据集”的一致性指标。

平台核心主语应当是“指标 Metric”，不是“脚本”或“页面”。

产品使用流程和 Zendesk 式 Condition / Action / Automation 模型见：

- [product-sop-condition-action-automation.md](product-sop-condition-action-automation.md)

```text
Metric
  -> Data Sources
  -> Dataset Schema
  -> Target Resolution
  -> Compare Rule
  -> Monitor Schedule
  -> Run Result
  -> Findings / Incidents
  -> Report Snapshot
```

## 2. 产品导航结构

更合理的产品结构应该是：

| 一级能力 | 说明 |
|---|---|
| 监控大盘 | 全平台健康度、异常趋势、Top 异常指标、Top 异常账户 |
| 指标工作台 | 按指标切换，查看指标绑定的数据源、规则、监控与报表 |
| 监控项 | 具体 monitor 实例，包含 target、调度、运行状态 |
| 数据源中心 | 管理 API、SQL、文件、消息队列、页面接口等 source |
| 规则中心 | 管理可复用 compare rule 和 severity policy |
| 报表中心 | 管理 run summary、日报、周报、审计快照 |
| 告警中心 | 管理 incident、通知、静默、升级和恢复 |
| Schema Studio | 低代码配置 dataset schema、字段映射、预览和 dry run |

当前实现已经新增“指标工作台”作为平台入口。

## 3. 核心对象

### 3.1 MetricDefinition

指标定义描述要监控什么。

关键字段：

| 字段 | 说明 |
|---|---|
| `id` | 指标唯一 ID |
| `name` | 指标代码名 |
| `title` | 产品展示名 |
| `domain` | 业务域，例如 finance、risk、trade |
| `metric_type` | 指标类型，例如 time_series、balance_reconciliation |
| `dimensions` | 指标维度 |
| `datasets` | 左右数据集定义 |
| `compare_rule_ids` | 可用规则 |
| `monitor_ids` | 绑定的 monitor |
| `report_config` | 报表视图配置 |

当前 seed 的指标：

| 指标 | 状态 | 说明 |
|---|---|---|
| `metric_time_decay_balance_curve` | ACTIVE | 当前已可运行的 Time Decay 资金余额曲线 |
| `metric_wallet_balance_reconciliation` | ACTIVE | 当前已可运行的币种余额对账监控，使用本地 sample connector 跑通多账户多币种对账 |
| `metric_account_equity_snapshot` | DESIGNED | 账户权益快照模板 |
| `metric_trade_fill_aggregation` | DESIGNED | 订单成交聚合模板 |

### 3.2 DataSourceDefinition

数据源定义描述从哪里取数据。

支持类型：

- `http_api`
- `sql`
- `file`
- `message_queue`
- `browser_api`
- `sql_or_api`

数据源不应该写死在某个 monitor runner 里。runner 只消费标准化后的 dataset。

### 3.3 CompareRuleDefinition

对比规则定义描述怎么比较。

当前规则模板：

| 规则 | 类型 | 用途 |
|---|---|---|
| `rule_time_series_abs_diff` | `time_series_aligned` | 同刻时间序列绝对偏差 |
| `rule_balance_reconciliation_tolerance` | `keyed_balance_reconciliation` | 余额按主键对账 |
| `rule_primary_key_table_compare` | `primary_key_table_compare` | 主键表字段比较 |
| `rule_aggregate_metric_compare` | `aggregate_metric_compare` | 聚合指标比较 |

### 3.4 ReportSnapshot

报表快照是 run 的业务化沉淀，不等同于原始 run。

run 更偏执行日志；report 更偏产品和审计视图。

报表应保存：

- metric id
- monitor id
- run id
- 状态
- target 汇总
- 维度汇总
- Top 差异账户/币种/产品
- artifact 链接
- 创建时间

当前实现已经新增 `report_snapshots` 表，并在每次 run 完成后自动生成 report snapshot。

## 4. 通用指标类型设计

### 4.1 时间序列一致性

适合：

- 平仓资金余额走势图。
- 风险暴露曲线。
- 账户权益时间线。

标准模型：

```json
{
  "target_id": "login_symbol_server",
  "dimensions": {},
  "points": [
    {"time": -30, "value": -58.42}
  ]
}
```

常用规则：

- 同刻对齐。
- 绝对偏差阈值。
- 相对偏差阈值。
- 缺失点。
- 极值。
- 连续异常。

### 4.2 币种余额对账

适合：

- 用户资产余额。
- 钱包余额。
- 冻结金额。
- 可用金额。
- 总余额。

标准模型：

```json
{
  "primary_key": ["account_id", "currency", "wallet_type", "business_time"],
  "records": [
    {
      "account_id": "10001",
      "currency": "USDT",
      "wallet_type": "spot",
      "available": 100,
      "frozen": 2,
      "total": 102
    }
  ]
}
```

常用维度：

- account_id
- currency
- wallet_type
- business_time
- account_group
- source_system

常用报表：

- 币种差异 Top。
- 账户差异 Top。
- 单边缺失账户。
- 按币种聚合总差异。
- 余额差异趋势。

### 4.3 主键表字段一致性

适合：

- 账户权益快照。
- 客户基础信息。
- 风控参数。

标准模型：

```json
{
  "primary_key": ["login", "server", "business_date"],
  "compare_fields": ["equity", "balance", "margin"]
}
```

### 4.4 聚合指标一致性

适合：

- 成交数量。
- 成交金额。
- 手续费。
- 报表汇总项。

标准模型：

```json
{
  "group_by": ["login", "symbol", "business_date"],
  "metrics": ["count", "volume", "commission"]
}
```

## 5. 当前实现进展

已落地：

- `data_source_definitions` 表。
- `metric_definitions` 表。
- `compare_rule_definitions` 表。
- `report_snapshots` 表。
- `keyed_balance_reconciliation` comparator：
  - 按 `primary_key` 对齐。
  - 支持多个 `value_fields`。
  - 支持绝对容忍度、相对容忍度。
  - 支持缺失行 / 单边行策略。
  - 输出统一 `comparison_details`、`findings`、`monitor_runs`、`report_snapshots`。
- 第二个可运行指标：
  - `monitor_wallet_balance_reconciliation`。
  - 3 个账户 target。
  - 多币种、多钱包类型、多字段对账。
  - 本地 sample connector 先跑通业务闭环，后续可替换为 SQL/API connector。
- Catalog API：
  - `GET /api/catalog/metrics`
  - `GET /api/catalog/metrics/{metric_id}/profile`
  - `POST /api/catalog/metrics`
  - `GET /api/catalog/data-sources`
  - `POST /api/catalog/data-sources`
  - `GET /api/catalog/compare-rules`
  - `POST /api/catalog/compare-rules`
  - `POST /api/catalog/compare-rules/{rule_id}/preview`
- Target Scope API：
  - `GET /api/targets/overview`
  - 聚合所有 monitor 的 resolved targets。
  - 叠加最近一次 run 的 target 状态、最大偏差、缺失点和异常点。
  - 输出按 metric、monitor、status、source type、account group、symbol、currency、wallet type、priority 的 rollup。
- Report API：
  - `GET /api/reports/snapshots`
  - `POST /api/reports/snapshots/from-run/{run_id}`
- 前端页面：
  - 监控大盘。
  - 指标工作台。
  - 目标池。
  - 数据源中心。
  - 规则中心。
  - 报表中心。
  - 监控项。
  - 运行历史。
  - 告警中心。
  - Schema Studio。
- 指标工作台能力：
  - 指标切换。
  - URL 参数定位指定 metric，例如 `/metrics?metric=metric_wallet_balance_reconciliation`。
  - 数据源查看。
  - 规则查看。
  - Data Flow Topology 展示 source -> rule -> monitor -> report 链路。
  - 监控与报表查看。
  - 直接运行指标绑定的 monitor。
  - 指标 schema 查看。
- 目标池能力：
  - 全平台 target inventory。
  - 目标来源 strategy 展示。
  - 目标维度分布。
  - target 行点击查看标准 dimensions 与完整 JSON。
- 规则中心能力：
  - rule dry run 预览。
  - 时间序列、余额对账、主键表、聚合指标四类规则样本预览。

仍需后续实现：

- 真正的低代码 Metric 配置编辑 UI。
- HTTP/SQL 通用 connector 执行引擎，目前已保留 connector schema 和 target source 配置位。
- 主键表 comparator。
- 聚合指标 comparator。
- 定时调度。
- 告警去重、恢复、静默、升级和通知渠道。
- 报表趋势化和周期报表。

## 6. 下一阶段优先级

建议下一轮优先做：

1. 实现 HTTP/SQL connector，让 `DataSourceDefinition` 真正驱动采集，而不是在 runner 中写 sample adapter。
2. 增加 Metric / DataSource / CompareRule 的编辑 Drawer，支持 JSON Schema 校验、dry run 和版本发布。
3. 增加 scheduler，支持分钟级实时监控和日终报表任务。
4. 实现主键表 comparator 与聚合指标 comparator，跑通第三、第四类指标。
5. 完善告警生命周期：去重、恢复、静默、升级、Webhook/Slack/邮件通知。

完成这些之后，平台会从“多指标骨架 + 两类可运行指标”继续进化为可配置、可调度、可告警、可审计的实时一致性监控系统。
