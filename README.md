# Risk Data Tests

Safurisk 风控数据准确性自动化测试骨架。

## 数据质量监控平台

当前项目已经包含一个本地 Docker 可运行的前后端监控平台 MVP：

- 前端：React + TypeScript + Ant Design + ECharts
- 后端：FastAPI + SQLAlchemy
- 数据库：PostgreSQL
- 首个 monitor：Safurisk / RiskHub 平仓资金余额走势图一致性监控
- 临时鉴权：复用 `.auth/safurisk-prod.json` 和 `.auth/riskhub.json`

启动：

```bash
cd /Users/gaojia/Desktop/code/risk-data-tests
docker compose up --build
```

打开：

```text
前端控制台：http://localhost:5173
后端 API：http://localhost:8000/api/health
Postgres：localhost:5433 / monitor / monitor / monitor
```

启动后后端会自动建表，并写入一个默认监控项：

```text
平仓资金余额走势图一致性监控
login=9900584
Safurisk mt=53
RiskHub server_id=4
symbol=GBPUSD
```

在前端 `监控项` 页面点击 `立即运行`，后端会：

1. 读取 `.auth/safurisk-prod.json` 和 `.auth/riskhub.json`。
2. 调用 Safurisk Time Decay 接口。
3. 调用 RiskHub Time Decay chart 接口。
4. 将两边响应标准化成统一时间序列。
5. 在 `-30s` 到 `480s` 窗口内做同刻对比。
6. 按 `abs_diff <= 40` 判定正常，否则异常。
7. 保存完整对比明细、finding、incident 和脱敏证据文件。

设计文档：

[docs/time-decay-monitor-design.md](docs/time-decay-monitor-design.md)

当前阶段的目标不是做传统 UI 自动化，而是：

1. 用 Playwright 作为页面数据采集器，打开页面、设置筛选条件、采集页面实际展示/接口返回/导出文件数据。
2. 用 pandas + Decimal 容差规则做字段级比对。
3. 输出可排查的差异报告。

## 快速开始

```powershell
cd D:\code\risk-data-tests
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -e .
python -m playwright install chromium
copy .env.example .env
pytest
```

`pytest` 默认运行骨架测试和可用的页面采集冒烟测试。
每次执行都会先清空 `artifacts/`、`downloads/`、`reports/` 里的旧输出，把最新测试报告写到 `reports/latest.html`，并在运行结束后自动打开报告。
如果临时不想自动打开报告，可以执行 `OPEN_TEST_REPORT=false pytest`。

需要跑真实页面采集时，配置 `.env` 后再执行：

```powershell
pytest -m e2e
```

## 打开 Safurisk / RiskHub 用户页面

如果只是想打开两个系统页面，并从页面上输入 login 进入/定位用户，执行：

```powershell
python -m risk_data_tests.open_account_pages --login 9900584 --mt 53
```

这个命令会：

1. 清空旧的 `artifacts/`、`downloads/`、`reports/` 输出。
2. 独立打开 Safurisk 和 RiskHub 两个可见浏览器窗口。
3. 在 Safurisk 的 Account Details 页面点击 `Login`，输入 login，点击 `Search`，停在账户详情页。
4. 在 RiskHub 的 Time Decay 页面输入 login，点击搜索，并停在查询到该用户的页面状态。

如果 RiskHub 要打开关联账户页，可以加：

```powershell
python -m risk_data_tests.open_account_pages --login 9900584 --mt 53 --riskhub-page linked-accounts
```

## 环境变量

复制 `.env.example` 为 `.env`，按实际环境填写。

不要提交 `.env`，里面会包含账号、TOTP secret 等敏感信息。

## 第一阶段范围

先围绕 `Client Financials` 做 4 类核对：

1. 页面字段/网络响应采集可用。
2. 页面导出文件和网络响应的一致性核对。
3. 高 PnL / 高 equity / 资金流水账户抽样检查。
4. 与 Fund Reports、Daily Snapshot、Trade Reports 的跨页面一致性核对。

## 推荐执行节奏

| 执行时机 | 范围 |
|---|---|
| 发版前 | 页面采集冒烟 + 小样本核对 |
| 每小时 | 当日增量聚合 + 高风险账户 |
| 每晚 | T-1 分区聚合 + 分层抽样 |
| 每周 | 最近 7/30 天聚合级历史回归 |
