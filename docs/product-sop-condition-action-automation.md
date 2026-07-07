# 数据一致性监控平台产品 SOP 与 Automation 模型

## 1. 结论

当前系统已经有 Metric、Data Source、Compare Rule、Target、Monitor、Run、Incident、Report 这些对象，但产品流程还不够顺。

主要问题不是缺几个页面，而是缺一条清晰主线：

```text
我要监控什么
  -> 数据从哪里来
  -> 监控哪些账户/币种/产品
  -> 什么情况算异常
  -> 异常后自动做什么
  -> 谁来处理
  -> 如何复盘和沉淀
```

后续设计必须从“对象堆叠”切换到“任务编排”。用户不应该先理解 10 个菜单，用户应该先完成一个监控任务。

## 2. 推荐产品主线

平台的一条完整使用流程应该是：

```text
1. 建 Metric
2. 选 Data Source
3. 定 Target Scope
4. 配 Compare Rule
5. 配 Automation
6. Dry Run 验证
7. Publish 启用
8. Monitor 持续运行
9. Incident 处理
10. Report 复盘
```

这条主线应该成为产品里的“创建监控向导”，而不是让用户在多个页面之间自己拼。

## 3. Zendesk 式 Condition Action 模型

Zendesk 的核心启发是：不要让用户写程序，而是让用户用条件和动作描述自动化。

本平台应该抽象为：

```text
Automation
  WHEN Trigger
  IF Conditions
  THEN Actions
```

### 3.1 Trigger

Trigger 描述什么时候触发。

| 类型 | 示例 |
|---|---|
| schedule | 每 5 分钟运行一次余额对账 |
| manual | 人工点击立即运行 |
| webhook | 外部系统推送后触发 |
| data_arrival | 某个数据源新批次到达 |
| incident_update | incident 状态变化后触发 |

当前已有 manual，后续必须补 schedule。

### 3.2 Conditions

Conditions 描述什么情况下匹配。

需要支持 `ALL` / `ANY` / 嵌套条件组：

```json
{
  "operator": "ALL",
  "conditions": [
    {"field": "metric_id", "op": "eq", "value": "metric_wallet_balance_reconciliation"},
    {"field": "run.status", "op": "in", "value": ["FAIL", "ERROR"]},
    {"field": "target.priority", "op": "eq", "value": "high"},
    {"field": "run.max_abs_diff", "op": "gt", "value": 10}
  ]
}
```

常用 condition 字段：

| 维度 | 字段 |
|---|---|
| metric | `metric_id`, `metric_type`, `domain`, `owner` |
| target | `account_id`, `login`, `currency`, `symbol`, `wallet_type`, `account_group`, `priority`, `source_type` |
| run | `status`, `max_abs_diff`, `missing_points`, `abnormal_points`, `error_targets`, `duration_ms` |
| finding | `severity`, `finding_type`, `flags`, `abs_diff`, `time_value` |
| incident | `status`, `age_minutes`, `ack_owner`, `dedup_key` |

### 3.3 Actions

Actions 描述匹配后做什么。

| 动作 | 用途 |
|---|---|
| create_incident | 创建或更新 incident |
| set_severity | 设置 P1/P2/P3 |
| assign_owner | 指派负责人或团队 |
| notify | 飞书、企业微信、邮件、Webhook |
| suppress | 命中静默规则时不通知 |
| escalate | 超时未处理升级 |
| generate_report | 生成报表快照 |
| rerun_monitor | 自动重跑一次确认 |
| tag_run | 给 run 或 incident 打标签 |

动作要可排序执行：

```json
[
  {"type": "create_incident", "dedup_keys": ["monitor_id", "target_id", "severity"]},
  {"type": "set_severity", "value": "P2"},
  {"type": "assign_owner", "value": "finance-risk-oncall"},
  {"type": "notify", "channel": "lark", "template": "balance_diff_alert"},
  {"type": "generate_report", "report_type": "incident_evidence"}
]
```

## 4. Automation 对象设计

建议新增 `automation_definitions`，它不是 compare rule，也不是 alert policy，而是“程序化自动处理流程”。

```json
{
  "id": "automation_wallet_balance_p2",
  "name": "余额对账 P2 异常处理",
  "enabled": true,
  "trigger": {
    "type": "run_completed"
  },
  "conditions": {
    "operator": "ALL",
    "conditions": [
      {"field": "metric_id", "op": "eq", "value": "metric_wallet_balance_reconciliation"},
      {"field": "run.status", "op": "eq", "value": "FAIL"},
      {"field": "run.max_abs_diff", "op": "gt", "value": 10}
    ]
  },
  "actions": [
    {"type": "create_incident"},
    {"type": "set_severity", "value": "P2"},
    {"type": "notify", "channel": "local_incident_center"},
    {"type": "generate_report", "report_type": "run_summary"}
  ],
  "schedule": null,
  "dedup": {
    "keys": ["monitor_id", "target_id", "severity"],
    "window_minutes": 60
  }
}
```

## 5. 页面产品结构重排建议

当前页面不少，但用户心智会散。建议按三层结构重排：

### 5.1 运营层

日常值班、监控和处理异常。

| 页面 | 作用 |
|---|---|
| 监控大盘 | 看全局状态、重点异常、最新运行 |
| Incident 工作台 | 处理异常，而不是只看告警列表 |
| 报表中心 | 查看 run/report/incident 复盘 |

### 5.2 配置层

配置监控任务。

| 页面 | 作用 |
|---|---|
| 监控向导 | 从 0 到 1 创建一个监控 |
| 指标工作台 | 管理 Metric 及其全链路 |
| 目标池 | 管理监控范围和账户来源 |
| 数据源中心 | 管理 connector 和凭证引用 |
| 规则中心 | 管理 compare rule |
| Automation 中心 | 管理 condition/action 自动化 |

### 5.3 系统层

面向开发、运维和管理员。

| 页面 | 作用 |
|---|---|
| Schema Studio | 字段映射、normalizer、样本预览 |
| 运行历史 | 调试执行记录 |
| 系统设置 | 权限、凭证、通知渠道、环境 |

## 6. 核心 SOP

### 6.1 新建一个余额对账监控

1. 进入“监控向导”。
2. 选择模板：币种余额对账。
3. 选择左侧数据源：Primary Ledger。
4. 选择右侧数据源：Secondary Ledger。
5. 配置主键：`account_id + currency + wallet_type + business_time`。
6. 配置对比字段：`available + frozen + total`。
7. 配置目标来源：
   - 当前可选 static。
   - 后续可选 HTTP account registry。
   - 后续可选 SQL account registry。
8. 配置阈值：
   - 绝对偏差。
   - 相对偏差。
   - 缺失行策略。
9. 配置 Automation：
   - run FAIL 且 high priority 账户，创建 P2 incident。
   - run ERROR，创建 P1 incident。
   - 静默指定账户组。
10. Dry Run。
11. 查看样本结果、target matrix、top diff。
12. Publish。
13. 进入大盘持续监控。

### 6.2 日常值班处理异常

1. 打开监控大盘。
2. 看 P1/P2 incident、失败指标、Top target。
3. 进入 Incident 工作台。
4. 查看 incident 证据：
   - 关联 metric。
   - 关联 monitor。
   - 关联 run。
   - target 维度。
   - finding 明细。
   - artifact。
5. 判断是否真实异常。
6. 执行动作：
   - acknowledge。
   - assign。
   - suppress。
   - rerun。
   - close。
7. 生成 incident report。
8. 复盘规则或目标配置。

### 6.3 修改规则

1. 进入规则中心。
2. 选择规则。
3. 修改阈值或缺失策略。
4. 用最近 run 或内置样本 dry run。
5. 查看影响范围：
   - 会新增多少 FAIL。
   - 会减少多少误报。
   - 影响哪些 metric/monitor。
6. 发布新版本。
7. 自动记录 config version。

## 7. 当前系统是否能正常跑通

以现在实现看，技术闭环可以跑通：

- Metric catalog 能展示。
- Data source 能展示。
- Target scope 能聚合。
- Compare rule 能 dry run。
- Monitor 能手动 run。
- Run 能落库。
- Finding / Incident 能生成。
- Report snapshot 能生成。

但产品闭环还不够顺：

| 问题 | 影响 | 处理方向 |
|---|---|---|
| 没有创建监控向导 | 用户不知道第一步做什么 | 新增 Monitor Wizard |
| Automation 还不是一级对象 | 告警和自动处理不够清晰 | 新增 Automation 中心 |
| 告警中心偏列表 | 处理动作不完整 | 改成 Incident 工作台 |
| 配置没有版本发布 | 修改规则有风险 | 增加 Draft / Dry Run / Publish |
| 数据源/规则/目标池分散 | 配置链路需要自己拼 | 指标工作台增加 guided checklist |

## 8. 下一步实施优先级

### P0：把主流程做顺

1. 新增“监控向导”页面。
2. 在指标工作台增加 setup checklist：
   - Data Sources。
   - Target Scope。
   - Compare Rule。
   - Automation。
   - Dry Run。
   - Publish。
3. 把告警中心升级成 Incident 工作台。

### P1：Automation 能力

1. 后端新增 automation schema。
2. 实现 condition evaluator。
3. 实现 action executor。
4. run 完成后调用 automation engine。
5. 前端新增 Automation 中心。

### P2：配置治理

1. Metric / DataSource / Rule / Automation 支持 draft。
2. 支持 dry run impact preview。
3. 支持 publish 和版本回滚。

## 9. 产品判断标准

后续每加一个功能，都必须回答三个问题：

1. 用户在哪一步会用它？
2. 它会让 SOP 更顺，还是只是多了一个页面？
3. 它产生的结果会进入大盘、incident、report 哪个闭环？

答不上来就不要加。
