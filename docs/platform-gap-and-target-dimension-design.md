# 平台能力缺口与多账户监控维度设计

## 1. 当前已经具备的能力

当前系统已经不是单纯脚本，已经具备一个监控平台的雏形：

- 前端监控大盘、监控项列表、运行历史、告警中心、Schema Studio、Monitor 详情页。
- 后端 FastAPI 服务、PostgreSQL 存储、Docker Compose 部署。
- Safurisk 与 RiskHub 的 Time Decay 接口采集。
- 临时复用 `.auth/safurisk-prod.json` 与 `.auth/riskhub.json` 作为认证状态。
- 两种接口响应形态的标准化：`x_axis + data.average` 与 `data.series[].data`。
- 480s 时间窗口内同刻对比，默认窗口 `-30s` 到 `480s`。
- 绝对偏差阈值：`abs_diff <= 40` 正常。
- 缺失点、交易 count mismatch、无共同点、接口/鉴权/解析错误的基础分类。
- run、finding、comparison detail、incident 的基础落库。
- 脱敏 artifact 输出。
- 手动触发 monitor run。

## 2. 目前还没做完的功能

这些是后续必须补齐的系统能力，不应该再按单个脚本继续堆：

| 模块 | 当前状态 | 还缺什么 |
|---|---|---|
| 多账户来源 | 已加入 Target Resolution 设计，当前只启用 static source | 接口 source、数据库 source、缓存、分页、增量刷新、失败降级 |
| 账户管理 | 已新增目标池页面展示解析后的 target、来源和最近状态 | 账户组管理、启停、批量导入、账户画像、账户来源审计 |
| 调度能力 | 当前只有手动运行 | cron/interval 调度、按账户分片、并发控制、重试、超时、任务队列 |
| 告警能力 | 当前只生成本地 incident | 告警去重更新、恢复通知、静默、升级、飞书/企业微信/邮件 |
| 权限认证 | 当前没有用户登录与 RBAC | 用户、角色、菜单权限、操作审计、secret 管理 |
| 配置发布 | 当前 schema/rule 只展示 | 版本管理、草稿、发布、回滚、dry run、配置 diff |
| 数据源中心 | 当前写在 monitor config 中 | 独立 DataSource、CredentialRef、Connector、健康检查 |
| 报表能力 | 当前是页面表格和 artifact | 可下载报告、日报/周报、异常趋势、SLA |
| 统计分析 | 已加入 run 维度 summary | 时间趋势、Top N 账户、连续异常账户、按组聚合趋势 |
| 存储模型 | 当前部分结构存在 JSONB | monitor_targets、target_runs、metric_snapshots 等独立表 |
| 可观测性 | 当前容器可运行 | 应用日志、任务日志、Prometheus 指标、trace、服务自监控 |
| 测试体系 | 已做基础构建验证 | normalizer/comparator 单测、API 集成测试、前端关键流测试 |

## 3. 多账户不是多个硬编码 target

这个系统需要监控“一批账户”，而不是一个 login。

账户列表来源当前不确定，可能来自：

- 手工维护的静态配置。
- 账户服务接口。
- 业务数据库。
- 数据仓库。
- 文件或后续配置中心。
- 多个来源混合后去重。

因此设计上不能让 runner 直接依赖 `monitor.targets`。正确结构是：

```text
Monitor
  -> Target Resolution
    -> Account Source A: static
    -> Account Source B: http, disabled for now
    -> Account Source C: sql, disabled for now
  -> Resolved Targets
  -> Run Targets
  -> Target Result
  -> Dimension Summary
```

当前实现已经加入 `target_resolution`，示例在 monitor 的 `schema_definition.target_resolution` 中。

## 4. Target 标准 Schema

无论账户来自接口还是数据库，最终都要标准化成同一个 target：

```json
{
  "target_id": "time_decay_9900584_53_4_GBPUSD",
  "login": "9900584",
  "safurisk_mt": 53,
  "riskhub_server_id": 4,
  "symbol": "GBPUSD",
  "start_date": "2026-06-12",
  "end_date": "2026-06-25",
  "account_group": "pilot",
  "priority": "normal",
  "safurisk": {
    "analysis_type": 0,
    "direction": 0,
    "order_type": 2
  },
  "riskhub": {
    "mode": "DPM",
    "action": 0,
    "cmd": "0,1",
    "time_decay_min": -30,
    "time_decay_max": 1800
  },
  "dimensions": {
    "login": "9900584",
    "symbol": "GBPUSD",
    "safurisk_mt": 53,
    "riskhub_server_id": 4,
    "account_group": "pilot",
    "account_source": "manual_static_accounts",
    "priority": "normal",
    "region": "AU",
    "platform": "MT"
  }
}
```

## 5. 账户来源设计

### 5.1 Static Source

当前阶段先启用：

```json
{
  "id": "manual_static_accounts",
  "type": "static",
  "enabled": true,
  "targets": []
}
```

适合早期验证、少量账户、临时名单。

### 5.2 HTTP Source

预留接口来源：

```json
{
  "id": "account_api_future",
  "type": "http",
  "enabled": false,
  "request_template": {
    "method": "GET",
    "url": "{{ account_service_base_url }}/risk-monitor/accounts",
    "params": {
      "scene": "time_decay_balance_curve",
      "enabled": true
    }
  },
  "mapping": {
    "login": "$.login",
    "safurisk_mt": "$.safurisk_mt",
    "riskhub_server_id": "$.riskhub_server_id",
    "symbol": "$.symbol",
    "account_group": "$.group",
    "priority": "$.priority"
  }
}
```

后续确认接口后，只需要实现 http resolver，不需要改 Time Decay runner。

### 5.3 SQL Source

预留数据库来源：

```json
{
  "id": "account_db_future",
  "type": "sql",
  "enabled": false,
  "connection_ref": "account_registry_readonly",
  "query_template": "select login, safurisk_mt, riskhub_server_id, symbol, account_group, priority from monitor_account_registry where scene = :scene and enabled = true",
  "params": {
    "scene": "time_decay_balance_curve"
  }
}
```

后续确认表结构后，只需要实现 sql resolver。

## 6. 监控维度设计

平台级维度分两类。

目标维度：

| 维度 | 含义 |
|---|---|
| `login` | 账户 |
| `symbol` | 产品 |
| `safurisk_mt` | Safurisk server/mt |
| `riskhub_server_id` | RiskHub server |
| `account_group` | 账户组，例如 pilot、vip、high-risk、all |
| `account_source` | 账户来源，例如 static、api、db |
| `priority` | 监控优先级 |
| `region` | 区域 |
| `platform` | 平台 |

运行维度：

| 维度 | 含义 |
|---|---|
| `status` | PASS/WARN/FAIL/ERROR |
| `run_trigger` | manual/schedule/api |
| `monitor_type` | time_series_compare 等 |
| `window` | 对比窗口 |
| `threshold` | 阈值版本 |
| `rule_version` | 规则版本 |

## 7. 统计口径

每次 run 至少要生成这些统计：

| 指标 | 口径 |
|---|---|
| `total_targets` | 本次解析后参与执行的 target 数 |
| `pass_targets` | target 状态为 PASS 的数量 |
| `warn_targets` | target 状态为 WARN 的数量 |
| `fail_targets` | target 状态为 FAIL 的数量 |
| `error_targets` | target 状态为 ERROR 的数量 |
| `max_abs_diff` | 本次所有 target 的最大绝对偏差 |
| `missing_points` | 本次所有 target 缺失点总数 |
| `abnormal_points` | 本次所有 target 超阈值点总数 |
| `by_symbol` | 按产品聚合 target 数 |
| `by_account_group` | 按账户组聚合 target 数 |
| `by_account_source` | 按账户来源聚合 target 数 |
| `top_max_abs_diff` | 偏差最大的账户/产品 Top N |
| `top_missing_points` | 缺失点最多的账户/产品 Top N |
| `top_abnormal_points` | 异常点最多的账户/产品 Top N |

当前实现已经在 run summary 中写入：

```json
{
  "target_resolution": {},
  "dimension_summary": {}
}
```

前端大盘和 monitor 详情页已经开始展示这些统计。

当前也已经新增目标池：

- 后端 `GET /api/targets/overview` 聚合所有 monitor 的 resolved target。
- 目标池页面展示总 target 数、active target、覆盖指标、monitor 数和 target source 数。
- 维度分布支持 status、metric、source type、account group、symbol、currency、wallet type、priority。
- Target Inventory 表叠加最近 run 的 status、max diff、missing points、abnormal points。
- target 行可打开抽屉查看标准 dimensions 和完整 JSON。

## 8. 后续落表建议

现在为了避免本地开发阶段频繁迁移，先用 JSONB 保存配置和 summary。后续稳定后建议拆出这些表：

| 表 | 用途 |
|---|---|
| `account_sources` | 账户来源配置 |
| `monitor_targets` | 解析后的账户 target 快照 |
| `target_runs` | 每个 target 每次运行结果 |
| `dimension_snapshots` | 每次 run 的维度聚合快照 |
| `metric_timeseries` | 趋势指标时间序列 |
| `alert_routes` | 告警路由和通知渠道 |
| `config_versions` | schema/rule/target source 的版本 |

## 9. 当前代码落地点

本次设计已经落到这些文件：

- `backend/app/services/target_resolver.py`
- `backend/app/domain/seed.py`
- `backend/app/services/monitor_runner.py`
- `backend/app/api/routes.py`
- `frontend/src/pages/Dashboard.tsx`
- `frontend/src/pages/TargetScope.tsx`
- `frontend/src/pages/MonitorDetail.tsx`

这意味着现在不是“只能跑一个账户”的结构了。当前 Time Decay 启用了一个 pilot target，余额对账启用了 3 个 sample target；因为你还没有确定账户来源，目标来源先以 static source 跑通。接口或数据库确定后，下一步实现对应 resolver 即可，目标池页面和 run 维度统计可以继续复用。
