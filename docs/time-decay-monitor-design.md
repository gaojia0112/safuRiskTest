# Safurisk / RiskHub 数据质量监控平台设计

## 1. 定位

这不是一个脚本工具，也不是一个只服务于 Time Decay 的临时对比器。

目标系统是一个可扩展的数据质量监控平台，用于持续监控多个业务系统之间的数据一致性。Time Decay 平仓资金余额走势图只是第一类监控场景。后续如果要接入 Client Financials、Daily Snapshot、Fund Reports、Trade Reports、Account Details 或其他系统的数据，只需要新增数据集配置、标准化 schema、对比规则和告警策略，而不是重新写一套系统。

多账户、账户来源、统计口径和监控维度的补充设计见：

- `docs/realtime-consistency-platform-design.md`
- `docs/platform-gap-and-target-dimension-design.md`

平台核心能力：

- 通过接口、页面接口、文件、消息或后续数据库等方式采集多个系统的数据。
- 将不同系统的响应标准化成统一的数据模型。
- 根据配置化规则执行同刻对比、主键表对比、聚合指标对比、分布对比等。
- 对缺失、偏差、极值、连续异常、单边异常、数据延迟、接口失败做统一分类。
- 生成监控大盘、趋势分析、异常详情、证据链和告警。
- 支持后续快速新增监控项，而不是为每个需求写一套硬编码脚本。

## 2. 当前首个场景

首个场景是两个系统的“用户平仓时资金余额走势图”一致性监控。

### 2.1 系统

- Safurisk Web: `https://safurisk.com`
- Safurisk API: `POST /api/reports/client-financials/time-decay`
- RiskHub Web: `https://riskhub-mh.sigmarisk.com.au`
- RiskHub API: `GET https://api-mh.sigmarisk.com.au/api/v1/time-decay/chart`

### 2.2 样例业务参数

- login: `9900584`
- Safurisk MT: `53`
- RiskHub server id: `4`
- symbol: `GBPUSD`
- Safurisk `orderType`: `2`
- Safurisk `direction`: `0`
- RiskHub `mode`: `DPM`
- RiskHub `action`: `0`
- RiskHub `cmd`: `0,1`

### 2.3 当前对比规则

- 比较同一个时刻的数据点。
- 480s 时间窗口默认定义为 `time <= 480`，并保留平仓前的负秒数，例如 `-30s` 到 `480s`。
- 同刻偏差：`diff = safurisk_value - riskhub_value`。
- 绝对偏差：`abs_diff = abs(diff)`。
- `abs_diff <= 40` 正常。
- `abs_diff > 40` 异常。
- 缺失点、极值、孤立尖刺、连续异常、交易数量不一致需要独立标记。
- 默认不插值。因为需求是同一个时刻对比，不是近似曲线拟合。

### 2.4 样例响应观察

Safurisk 样例：

- `x_axis`: 时间轴，例如 `-30s`、`0s`、`480s`。
- `data.average`: 主对比曲线值。
- `data.all[]`: 每笔交易明细曲线，数量可用于与 RiskHub count 对齐。

RiskHub 样例：

- `data.series[].name`: symbol。
- `data.series[].count`: 交易数量。
- `data.series[].data[].time`: 秒数。
- `data.series[].data[].value`: 曲线值。

样例数据在 `time <= 480` 内：

- Safurisk 有 36 个点。
- RiskHub 有 35 个点。
- 两边同刻可比点有 35 个。
- RiskHub 缺少 `480s` 点。
- 样例最大绝对偏差约 `10.66`，没有超过阈值 `40`。
- 因此样例的同刻偏差结果是正常，但整体监控结果应为 `WARN`，因为存在缺失时间点。

## 3. 产品架构

### 3.1 产品形态

平台是一个前后端分离的数据监控系统。

前端负责：

- 监控大盘。
- 监控项配置。
- 数据源配置。
- schema 配置。
- 对比规则配置。
- 告警策略配置。
- 运行历史。
- 异常详情和证据链查看。

后端负责：

- 配置管理。
- 数据采集。
- 响应解析。
- 标准化转换。
- 对比执行。
- 异常分类。
- 告警触发。
- 结果存储。
- 权限与审计。

### 3.2 用户角色

| 角色 | 关心的问题 | 权限 |
|---|---|---|
| 风控负责人 | 今天哪些账户异常，风险是否扩大，是否需要人工介入 | 查看大盘、异常、趋势、确认告警 |
| QA / 数据质量负责人 | 哪些字段不一致，差异从什么时候开始，证据在哪里 | 查看明细、下载报告、配置监控项 |
| 开发 | 接口是否变更，解析是否失败，标准化是否正确 | 查看原始响应摘要、调试 schema、查看运行日志 |
| 运维 | 服务是否正常，任务是否延迟，告警是否发送成功 | 查看系统健康、队列、任务、告警通道 |
| 管理员 | 账号、权限、密钥、审计 | 管理用户、角色、secret、审计日志 |

### 3.3 核心页面

#### 3.3.1 监控总览 Dashboard

首页应该一眼看到系统状态，不是列表堆砌。

模块：

- 今日总体健康度。
- 当前异常监控项数量。
- P1/P2/P3 告警数量。
- 最近一次运行成功率。
- 接口失败率。
- 数据缺失率。
- 最大偏差 Top 10。
- 异常账户 Top 10。
- 异常趋势图。
- 按系统分组的健康状态：Safurisk、RiskHub、其他后续系统。
- 按业务域分组：Account、Trade、Risk、Report、Finance。

Time Decay 首屏卡片示例：

| 指标 | 含义 |
|---|---|
| Total Targets | 当前监控账户/产品数量 |
| PASS | 正常数量 |
| WARN | 缺点、数量不一致、极值等 warning |
| FAIL | 超过阈值的异常 |
| ERROR | 接口、鉴权、解析、任务失败 |
| Max Abs Diff | 当前最大绝对偏差 |
| Missing Points | 缺失时间点数量 |

#### 3.3.2 监控项列表

用于管理所有监控项。

筛选维度：

- 业务域。
- 监控类型。
- 数据源系统。
- 状态。
- 负责人。
- 标签。
- 环境。
- 最近运行时间。

列表字段：

- 监控项名称。
- 业务域。
- 对比类型。
- 源系统 A / B。
- 当前状态。
- 最近最大偏差。
- 最近异常点数量。
- 最近运行耗时。
- 告警策略。
- 负责人。

#### 3.3.3 监控详情页

以 Time Decay 为例，详情页应该包含：

- 监控目标信息：login、server、symbol、日期范围、规则版本。
- 两条曲线叠加图：Safurisk 曲线、RiskHub 曲线。
- 差值柱状图：每个时间点的 `diff` / `abs_diff`。
- 阈值线：`+40`、`-40`。
- 异常点高亮。
- 缺失点标记。
- 极值点标记。
- 明细表：
  - time
  - Safurisk value
  - RiskHub value
  - diff
  - abs_diff
  - status
  - flags
- 请求参数快照。
- 脱敏后的响应摘要。
- 运行日志。
- 告警发送记录。

#### 3.3.4 Schema Studio

这是平台可扩展性的核心页面。

能力：

- 配置数据源。
- 配置请求模板。
- 配置响应提取路径。
- 配置字段映射。
- 配置标准化转换。
- 预览提取结果。
- 在线调试一条样例响应。
- 校验 schema 是否能输出平台统一模型。

对于 Time Decay：

- Safurisk 从 `x_axis` + `data.average` 提取标准曲线。
- RiskHub 从 `data.series[name=GBPUSD].data` 提取标准曲线。
- 两边都输出统一 `TimeSeriesPoint`。

#### 3.3.5 对比规则中心

管理可复用的对比策略。

规则类型：

- 时间序列同刻对比。
- 主键表字段对比。
- 聚合指标对比。
- Top N 排名对比。
- 集合差异对比。
- 分布统计对比。
- 自定义规则。

Time Decay 使用的是：

```text
time_series_aligned_compare
```

#### 3.3.6 告警中心

统一管理告警策略、告警事件、通知渠道、静默规则和升级规则。

页面：

- 告警事件列表。
- 告警策略配置。
- 通知渠道配置。
- 静默规则。
- 告警升级链路。
- 告警恢复记录。

#### 3.3.7 运行历史

每次执行都是一个 run。

run 详情：

- run id。
- 触发方式：定时 / 手动 / API。
- 开始时间 / 结束时间。
- 目标数量。
- 成功数量。
- 异常数量。
- 失败数量。
- 对比结果摘要。
- 运行日志。
- 原始证据文件。

### 3.4 产品原则

- 配置优先，不为每个新监控项写硬编码。
- 异常可解释，不只告诉用户 FAIL。
- 数据可追溯，每个异常能回到请求参数、原始响应摘要、标准化结果和对比明细。
- 敏感信息不展示，不把 cookie、token、csrf、fingerprint 写入报告。
- 大盘看趋势，详情页看证据。
- 监控服务要能稳定运行，不依赖人工盯页面。

## 4. 技术架构

### 4.1 总体架构

```text
Frontend Web App
  |
  v
API Gateway / BFF
  |
  +--> Auth / RBAC Service
  +--> Monitor Config Service
  +--> Schema Registry Service
  +--> Run History Service
  +--> Alert Center Service
  +--> Dashboard Query Service
  |
  v
Scheduler
  |
  v
Job Queue
  |
  v
Worker Cluster
  |
  +--> Collector Engine
  +--> Parser / Normalizer Engine
  +--> Compare Engine
  +--> Anomaly Classifier
  +--> Evidence Writer
  +--> Alert Dispatcher
  |
  v
Storage Layer
  +--> Metadata DB
  +--> Result DB
  +--> Object Storage
  +--> Cache / Queue
```

### 4.2 前端架构

推荐技术：

- React + TypeScript。
- UI 组件库：Ant Design 或内部设计系统。
- 图表：ECharts。
- 状态管理：TanStack Query + Zustand。
- 表格：虚拟滚动表格，支持大明细。
- 路由：React Router。

前端模块：

```text
src/
  pages/
    dashboard/
    monitors/
    monitor-detail/
    schema-studio/
    compare-rules/
    alert-center/
    run-history/
    settings/
  components/
    StatusBadge
    DiffChart
    TimeSeriesOverlay
    AlertTimeline
    EvidenceViewer
    JsonPathTester
  api/
  schemas/
  hooks/
```

关键交互：

- 大盘自动刷新。
- 图表支持时间点 hover 联动明细表。
- 异常点点击后定位到原始证据。
- schema 配置支持样例响应即时预览。
- 告警策略支持试算：用最近一次 run 测试是否会触发告警。

### 4.3 后端架构

推荐技术：

- Python FastAPI 作为 API/BFF。
- Python worker 执行采集、标准化、对比。
- Celery/RQ/Arq 作为异步任务框架。
- Redis 作为队列和缓存。
- PostgreSQL 存配置、任务、运行结果摘要。
- 对象存储保存原始响应、报告、CSV、HTML。
- 后续高吞吐可引入 ClickHouse 存时间序列明细。

后端模块：

```text
backend/
  api/
    monitors.py
    schemas.py
    runs.py
    alerts.py
    dashboard.py
  domain/
    datasource.py
    monitor.py
    schema.py
    compare_rule.py
    alert_policy.py
    run.py
  engines/
    collector/
    normalizer/
    comparator/
    anomaly/
    reporter/
  workers/
    run_monitor.py
  storage/
    metadata_repo.py
    result_repo.py
    object_store.py
```

### 4.4 控制平面与数据平面

控制平面：

- 管配置。
- 管权限。
- 管调度。
- 管告警策略。
- 管 schema。
- 管运行历史。

数据平面：

- 执行采集。
- 执行解析。
- 执行标准化。
- 执行对比。
- 保存证据。
- 触发告警。

这样设计的好处：

- 前端配置不会直接影响正在运行的 worker，必须发布配置版本。
- 每次 run 记录使用的 schema version 和 rule version，可追溯。
- worker 可以横向扩容。

## 5. 通用 Schema 设计

平台扩展性的核心是通用 schema。新增监控项时，不应该新增一堆专用代码，而是新增配置。

### 5.1 核心对象

```text
DataSource
CredentialRef
DatasetDefinition
ExtractorDefinition
NormalizerDefinition
CompareRule
AlertPolicy
MonitorDefinition
MonitorTarget
Run
Finding
Incident
```

### 5.2 DataSource

描述数据从哪里来。

```yaml
kind: DataSource
version: v1
metadata:
  name: safurisk_prod
spec:
  type: http
  base_url: https://safurisk.com
  auth:
    type: browser_storage_state
    credential_ref: safurisk_prod_storage
  default_headers:
    accept: application/json, text/plain, "*/*"
  timeout_seconds: 30
  retry:
    max_attempts: 2
    retry_on: [timeout, "5xx"]
```

```yaml
kind: DataSource
version: v1
metadata:
  name: riskhub_prod
spec:
  type: http
  base_url: https://api-mh.sigmarisk.com.au
  auth:
    type: browser_storage_state
    credential_ref: riskhub_storage
  timeout_seconds: 30
  retry:
    max_attempts: 2
    retry_on: [timeout, "5xx"]
```

后续可扩展类型：

- `http`
- `browser_http`
- `file`
- `message_queue`
- `database`
- `custom_plugin`

### 5.3 CredentialRef

只保存引用，不保存明文。

```yaml
kind: CredentialRef
version: v1
metadata:
  name: safurisk_prod_storage
spec:
  provider: secret_manager
  secret_key: safurisk/prod/storage_state
```

本地开发可以映射到 `.auth/safurisk-prod.json`，生产环境应该走 Secret Manager。

### 5.4 DatasetDefinition

描述如何请求、如何提取、如何标准化。

Safurisk Time Decay 数据集：

```yaml
kind: DatasetDefinition
version: v1
metadata:
  name: safurisk_time_decay_curve
spec:
  datasource: safurisk_prod
  request:
    method: POST
    path: /api/reports/client-financials/time-decay
    body_template:
      mt: "{{ target.safurisk_mt }}"
      login: "{{ target.login }}"
      startDate: "{{ target.start_date }} 00:00:00"
      endDate: "{{ target.end_date }} 23:59:59"
      analysisType: "{{ target.safurisk.analysis_type }}"
      products: ["{{ target.symbol }}"]
      direction: "{{ target.safurisk.direction }}"
      orderType: "{{ target.safurisk.order_type }}"
  extract:
    record_type: time_series
    x_path: "$.x_axis[*]"
    y_path: "$.data.average[*]"
    count_path: "$.data.all.length()"
  normalize:
    time:
      source: x
      transforms:
        - strip_suffix: "s"
        - cast: int
    value:
      source: y
      transforms:
        - cast: decimal
    dimensions:
      system: safurisk
      symbol: "{{ target.symbol }}"
      login: "{{ target.login }}"
      server: "{{ target.safurisk_mt }}"
```

RiskHub Time Decay 数据集：

```yaml
kind: DatasetDefinition
version: v1
metadata:
  name: riskhub_time_decay_curve
spec:
  datasource: riskhub_prod
  request:
    method: GET
    path: /api/v1/time-decay/chart
    query_template:
      start_date: "{{ target.start_date }}"
      end_date: "{{ target.end_date }}"
      login_server: "{{ target.login }},{{ target.riskhub_server_id }}"
      symbol: "{{ target.symbol }}"
      mode: "{{ target.riskhub.mode }}"
      action: "{{ target.riskhub.action }}"
      cmd: "{{ target.riskhub.cmd }}"
      time_decay_min: "{{ target.riskhub.time_decay_min }}"
      time_decay_max: "{{ target.riskhub.time_decay_max }}"
      time_ranges: ""
  extract:
    record_type: time_series
    series_path: "$.data.series[?(@.name == '{{ target.symbol }}')]"
    x_path: "$.data[*].time"
    y_path: "$.data[*].value"
    count_path: "$.count"
  normalize:
    time:
      source: x
      transforms:
        - cast: int
    value:
      source: y
      transforms:
        - cast: decimal
    dimensions:
      system: riskhub
      symbol: "{{ target.symbol }}"
      login: "{{ target.login }}"
      server: "{{ target.riskhub_server_id }}"
```

说明：

- 上面的 JSONPath/JMESPath 语法最终要选定一种，不要混用。
- `length()` 是否支持取决于最终选择的表达式引擎，如果不支持，后端 normalizer 需要提供内置函数。
- 前端 Schema Studio 需要能加载一份样例响应并预览提取结果。

### 5.5 标准化输出模型

所有时间序列类数据最终输出为：

```json
{
  "dataset": "safurisk_time_decay_curve",
  "target_id": "time_decay_9900584_53_4_GBPUSD",
  "dimensions": {
    "system": "safurisk",
    "login": "9900584",
    "server": "53",
    "symbol": "GBPUSD"
  },
  "metrics": {
    "source_count": 88
  },
  "records": [
    {"time": -30, "value": -47.7683},
    {"time": -25, "value": -39.6871}
  ]
}
```

如果后续是表格类数据，则输出：

```json
{
  "record_type": "keyed_table",
  "primary_key": ["login", "symbol"],
  "records": [
    {"login": "9900584", "symbol": "GBPUSD", "equity": 100, "pnl": -20}
  ]
}
```

如果后续是聚合指标，则输出：

```json
{
  "record_type": "metric_set",
  "records": [
    {"metric": "total_pnl", "value": 123.45},
    {"metric": "account_count", "value": 88}
  ]
}
```

### 5.6 CompareRule

Time Decay 使用时间序列同刻对比：

```yaml
kind: CompareRule
version: v1
metadata:
  name: time_decay_aligned_480s_abs40
spec:
  type: time_series_aligned
  left_dataset: safurisk_time_decay_curve
  right_dataset: riskhub_time_decay_curve
  join:
    key: time
  window:
    min_time_inclusive: -30
    max_time_inclusive: 480
  metric:
    left_value: value
    right_value: value
    diff: left_value - right_value
    abs_diff: abs(diff)
  thresholds:
    abs_diff:
      normal_lte: 40
      abnormal_gt: 40
  missing_policy:
    fail_on_no_common_points: true
    missing_point_status: warn
    interpolation: disabled
  anomaly_flags:
    baseline_time: 0
    baseline_expected_value: 0
    extreme:
      enabled: true
      fixed_abs_value_gte: 1000
    isolated_spike:
      enabled: true
    consecutive_abnormal:
      enabled: true
      min_points: 2
    sign_reversal:
      enabled: true
```

后续其他对比类型：

```yaml
type: keyed_table_field_compare
```

```yaml
type: aggregate_metric_compare
```

```yaml
type: set_difference_compare
```

```yaml
type: distribution_compare
```

### 5.7 MonitorDefinition

将数据源、数据集、目标、对比规则、调度、告警组合起来。

```yaml
kind: MonitorDefinition
version: v1
metadata:
  name: time_decay_balance_curve_compare
  title: Time Decay平仓交易走势一致性监控
  domain: risk
  owner: risk-data-quality
  tags: ["time-decay", "safurisk", "riskhub"]
spec:
  enabled: true
  schedule:
    type: cron
    expression: "0 * * * *"
    timezone: Asia/Shanghai
  datasets:
    left: safurisk_time_decay_curve
    right: riskhub_time_decay_curve
  compare_rule: time_decay_aligned_480s_abs40
  alert_policy: default_data_quality_alert
  targets:
    - target_id: time_decay_9900584_53_4_GBPUSD
      login: "9900584"
      safurisk_mt: 53
      riskhub_server_id: 4
      symbol: GBPUSD
      start_date: "2026-06-12"
      end_date: "2026-06-25"
      safurisk:
        analysis_type: 0
        direction: 0
        order_type: 2
      riskhub:
        mode: DPM
        action: 0
        cmd: "0,1"
        time_decay_min: -30
        time_decay_max: 1800
```

这个结构保证了后续新增监控时只要新增：

1. 一个或多个 `DatasetDefinition`。
2. 一个 `CompareRule`。
3. 一个 `MonitorDefinition`。
4. 若需要，新增一个插件式 extractor 或 comparator。

## 6. 通用告警能力

### 6.1 告警对象

平台应该区分 Finding、Incident、Alert Notification。

| 对象 | 含义 |
|---|---|
| Finding | 单次 run 中发现的一条问题，例如某个时间点 abs_diff > 40 |
| Incident | 多个 Finding 聚合后的事件，例如同一账户连续 3 次异常 |
| Notification | 对 Incident 或重要 Finding 发出的通知 |

这样可以避免每个异常点都刷屏。

### 6.2 AlertPolicy

```yaml
kind: AlertPolicy
version: v1
metadata:
  name: default_data_quality_alert
spec:
  enabled: true
  severity_rules:
    - severity: P1
      when:
        any:
          - run_status: ERROR
          - auth_error: true
          - fail_targets_gte: 10
    - severity: P2
      when:
        any:
          - abnormal_points_gte: 1
          - max_abs_diff_gt: 40
          - consecutive_abnormal_points_gte: 2
    - severity: P3
      when:
        any:
          - missing_points_gte: 1
          - count_mismatch: true
          - isolated_spike: true
          - shared_extreme: true
  dedup:
    keys: ["monitor_name", "target_id", "symbol", "severity"]
    window_minutes: 60
  escalation:
    - after_minutes: 30
      if_status: open
      notify: ["risk_owner", "qa_owner"]
    - after_minutes: 120
      if_status: open
      notify: ["engineering_owner"]
  silence:
    supported: true
  channels:
    - channel_ref: feishu_risk_group
    - channel_ref: email_data_quality
```

### 6.3 告警通道

通用通道模型：

```yaml
kind: AlertChannel
version: v1
metadata:
  name: feishu_risk_group
spec:
  type: webhook
  secret_ref: alert/feishu/risk_group_webhook
  template: data_quality_default
```

支持通道：

- 飞书。
- 企业微信。
- 邮件。
- Slack。
- Webhook。
- PagerDuty / Opsgenie。
- 内部告警平台。

### 6.4 告警内容

告警不要只说“失败”，需要能行动。

内容：

- 监控项名称。
- 目标账户。
- symbol。
- 运行时间。
- 严重等级。
- 最大偏差。
- 异常点数量。
- 缺失点数量。
- 交易数量是否一致。
- Top 5 异常点。
- 报告链接。
- 负责人。
- 当前状态：open / acknowledged / resolved。

不包含：

- cookie。
- token。
- csrf。
- authorization。
- 完整敏感响应。

### 6.5 告警生命周期

```text
Finding created
  -> Incident created or updated
  -> Notification sent
  -> User acknowledges
  -> Later run becomes normal
  -> Incident auto resolved
  -> Recovery notification sent
```

## 7. 监控大盘设计

### 7.1 大盘首页

推荐布局：

```text
+------------------------------------------------------+
| Global Data Quality Score | P1 | P2 | P3 | Error Rate |
+------------------------------------------------------+
| Status by Domain          | Latest Run Timeline       |
+------------------------------------------------------+
| Top Abnormal Targets      | Max Diff Trend            |
+------------------------------------------------------+
| Missing Points Trend      | API Health                |
+------------------------------------------------------+
| Recent Incidents                                     |
+------------------------------------------------------+
```

### 7.2 Time Decay 专属视图

视图：

- 账户/产品状态矩阵。
- 时间点差异热力图。
- 最大偏差趋势。
- 缺失点趋势。
- 交易数量一致性趋势。
- 0s 基准点异常趋势。
- 极值事件列表。

热力图示例：

```text
rows: target_id
cols: -30, -25, ..., 480
color:
  green = normal
  yellow = missing / warning
  red = abnormal
```

### 7.3 异常详情页

详情页要支持：

- 两边曲线叠加。
- 差值柱状图。
- 阈值线。
- 异常点点击定位。
- 原始响应摘要。
- 标准化结果。
- 对比明细。
- 告警历史。
- 人工备注。

### 7.4 管理视图

- 任务运行状态。
- Worker 状态。
- 队列积压。
- 数据源可用性。
- 鉴权状态。
- 告警通道状态。
- 最近 schema 发布记录。

## 8. 数据存储设计

### 8.1 Metadata DB

建议 PostgreSQL。

表：

- `data_sources`
- `credential_refs`
- `dataset_definitions`
- `compare_rules`
- `alert_policies`
- `monitor_definitions`
- `monitor_targets`
- `users`
- `roles`
- `audit_logs`

### 8.2 Result DB

第一版可以 PostgreSQL 分区表。后续数据量大可切 ClickHouse。

表：

- `monitor_runs`
- `target_runs`
- `findings`
- `incidents`
- `notifications`
- `time_series_points`
- `comparison_details`

`comparison_details` 字段示例：

| 字段 | 类型 |
|---|---|
| run_id | string |
| target_id | string |
| compare_rule | string |
| time | int |
| left_value | decimal |
| right_value | decimal |
| diff | decimal |
| abs_diff | decimal |
| status | string |
| flags | jsonb |

### 8.3 Object Storage

保存大文件和证据：

- 原始响应脱敏文件。
- 标准化数据文件。
- CSV 报告。
- HTML 报告。
- 截图，若后续需要页面证据。

路径：

```text
s3://data-quality-monitor/runs/{run_id}/{target_id}/raw/
s3://data-quality-monitor/runs/{run_id}/{target_id}/normalized/
s3://data-quality-monitor/runs/{run_id}/{target_id}/reports/
```

## 9. 执行流程

### 9.1 定时运行

```text
Scheduler 触发 monitor
  -> 创建 monitor_run
  -> 展开 targets
  -> 每个 target 创建 target_run
  -> 投递 Job Queue
  -> Worker 拉取 job
  -> 解析配置版本
  -> 拉取 Safurisk 数据
  -> 拉取 RiskHub 数据
  -> 标准化
  -> 对比
  -> 分类异常
  -> 保存结果
  -> 聚合 run 状态
  -> 创建/更新 Incident
  -> 触发告警
  -> Dashboard 更新
```

### 9.2 手动运行

前端允许用户在监控详情页点击“立即运行”。

能力：

- 使用当前已发布配置。
- 或使用草稿配置做 dry run。
- dry run 不触发正式告警。
- dry run 结果可用于调试 schema。

### 9.3 Schema 调试

```text
上传/粘贴样例响应
  -> 选择 DatasetDefinition
  -> 执行 extractor
  -> 预览标准化 records
  -> 运行 CompareRule
  -> 预览 findings
```

这能让新增监控项时不必改代码。

## 10. 部署架构

### 10.1 开发环境

Docker Compose：

```text
frontend
backend-api
worker
scheduler
postgres
redis
minio
```

### 10.2 生产环境

Kubernetes 推荐部署：

```text
Ingress
  |
  +--> frontend deployment
  +--> backend-api deployment
  +--> scheduler deployment
  +--> worker deployment autoscaling
  +--> redis
  +--> postgres
  +--> object storage
```

Worker 横向扩容：

- 按 target 数量扩容。
- 按队列积压扩容。
- 按接口限流做并发控制。

### 10.3 环境隔离

环境：

- dev
- staging
- production

每个环境独立：

- 配置库。
- secret。
- 结果库。
- 对象存储路径。
- 告警通道。

### 10.4 Secret 管理

不要把 curl 里的 cookie、csrf、authorization、fingerprint 写进代码或配置文件。

推荐：

- 本地开发：`.env` + `.auth/`，且不提交 Git。
- 生产：Vault / Kubernetes Secret / 云厂商 Secret Manager。
- 前端永远不展示 secret 明文。
- 后端日志不打印敏感 header。

## 11. 可扩展性设计

### 11.1 新增一个监控项的流程

假设后续要对比 Client Financials 的 equity / pnl。

流程：

1. 在 DataSource 中复用 Safurisk / RiskHub 数据源。
2. 新建两个 DatasetDefinition：
   - `safurisk_client_financials`
   - `riskhub_client_financials`
3. 输出统一 `keyed_table` 模型。
4. 新建 CompareRule：
   - 主键：`login + symbol + business_date`
   - 字段：`equity`、`pnl`
   - 容差：配置化。
5. 新建 MonitorDefinition。
6. 配置 AlertPolicy。
7. 在大盘自动出现新的 monitor 卡片。

无需重写整套采集和告警系统。

### 11.2 插件机制

当配置无法表达复杂逻辑时，允许插件，但插件必须受控。

插件类型：

- extractor plugin。
- normalizer plugin。
- comparator plugin。
- alert template plugin。

插件要求：

- 有版本。
- 有输入输出 schema。
- 有单元测试。
- 有安全沙箱或审核流程。
- 每次 run 记录插件版本。

### 11.3 配置版本化

每次配置发布生成版本：

```text
monitor_definition_version
dataset_definition_version
compare_rule_version
alert_policy_version
```

run 记录版本：

```json
{
  "run_id": "run_20260626_001",
  "monitor_version": "v12",
  "dataset_versions": ["safurisk_time_decay_curve@v3", "riskhub_time_decay_curve@v4"],
  "compare_rule_version": "time_decay_aligned_480s_abs40@v2"
}
```

这样后续排查时能知道异常来自数据变化还是配置变化。

## 12. Time Decay 对比的细节策略

### 12.1 缺失点

- `missing_in_safurisk`: RiskHub 有，Safurisk 没有。
- `missing_in_riskhub`: Safurisk 有，RiskHub 没有。
- 缺失点默认触发 `WARN`。
- 如果没有任何 common time，触发 `FAIL`。

### 12.2 极值

极值不删除，只打标。

标记：

- `shared_extreme`: 两边同一时间点都极值。
- `single_side_extreme`: 只有一边极值。
- `extreme_within_threshold`: 极值但偏差正常。
- `extreme_over_threshold`: 极值且偏差异常。

### 12.3 连续异常

如果连续两个或以上时间点 `abs_diff > 40`：

- 标记 `consecutive_abnormal`。
- 告警等级至少 P2。
- 大盘上显示连续异常区间。

### 12.4 孤立尖刺

如果只有一个点异常，前后点正常：

- 标记 `isolated_spike`。
- 仍然是异常。
- 告警文案提示可能是瞬时尖刺或某边采样问题。

### 12.5 0s 基准点

`0s` 是平仓时刻基准点，应特殊关注。

- 如果某边缺 `0s`，至少 `WARN`。
- 如果 `0s` 差异超过阈值，`FAIL`。
- 如果 `0s` 值不符合业务预期，标记 `baseline_shift`。

### 12.6 交易数量

Safurisk `len(data.all)` 与 RiskHub `series.count` 应对齐。

- 一致：正常。
- 不一致：`count_mismatch`。
- count mismatch 不一定代表曲线失败，但必须告警或 warning。

## 13. API 设计

### 13.1 前端 API

```http
GET /api/dashboard/summary
GET /api/monitors
POST /api/monitors
GET /api/monitors/{monitor_id}
POST /api/monitors/{monitor_id}/run
GET /api/runs
GET /api/runs/{run_id}
GET /api/runs/{run_id}/findings
GET /api/incidents
POST /api/incidents/{incident_id}/ack
POST /api/incidents/{incident_id}/resolve
GET /api/schema-definitions
POST /api/schema-definitions/validate
POST /api/schema-definitions/preview
GET /api/alert-policies
POST /api/alert-policies
```

### 13.2 Worker 内部接口

```text
run_monitor(monitor_id, config_version)
run_target(target_id, run_id)
collect_dataset(dataset_definition, target)
normalize_response(dataset_definition, response)
compare_records(compare_rule, left_records, right_records)
classify_findings(compare_result)
dispatch_alerts(run_result)
```

## 14. 权限与审计

RBAC 权限：

- `monitor:view`
- `monitor:edit`
- `monitor:run`
- `schema:view`
- `schema:edit`
- `alert:view`
- `alert:edit`
- `incident:ack`
- `incident:resolve`
- `secret:manage`
- `admin`

审计事件：

- 新增/修改/删除监控项。
- 发布 schema。
- 发布 compare rule。
- 修改告警策略。
- 手动运行监控。
- 确认/关闭 incident。
- 修改 secret 引用。

## 15. 实施路线

### 阶段一：平台骨架 + Time Decay 首场景

交付：

- 后端 API。
- Worker。
- Scheduler。
- Metadata DB。
- Result DB。
- Object storage。
- Time Decay schema。
- Time Decay compare rule。
- Dashboard 基础版。
- Monitor detail 基础版。
- HTML/CSV 证据输出。

验收：

- 能通过配置执行 Time Decay 对比。
- 能展示大盘状态。
- 能查看异常详情。
- 能看到 Safurisk/RiskHub 曲线和差值。
- 能生成 Finding。
- 能触发基础告警。

### 阶段二：Schema Studio + 通用对比类型

交付：

- DatasetDefinition 在线编辑。
- 样例响应预览。
- 时间序列对比。
- keyed table 对比。
- aggregate metric 对比。
- 告警策略 UI。

验收：

- 新增一个非 Time Decay 监控项不需要改后端核心代码。
- 只通过配置和少量插件即可接入。

### 阶段三：告警中心 + Incident 生命周期

交付：

- Incident 聚合。
- 去重。
- 静默。
- 升级。
- 恢复通知。
- 告警历史。

验收：

- 不刷屏。
- 可确认。
- 可恢复。
- 可追踪。

### 阶段四：生产化与趋势分析

交付：

- Kubernetes 部署。
- Worker 自动扩缩容。
- 指标监控。
- 历史趋势。
- SLA 报表。
- 配置版本回滚。

## 16. 关键决策

1. 系统定位是数据质量监控平台，不是 CLI 工具。
2. 前后端分离，前端负责配置和可视化，后端负责执行和存储。
3. 以 schema 和 rule 驱动扩展，避免每个需求硬编码。
4. Time Decay 是第一类数据模型，后续支持表格、聚合、集合、分布等模型。
5. 告警是平台能力，不是某个监控项的附属逻辑。
6. 大盘是核心入口，异常详情是证据入口，Schema Studio 是扩展入口。
7. 鉴权和 secret 必须平台化管理，不能复制 curl header。

## 17. 待确认问题

需要业务确认：

- `time <= 480` 是否包含负秒数。如果只要 `0s` 到 `480s`，配置应改为 `min_time_inclusive: 0`。
- Safurisk `mt=53` 与 RiskHub `server_id=4` 的映射来源。
- Safurisk `orderType=2` 是否严格代表平仓。
- Safurisk `direction=0` 与 RiskHub `cmd=0,1` 是否完全等价。
- RiskHub `action=0` 与 Safurisk 参数的业务映射。
- 多账户是多个 login，还是同一 login 多 server，还是两者都有。
- 告警接收人和升级链路。
- 监控频率，是小时级、天级，还是发版前/发版后触发。

## 18. 总结

最终要建设的是一个数据质量监控平台：

- 通过配置定义数据源。
- 通过 schema 定义如何抽取和标准化。
- 通过 compare rule 定义如何比较。
- 通过 alert policy 定义如何告警。
- 通过 dashboard 和 detail page 定义如何观察和排查。

Time Decay 平仓资金余额走势图只是第一个 monitor。这个平台设计的重点，是让后续任何两个系统之间的数据对比都可以被配置化接入，并统一获得运行、结果、告警、大盘和审计能力。
