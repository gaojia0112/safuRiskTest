# safu自动化测试

这是一个面向 Safu / RiskHub 风控数据质量的自动化测试平台。项目不是传统的页面点击 UI 自动化，而是以“接口数据、数据库数据、业务规则、可读测试报告”为核心，帮助测试人员快速发现两套系统或接口与数据库之间的数据差异。

当前平台提供本地可运行的前后端页面，测试人员可以在页面上点击“立即运行”，系统会重新拉取数据、执行对比、展示 PASS / FAIL 结果，并支持保存本地 HTML / Excel 报告。

## 项目定位

项目目标：

- 自动请求 Safu / RiskHub 的真实接口数据。
- 查询 Safu 测试库、CRM 库、MT4/MT5 报表库等只读数据库。
- 按业务字段做 API vs DB、Safu vs CRM、Safu vs RiskHub 的自动化对比。
- PASS 和 FAIL 数据都展示，失败字段高亮，方便定位问题。
- 每个模块提供独立的对比执行页和测试报告页。
- 本地报告可下载后直接发给开发排查。

## 技术栈

| 层级 | 技术 |
|---|---|
| 前端 | React, TypeScript, Vite, Ant Design, ECharts |
| 后端 | FastAPI, SQLAlchemy, psycopg, httpx |
| 本地数据库 | PostgreSQL |
| 浏览器采集/登录态 | Playwright storage state |
| 部署 | Docker Compose |

## 当前模块

### Time Decay

路径：

```text
/time-decay
/time-decay/allure-report
/time-decay/login-report
/time-decay/xy-detail
```

用途：

对比 Safurisk 和 RiskHub 的 Time Decay 曲线数据，验证同一批真实 login / symbol 在两个系统中的趋势和数值是否一致。

核心逻辑：

- 从 Safurisk overview 列表按 net lots 获取真实 login。
- 默认取前 30 个 login。
- 遍历每个 login 下的所有 symbol。
- 两套系统查询条件保持一致。
- 特殊条件：`position=close`。
- 查询时间范围：当前日期前 6 天到前 1 天。
- X 轴只对比 `< 480s`，`=480s` 忽略。
- 阈值：`abs diff < 40` 为通过，否则失败。
- PASS / FAIL / ERROR 都展示，报告中优先关注 FAIL。

主要页面：

- 曲线对比：展示 Safu、RiskHub 以及差异趋势。
- Login time decay 对比报表：按 login / symbol 展示批量对比结果，支持分页和 Excel 导出。
- X-Y 对比明细：展示同一时间点的 Safu 值、RiskHub 值和差异值。
- 测试报告：展示测试概览、状态分布、Test Cases、失败明细。

### Safu Alter

路径：

```text
/safu-alter
/safu-alter/allure-report
```

用途：

对 Safu 系统 `alert/daily-monitoring` 模块做接口和数据库对比，验证页面 Risk Monitor 列表中展示的 case 数据是否和数据库一致。

接口：

```text
GET /api/risk-alert/cases?page=1&page_size=50&status=monitoring
GET /api/risk-alert/cases?page=1&page_size=50&status=non_risk
GET /api/risk-alert/cases?page=1&page_size=50&status=resolved
```

对比状态顺序：

```text
monitoring -> non_risk -> resolved
```

对比字段：

| 页面字段 | 对比字段 |
|---|---|
| LAST TRIGGER | `last_trigger_at` |
| LOGIN | `login` |
| CASE NUMBER | `case_number` |
| NAME | `name` |
| SOURCE | `source` |
| FIRST TRIGGER | `first_trigger_at` |
| RULE NAME | `rule_name` |

说明：

- `DETAIL` 是页面操作入口，不参与数据对比。
- `status` 是查询条件，不作为字段对比项。
- 每个 case 一行，PASS / FAIL 全量展示。
- 每个字段单元格中展示 API 值和 DB 值。
- 字段不一致时，对应字段高亮，并在“差异字段”中展示。
- 测试报告中 `Case 对比明细` 按 `monitoring -> non_risk -> resolved` 排序。

数据库来源：

- Safu test PostgreSQL。
- 表：`t_risk_alert_case`。
- 规则表：`t_risk_alert_rule`。

### Safu Alter / 平仓交易记录

路径：

```text
/safu-alter/trade-records
/safu-alter/trade-records/report
```

用途：

基于 Safu monitoring case 列表，请求 Safu 平仓交易接口，并根据 case 中的 `mt` 查询对应 MT 报表库做逐笔字段对比。

核心逻辑：

- 请求 Safu `risk-alert/cases` monitoring 列表。
- 从 case 中提取 login、source、mt、symbol、rule 信息。
- `mt = 41` 查询 MT4 数据库：`MT4_TRADES`。
- `mt = 51` 查询 MT5 数据库：`mt5_orders_history`。
- 查询最近 1 个月的平仓订单。
- Safu 交易接口请求条件包含：

```json
{
  "position": "close",
  "holdingTime": "all",
  "pageSize": 100,
  "startDate": "动态日期",
  "endDate": "动态日期"
}
```

MT4 数据库 SQL 逻辑：

```sql
SELECT
  TICKET,
  LOGIN,
  SYMBOL,
  VOLUME / 100,
  OPEN_PRICE,
  SL,
  TP,
  CLOSE_TIME,
  CLOSE_PRICE,
  REASON,
  COMMISSION,
  SWAPS,
  PROFIT,
  COMMENT
FROM MT4_TRADES
WHERE login = :login
  AND CLOSE_TIME > '1970-01-01 00:00:00'
  AND CLOSE_TIME >= DATE_SUB(NOW(), INTERVAL 1 MONTH);
```

MT5 数据库 SQL 逻辑：

```sql
SELECT
  `Order`,
  Login,
  TimeSetup,
  `Type`,
  Symbol,
  VolumeCurrent,
  PriceOrder,
  PriceSL,
  PriceTP,
  TimeDoneMsc,
  Reason,
  Comment
FROM mt5_orders_history
WHERE Login = :login
  AND TimeDoneMsc >= DATE_SUB(NOW(), INTERVAL 1 MONTH)
ORDER BY TimeDoneMsc DESC;
```

展示方式：

- 一行一个 login / MT，并显示实际使用的数据库表。
- 展示 Safu 平仓订单数、DB 平仓订单数、匹配数量、缺失数量。
- 差异字段以 chip 形式展示。
- 展开后按 trade / ticket 展示字段级 API / DB 对比。

### 今日活跃用户

路径：

```text
/active-traders
/active-traders/report
```

用途：

请求 Safu 今日活跃 Top 100 用户导出接口，根据接口返回的 group 映射 Safu 数据库中的账号表和用户表，再和 CRM 数据做字段对比。

接口：

```text
GET /api/home/top-bottom-traders/export?type=all&limit=100&groupBy=login&groupBy=group&groupBy=name
```

核心逻辑：

1. 从接口 CSV 中解析 login、name、group、Company P&L、Market Volume 等字段。
2. 根据接口返回的 group 查询 Safu `base_group`，获得候选 `mt_server`。
3. 如果同一个 group 存在多个 `mt_server`，遍历所有候选服务器。
4. 根据 `mt_server` 查询：

```text
base_accounts_41 / base_accounts_42 / base_accounts_43 ...
base_users_41 / base_users_42 / base_users_43 ...
```

5. 根据 login 查询 CRM `mt_account`。
6. 对比 Safu 和 CRM 的关键字段。

主要对比字段：

| 业务字段 | Safu 来源 | CRM 来源 |
|---|---|---|
| Name | `base_users_xx.name` | `mt_account.account_name` |
| MT Group | `base_users_xx.group` | `mt_group.name` |
| Leverage | `base_users_xx.leverage` | `mt_account.leverage` |
| Register | `base_users_xx.regdate` | `mt_account.created_at` |
| Profit | `base_accounts_xx.profit` | `mt_account.profit` |

展示方式：

- 一行一个 login。
- Name、MT Group、Leverage、Register、Profit 使用 Safu / CRM 两行成对展示。
- 字段不一致时高亮，并在“字段差异”列显示差异字段。
- 辅助展示候选 MT、命中账号表、命中用户表、Country、Company P&L、Market Volume。

## 页面结构

本地启动后打开：

```text
http://localhost:5173
```

主要菜单：

```text
Time Decay
  - 曲线对比
  - 报告
  - X-Y 对比明细
  - Login time decay对比报表

Safu Alter
  - Alert Case
    - 对比执行
    - 报告
  - 平仓交易记录
    - 对比执行
    - 报告

今日活跃用户
  - 活跃用户对比
    - 对比执行
    - 报告
```

## 快速启动

### 1. 准备配置

复制环境变量模板：

```bash
cp .env.example .env
```

按实际环境填写 `.env`。

注意：

- `.env` 包含账号、数据库密码、TOTP secret 等敏感信息，不允许提交。
- `.auth/` 保存浏览器登录态，不允许提交。
- 当前 `.gitignore` 已默认忽略这些敏感文件。

### 2. 启动服务

```bash
docker compose up -d --build
```

服务地址：

```text
前端：http://localhost:5173
后端：http://localhost:8000
健康检查：http://localhost:8000/api/health
本地 Postgres：localhost:5433
```

### 3. 查看容器状态

```bash
docker compose ps
```

### 4. 查看日志

```bash
docker compose logs -f backend
docker compose logs -f frontend
```

## 常用开发命令

前端构建：

```bash
npm run build --prefix frontend
```

后端语法检查：

```bash
python3 -m compileall backend/app
```

重新部署前端：

```bash
docker compose up -d --build frontend
```

重新部署前后端：

```bash
docker compose up -d --build backend frontend
```

运行 Python 测试：

```bash
pytest
```

## 报告与导出

每个业务模块都有独立报告页：

```text
/time-decay/allure-report
/safu-alter/allure-report
/safu-alter/trade-records/report
/active-traders/report
```

报告页支持：

- 查看最近一次运行结果。
- 展示测试概览、PASS / FAIL 数量、字段差异。
- 保存本地 HTML 报告。
- 下载后的 HTML 可直接发给开发排查。

Time Decay Login 报表额外支持 Excel 导出：

```text
/time-decay/login-report
```

## 鉴权说明

项目通过浏览器 storage state 复用登录态：

```text
.auth/storage.json          Safu test 登录态
.auth/safurisk-prod.json    Safurisk prod 登录态
.auth/riskhub.json          RiskHub 登录态
```

Safu test / prod 支持刷新 token：

- 如果接口返回 token 过期，后端会尝试使用 refresh token 刷新。
- 如果 refresh token 也失效，需要重新登录并刷新 `.auth/`。

### Safurisk 登录过期处理

当接口返回以下错误时：

```text
code=10002
Authentication token has expired
Safurisk 登录态无效或已过期
WebSocket auth error
```

说明 Access Token 已过期。如果 Refresh Token 仍有效，后端 REST 请求会尝试自动刷新并重试；如果 Refresh Token 也失效，或者 Overview WebSocket 建连时直接鉴权失败，需要执行下面的重新登录脚本。

当前 Windows 主机不要求单独安装 Node.js，可以直接使用项目已经构建好的前端 Docker 镜像运行刷新脚本。

#### 1. 刷新 Safu test 登录态

Safu test 使用：

```text
环境：https://mercury-test.mohicanstech.com
认证文件：.auth/storage.json
```

在项目根目录执行：

```powershell
docker run --rm -it `
  --mount "type=bind,source=$($PWD.Path),target=/work" `
  --workdir /work `
  risk-data-tests-frontend `
  node scripts/refresh-safurisk-auth.mjs --profile test
```

#### 2. 刷新 Safurisk prod 登录态

Safurisk prod 使用：

```text
环境：https://safurisk.com
认证文件：.auth/safurisk-prod.json
```

在项目根目录执行：

```powershell
docker run --rm -it `
  --mount "type=bind,source=$($PWD.Path),target=/work" `
  --workdir /work `
  risk-data-tests-frontend `
  node scripts/refresh-safurisk-auth.mjs --profile prod
```

如果登录需要 MFA，可以等待脚本提示后输入验证码，也可以通过参数传入当前验证码：

```powershell
docker run --rm -it `
  --mount "type=bind,source=$($PWD.Path),target=/work" `
  --workdir /work `
  risk-data-tests-frontend `
  node scripts/refresh-safurisk-auth.mjs --profile test --code 123456
```

将 `123456` 替换为当前有效的 MFA 验证码。不要把一次性验证码写入 Git。

如果 `.env` 中安全配置了对应环境的 TOTP Secret，脚本可以自动生成验证码，无需人工输入。

刷新成功后会看到：

```text
Safurisk auth refreshed: .auth/storage.json
```

或：

```text
Safurisk auth refreshed: .auth/safurisk-prod.json
```

`.auth/` 已 bind mount 到后端容器，刷新认证文件后通常不需要重新构建或重启 Docker，直接回到页面重新执行对比即可。如果浏览器仍显示旧错误，执行一次 `Ctrl + F5` 后重试。

注意：`.env`、`.auth/storage.json`、`.auth/safurisk-prod.json` 都包含敏感认证信息，不允许打印 Token、上传到聊天工具或提交到 Git。

RiskHub：

- RiskHub 不需要 MFA。
- 如果接口提示登录态过期，会使用 `.env` 中配置的 RiskHub 用户名和密码尝试重新登录。

## 重要环境变量

| 变量 | 用途 |
|---|---|
| `SAFURISK_TEST_BASE_URL` | Safu test 环境地址 |
| `SAFURISK_TEST_STORAGE_STATE` | Safu test 登录态文件 |
| `SAFURISK_PROD_BASE_URL` | Safurisk prod 地址 |
| `SAFURISK_PROD_STORAGE_STATE` | Safurisk prod 登录态文件 |
| `RISKHUB_BASE_URL` | RiskHub 页面地址 |
| `RISKHUB_USER` / `RISKHUB_PASSWORD` | RiskHub 自动登录 |
| `SAFU_TEST_DB_*` | Safu test PostgreSQL 连接 |
| `CRM_DB_*` | CRM PostgreSQL 连接 |
| `MT_DB_*` | MT4 / MT5 MySQL 报表库连接 |
| `MT4_DB_NAME` / `MT5_DB_NAME` | MT4 / MT5 数据库名 |
| `ALERT_DAILY_MONITORING_PAGE_SIZE` | Safu Alter 接口分页大小 |

## 安全约定

以下文件和目录不要提交：

```text
.env
.auth/
artifacts/
reports/
downloads/
frontend/dist/
frontend/node_modules/
*.log
```

提交前可以检查：

```bash
git status --short
git ls-files | grep -E '(^\.env$|^\.auth/|artifacts/|reports/|downloads/)'
```

如果第二条命令有输出，说明敏感文件可能被加入了 Git，需要先处理。

## 项目目录

```text
backend/
  app/
    api/                    FastAPI 路由
    core/                   配置
    db/                     本地平台数据库模型
    services/               业务对比逻辑和报告生成

frontend/
  src/
    App.tsx                 路由和菜单
    api/                    前端 API 类型和请求封装
    pages/                  各业务模块页面
    components/             通用组件
    styles.css              全局样式

scripts/                    登录态刷新和辅助脚本
tests/                      pytest 测试
docs/                       设计文档
```

## Git 状态

本地仓库已经初始化，当前默认分支为：

```text
main
```

推送 GitHub 时建议使用 Personal Access Token 或 SSH key，不要使用账号密码。

## 排查建议

如果页面数据没有刷新：

```text
Command + Shift + R
```

如果接口提示登录态过期：

1. 重新登录对应系统。
2. 刷新 `.auth/` 下的 storage state。
3. 重启后端容器。

如果数据库对比失败：

1. 先确认 `.env` 中数据库连接是否正确。
2. 再确认只读账号是否有目标表权限。
3. 最后检查页面报告中的字段差异。

如果下载报告打不开：

1. 优先确认下载的是 `.html` 或 `.xls` 文件本身，不是错误响应。
2. 换浏览器或清理浏览器缓存后再试。
3. 查看后端日志确认报告生成接口是否成功。
