import { Alert, App, Button, Card, Col, Row, Space, Table, Typography } from 'antd';
import { BarChart3, Database, ExternalLink, GitCompareArrows, PlayCircle, RotateCcw, Save, ShieldCheck, ShieldX, UsersRound } from 'lucide-react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { ActiveTraderRow, ActiveTradersRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';
import { downloadFileFromUrl } from '../utils/download';

const ACTIVE_TRADERS_STORAGE_KEY = 'active-traders:last-run';

type ActiveTradersView = 'overview' | 'report';

export default function ActiveTraders({ view = 'overview' }: { view?: ActiveTradersView }) {
  const { message } = App.useApp();
  const [result, setResult] = useState<ActiveTradersRun | null>(() => loadStoredActiveTradersResult());
  const [loading, setLoading] = useState(false);
  const [savingReport, setSavingReport] = useState(false);

  const failedRows = useMemo(() => result?.rows.filter((row) => row.result !== 'PASS') ?? [], [result]);

  const clearResult = () => {
    setResult(null);
    sessionStorage.removeItem(ACTIVE_TRADERS_STORAGE_KEY);
  };

  const run = async () => {
    setLoading(true);
    try {
      const next = await api.runActiveTraders(100);
      setResult(next);
      sessionStorage.setItem(ACTIVE_TRADERS_STORAGE_KEY, JSON.stringify(next));
      if (next.status === 'PASS') {
        message.success('今日活跃用户对比通过');
      } else {
        message.error(`今日活跃用户对比失败：${next.fail_rows} 条异常`);
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : '今日活跃用户执行失败');
    } finally {
      setLoading(false);
    }
  };

  const saveReport = async () => {
    if (!result) return;
    setSavingReport(true);
    try {
      const filename = `active-traders-report-${result.run_id}.html`;
      const saved = await api.saveActiveTradersReport(result);
      const next = { ...result, ...saved };
      setResult(next);
      sessionStorage.setItem(ACTIVE_TRADERS_STORAGE_KEY, JSON.stringify(next));
      downloadFileFromUrl(saved.download_url, filename);
      message.success('今日活跃用户报告已保存到本地');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '保存本地报告失败');
    } finally {
      setSavingReport(false);
    }
  };

  if (view === 'report') {
    return (
      <Space direction="vertical" size={18} className="page">
        <div className="page-heading">
          <div>
            <div className="page-kicker">
              <BarChart3 size={14} />
              Report
            </div>
            <Typography.Title level={2}>今日活跃用户报告</Typography.Title>
            <Typography.Text type="secondary">Top 100 活跃用户接口与数据库账号映射的最近一次校验结果。</Typography.Text>
          </div>
          <div className="page-actions">
            <Button type="primary" icon={<Save size={16} />} onClick={saveReport} loading={savingReport} disabled={!result}>
              保存本地报告
            </Button>
            {result?.local_report_url ? (
              <Button icon={<ExternalLink size={16} />} href={result.local_report_url} target="_blank">
                打开本地报告
              </Button>
            ) : null}
            <Link to="/active-traders">
              <Button icon={<GitCompareArrows size={16} />}>返回对比执行</Button>
            </Link>
          </div>
        </div>

        {result ? (
          <ActiveTradersReport result={result} failedRows={failedRows} />
        ) : (
          <Card className="data-card">
            <div className="empty-state">
              <UsersRound size={24} />
              <strong>暂无对比结果</strong>
              <span>先执行今日活跃用户对比，完成后可在这里查看和保存报告。</span>
              <Link to="/active-traders">
                <Button type="primary" icon={<PlayCircle size={16} />}>
                  去执行对比
                </Button>
              </Link>
            </div>
          </Card>
        )}
      </Space>
    );
  }

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <UsersRound size={14} />
            API VS DB
          </div>
          <Typography.Title level={2}>今日活跃用户</Typography.Title>
          <Typography.Text type="secondary">
            请求 top-bottom-traders 导出的今日活跃 100 个用户，根据接口 group 映射 mt_server，并校验账号表与用户详情表。
          </Typography.Text>
        </div>
        <div className="page-actions">
          {result ? (
            <Link to="/active-traders/report">
              <Button icon={<BarChart3 size={16} />}>查看报告</Button>
            </Link>
          ) : null}
          <Button icon={<RotateCcw size={16} />} onClick={clearResult} disabled={loading || !result}>
            清空结果
          </Button>
          <Button type="primary" icon={<PlayCircle size={16} />} onClick={run} loading={loading}>
            立即运行
          </Button>
        </div>
      </div>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>对比范围</h3>
            <span>固定请求今日活跃 Top 100，校验 base_group、base_accounts_xx、base_users_xx；数据库只读查询，不创建任何表。</span>
          </div>
        </div>
      </Card>

      {result ? (
        <>
          <MetricGrid result={result} />
          <Alert
            type={result.status === 'PASS' ? 'success' : 'error'}
            showIcon
            message={`${result.module} · ${result.status}`}
            description={`接口行数：${result.total_rows}；通过：${result.pass_rows}；失败：${result.fail_rows}；耗时：${result.duration_ms}ms。`}
          />
          <ActiveTradersTable rows={result.rows} loading={loading} />
        </>
      ) : (
        <Card className="data-card">
          <div className="empty-state">
            <UsersRound size={24} />
            <strong>等待执行今日活跃用户自动化测试</strong>
            <span>点击“立即运行”后，系统会请求今日活跃 Top 100 用户接口，并与数据库账号映射做只读对比。</span>
          </div>
        </Card>
      )}
    </Space>
  );
}

function ActiveTradersReport({ result, failedRows }: { result: ActiveTradersRun; failedRows: ActiveTraderRow[] }) {
  const passRate = result.total_rows ? Math.round((result.pass_rows / result.total_rows) * 100) : 0;
  const verdictTone = result.status === 'PASS' ? 'pass' : 'fail';
  return (
    <div className="allure-report-page">
      <Card className="allure-hero-card">
        <div className="allure-hero">
          <div>
            <div className="allure-kicker">
              <BarChart3 size={15} />
              结果概览
            </div>
            <h2>执行结果</h2>
            <p>{result.status === 'PASS' ? '今日活跃用户接口与数据库账号映射一致。' : '今日活跃用户自动化测试发现接口 / 数据库映射异常。'}</p>
          </div>
          <div className={`allure-verdict allure-verdict-${verdictTone}`}>
            <span>{result.status === 'PASS' ? 'PASSED' : 'FAILED'}</span>
            <strong>{passRate}%</strong>
            <small>Pass Rate</small>
          </div>
        </div>
        <div className="allure-meta-grid">
          <Info label="Run" value={result.run_id} />
          <Info label="接口" value="top-bottom-traders/export" />
          <Info label="Limit" value={result.request.limit} />
          <Info label="耗时" value={`${result.duration_ms}ms`} />
          <Info label="本地报告" value={result.local_report?.latest_path || '未保存'} />
        </div>
      </Card>

      <div className="allure-summary-grid">
        <AllureMetric label="Test Cases" value={result.total_rows} caption="Top 100 rows" />
        <AllureMetric label="Passed" value={result.pass_rows} caption="login 存在" tone="passed" />
        <AllureMetric label="Failed" value={result.fail_rows} caption="映射或账号缺失" tone="failed" />
        <AllureMetric label="Groups" value={result.group_count} caption="接口 group 数" />
        <AllureMetric label="MT Servers" value={result.mt_server_count} caption="映射平台数" />
      </div>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Test Cases</h3>
            <span>每一行代表接口返回的一条 login/group 记录，校验 group 映射、账号表和用户详情表</span>
          </div>
          <StatusBadge status={result.status} />
        </div>
        <ActiveTradersTable rows={result.rows} />
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Failure Details</h3>
            <span>只展示未通过的数据</span>
          </div>
        </div>
        <ActiveTradersTable rows={failedRows} pageSize={8} />
      </Card>
    </div>
  );
}

function MetricGrid({ result }: { result: ActiveTradersRun }) {
  return (
    <Row gutter={[16, 16]}>
      <Col xs={12} md={6}>
        <MetricCard
          className={result.status === 'PASS' ? 'metric-pass' : 'metric-error'}
          title="测试结果"
          value={result.status}
          icon={result.status === 'PASS' ? <ShieldCheck size={18} /> : <ShieldX size={18} />}
        />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className="metric-info" title="接口行数" value={result.total_rows} icon={<UsersRound size={18} />} />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className="metric-pass" title="通过" value={result.pass_rows} icon={<ShieldCheck size={18} />} />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className={result.fail_rows ? 'metric-error' : 'metric-pass'} title="失败" value={result.fail_rows} icon={<Database size={18} />} />
      </Col>
    </Row>
  );
}

function MetricCard({
  title,
  value,
  icon,
  className,
}: {
  title: string;
  value: number | string;
  icon: React.ReactNode;
  className: string;
}) {
  return (
    <Card className={`metric-card ${className}`}>
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{value}</div>
          <div className="metric-note">今日活跃用户</div>
        </div>
      </div>
    </Card>
  );
}

function ActiveTradersTable({ rows, loading = false, pageSize = 12 }: { rows: ActiveTraderRow[]; loading?: boolean; pageSize?: number }) {
  return (
    <div className="table-wrap active-traders-table">
      <Table
        rowKey="key"
        loading={loading}
        dataSource={rows}
        tableLayout="fixed"
        scroll={{ x: 2050 }}
        pagination={{
          total: rows.length,
          pageSize,
          hideOnSinglePage: false,
          showSizeChanger: false,
          showTotal: (total) => `共 ${total} 条`,
        }}
        columns={[
          { title: '结果', dataIndex: 'result', width: 82, fixed: 'left', render: (value: string) => <StatusBadge status={value} /> },
          { title: 'Login', dataIndex: 'login', width: 92 },
          { title: 'Name', width: 180, render: (_value, row) => activePair(row, 'account_name', row.safu_account_name || row.api_name, row.crm_account_name) },
          { title: 'API Group', dataIndex: 'api_group', width: 126, ellipsis: true },
          { title: 'MT Group', width: 150, render: (_value, row) => activePair(row, 'mt_group', row.safu_group, row.crm_mt_group_name) },
          { title: 'Leverage', width: 108, render: (_value, row) => activePair(row, 'leverage', row.leverage, row.crm_leverage) },
          { title: 'Register', width: 152, render: (_value, row) => activePair(row, 'register', row.register_date, row.crm_register) },
          { title: 'Profit', width: 122, render: (_value, row) => activePair(row, 'profit', row.safu_profit, row.crm_profit) },
          { title: 'MT', width: 105, render: (_value, row) => <ActiveCompactCell primary={row.account_mt_server || row.user_mt_server || '-'} secondary={`候选 ${(row.candidate_mt_servers || []).join(', ') || '-'}`} /> },
          { title: '命中表', width: 170, render: (_value, row) => <ActiveCompactCell primary={row.account_table} secondary={row.user_table} /> },
          { title: '字段差异', dataIndex: 'compare_diffs', width: 160, render: diffCell },
          { title: 'Last Trade', dataIndex: 'last_trade_date', width: 126, ellipsis: true, render: textCell },
          { title: 'Country', dataIndex: 'country', width: 86, ellipsis: true, render: textCell },
          { title: 'Company P&L', dataIndex: 'company_pnl', width: 106, align: 'right' as const, render: numberCell },
          { title: 'Market Vol.', dataIndex: 'market_volume_usd', width: 106, align: 'right' as const, render: numberCell },
          { title: '说明', dataIndex: 'message', width: 150, ellipsis: true },
        ]}
      />
    </div>
  );
}

function activePair(row: ActiveTraderRow, field: string, safuValue: unknown, crmValue: unknown) {
  return (
    <ActiveComparePair
      leftLabel="Safu"
      leftValue={safuValue}
      rightLabel="CRM"
      rightValue={crmValue}
      mismatch={hasActiveDiff(row, field)}
    />
  );
}

function ActiveComparePair({
  leftLabel,
  leftValue,
  rightLabel,
  rightValue,
  mismatch = false,
}: {
  leftLabel: string;
  leftValue: unknown;
  rightLabel: string;
  rightValue: unknown;
  mismatch?: boolean;
}) {
  return (
    <div className={mismatch ? 'compare-pair compare-pair-mismatch' : 'compare-pair'} title={mismatch ? `${textCell(leftValue)} / ${textCell(rightValue)}` : undefined}>
      <span>{leftLabel}</span>
      <b>{textCell(leftValue)}</b>
      <span>{rightLabel}</span>
      <b>{textCell(rightValue)}</b>
    </div>
  );
}

function ActiveCompactCell({
  primary,
  secondary,
}: {
  primary: React.ReactNode;
  secondary?: React.ReactNode;
}) {
  return (
    <div className="compact-cell">
      <span className="compact-cell-primary">{primary || '-'}</span>
      {secondary ? <small>{secondary}</small> : null}
    </div>
  );
}

function hasActiveDiff(row: ActiveTraderRow, field: string) {
  return (row.compare_diffs || []).some((item) => item.field === field);
}

function AllureMetric({
  label,
  value,
  caption,
  tone = 'neutral',
}: {
  label: string;
  value: number | string;
  caption: string;
  tone?: 'neutral' | 'passed' | 'failed' | 'broken' | 'warning';
}) {
  return (
    <div className={`allure-metric allure-metric-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{caption}</small>
    </div>
  );
}

function Info({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function loadStoredActiveTradersResult(): ActiveTradersRun | null {
  try {
    const raw = sessionStorage.getItem(ACTIVE_TRADERS_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as ActiveTradersRun;
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.rows)) return null;
    return parsed;
  } catch {
    return null;
  }
}

function textCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  return String(value);
}

function numberCell(value: number | null) {
  if (value === null || value === undefined) return '-';
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function diffCell(value: ActiveTraderRow['compare_diffs']) {
  if (!value || value.length === 0) return '无';
  return (
    <div className="field-diff-list">
      {value.map((item) => (
        <div className="field-diff-item" key={item.field}>
          <strong>{item.field}</strong>
          <span>Safu: {textCell(item.safu)}</span>
          <span>CRM: {textCell(item.crm)}</span>
        </div>
      ))}
    </div>
  );
}
