import { Alert, App, Button, Card, Col, Input, InputNumber, Row, Select, Space, Table, Typography } from 'antd';
import { BarChart3, Database, ExternalLink, GitCompareArrows, PlayCircle, Radar, RotateCcw, Save, ShieldCheck, ShieldX, Wifi } from 'lucide-react';
import type { ReactNode } from 'react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { SafuOverviewDiff, SafuOverviewMetrics, SafuOverviewRow, SafuOverviewRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';
import { downloadFileFromUrl } from '../utils/download';

const DEFAULT_GROUP_BY = ['symbol', 'source'];
const OVERVIEW_SOURCE_FILTER_OPTIONS = [
  { label: '全部', value: 'ALL' },
  { label: 'MT4 LIVE', value: 'MT4Live' },
  { label: 'MT5 LIVE', value: 'MT5Live' },
];

type SafuOverviewView = 'overview' | 'report';
let latestSafuOverviewResult: SafuOverviewRun | null = null;

export default function SafuOverview({ view = 'overview' }: { view?: SafuOverviewView }) {
  const { message } = App.useApp();
  const [result, setResult] = useState<SafuOverviewRun | null>(() => {
    discardLegacyStoredResults();
    return latestSafuOverviewResult;
  });
  const [loading, setLoading] = useState(false);
  const [savingReport, setSavingReport] = useState(false);
  const [timeoutSeconds, setTimeoutSeconds] = useState(25);
  const [sourceFilter, setSourceFilter] = useState('ALL');
  const [groupBy, setGroupBy] = useState<string[]>(DEFAULT_GROUP_BY);
  const [symbolQuery, setSymbolQuery] = useState('');
  const [resultSourceFilter, setResultSourceFilter] = useState('ALL');
  const filteredRows = useMemo(
    () => filterOverviewRows(result?.rows ?? [], symbolQuery, resultSourceFilter),
    [result, symbolQuery, resultSourceFilter],
  );

  const run = async () => {
    latestSafuOverviewResult = null;
    setResult(null);
    setLoading(true);
    try {
      const next = await api.runSafuOverview(timeoutSeconds, sourceFilter, groupBy);
      latestSafuOverviewResult = next;
      setResult(next);
      if (next.status === 'PASS') {
        message.success('Safu Overview 对比通过');
      } else if (next.status === 'ERROR') {
        message.error(next.message || 'Safu Overview 未解析到 WebSocket 指标数据');
      } else {
        message.error(`Safu Overview 对比失败：${next.fail_rows} 个 symbol 异常`);
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : 'Safu Overview 执行失败');
    } finally {
      setLoading(false);
    }
  };

  const clearResult = () => {
    latestSafuOverviewResult = null;
    setResult(null);
  };

  const saveReport = async () => {
    if (!result) return;
    setSavingReport(true);
    try {
      const saved = await api.saveSafuOverviewReport(result);
      const next = { ...result, ...saved };
      latestSafuOverviewResult = next;
      setResult(next);
      downloadFileFromUrl(saved.download_url, saved.local_report.filename || 'safu_overview_report.html');
      message.success('Safu Overview 报告已保存到本地');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '保存本地报告失败');
    } finally {
      setSavingReport(false);
    }
  };

  if (view === 'report') {
    return (
      <Space direction="vertical" size={10} className="page safu-overview-page safu-overview-report-view">
        <div className="page-heading">
          <div>
            <div className="page-kicker">
              <BarChart3 size={14} />
              Report
            </div>
            <Typography.Title level={2}>Safu Overview 报告</Typography.Title>
            <Typography.Text type="secondary">Safu Overview WebSocket 与 MT5 持仓库按 Symbol 聚合的最近一次校验结果。</Typography.Text>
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
            <Link to="/safu-overview">
              <Button icon={<GitCompareArrows size={16} />}>返回对比执行</Button>
            </Link>
          </div>
        </div>

        {result ? (
          <SafuOverviewReport result={result} />
        ) : (
          <Card className="data-card">
            <div className="empty-state">
              <Radar size={24} />
              <strong>暂无对比结果</strong>
              <span>先执行 Safu Overview 对比，完成后可在这里查看和保存报告。</span>
              <Link to="/safu-overview">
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
    <Space direction="vertical" size={18} className="page safu-overview-page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <Wifi size={14} />
            WebSocket VS DB
          </div>
          <Typography.Title level={2}>Safu Overview</Typography.Title>
          <Typography.Text type="secondary">
            访问 Safu Overview，解析 WebSocket 返回数据，按 Symbol 聚合 NET LOTS、LONG LOTS、SHORT LOTS、NET VOLUME、COMPANY P&amp;L，并与 MT5 持仓库对比。
          </Typography.Text>
        </div>
        <div className="page-actions">
          {result ? (
            <Link to="/safu-overview/report">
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
            <span>固定访问测试环境 Overview；查询维度可手动配置，选中 Source 时按 Symbol + Source 分条对比。</span>
          </div>
          <Space size={10}>
            <span className="form-label">查询维度</span>
            <Select
              mode="multiple"
              value={groupBy}
              onChange={(value) => setGroupBy(value.some((dimension) => dimension === 'symbol' || dimension === 'coreSym') ? value : ['symbol', ...value])}
              disabled={loading}
              popupMatchSelectWidth={false}
              style={{ minWidth: 220 }}
              options={[
                { label: 'Symbol', value: 'symbol' },
                { label: 'Coresym', value: 'coreSym' },
                { label: 'Source', value: 'source' },
              ]}
            />
            <span className="form-label">Source</span>
            <Select
              value={sourceFilter}
              onChange={setSourceFilter}
              disabled={loading}
              popupMatchSelectWidth={false}
              style={{ width: 132 }}
              options={[
                { label: '全部', value: 'ALL' },
                { label: 'MT4Live', value: 'MT4Live' },
                { label: 'MT5Live', value: 'MT5Live' },
              ]}
            />
            <span className="form-label">等待秒数</span>
            <InputNumber min={8} max={90} value={timeoutSeconds} onChange={(value) => setTimeoutSeconds(Number(value || 25))} />
          </Space>
        </div>
      </Card>

      {result ? (
        <>
          <SummaryCards result={result} />
          <Alert
            type={result.status === 'PASS' ? 'success' : result.status === 'ERROR' ? 'warning' : 'error'}
            showIcon
            message={`${result.module} · ${result.status}`}
            description={`Source：${sourceLabel(result.source_filter)}；维度：${(result.group_by_labels || result.group_by || []).join(' + ') || '-'}；Safu Symbol：${result.safu_symbol_count}；DB Symbol：${result.db_symbol_count}；WebSocket 帧：${result.websocket_frame_count}；通过：${result.pass_rows}；失败：${result.fail_rows}；Safu 无数据跳过：${result.skipped_safu_missing_count ?? 0}；MT5 无交易跳过：${result.skipped_mt5_no_trade_count ?? 0}；耗时：${result.duration_ms}ms。`}
          />

          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>Symbol 聚合对比</h3>
                <span>每个 Symbol 一行，字段内同时展示 Safu WebSocket 值与 DB 值。</span>
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 10, marginBottom: 14 }}>
              <span className="form-label">Source</span>
              <Select
                value={resultSourceFilter}
                onChange={setResultSourceFilter}
                style={{ width: 130 }}
                options={OVERVIEW_SOURCE_FILTER_OPTIONS}
              />
              <span className="form-label">Symbol</span>
              <Input.Search
                allowClear
                value={symbolQuery}
                onChange={(event) => setSymbolQuery(event.target.value)}
                placeholder="输入 Symbol，例如 XAUUSD"
                style={{ width: 280 }}
              />
              <Typography.Text type="secondary">
                {filteredRows.length} / {result.rows.length}
              </Typography.Text>
            </div>
            {filteredRows.length ? (
              <OverviewTable rows={filteredRows} loading={loading} />
            ) : (
              <div className="empty-state compact-empty">没有匹配的 Symbol</div>
            )}
          </Card>

          {result.status === 'ERROR' && result.frame_samples?.length ? (
            <Card className="data-card">
              <div className="data-card-header">
                <div>
                  <h3>WebSocket 帧样例</h3>
                  <span>用于排查 Overview 实际字段名或消息结构。</span>
                </div>
              </div>
              <Table
                size="small"
                rowKey={(row) => String(row.index)}
                dataSource={result.frame_samples}
                pagination={false}
                tableLayout="fixed"
                scroll={{ x: 1180 }}
                columns={[
                  { title: 'Index', dataIndex: 'index', width: 90 },
                  { title: 'Size', dataIndex: 'size', width: 90 },
                  { title: 'Type', dataIndex: 'type', width: 100, render: textCell },
                  { title: 'Event', dataIndex: 'event', width: 260, ellipsis: true, render: textCell },
                  { title: 'Preview', dataIndex: 'sample', width: 520, ellipsis: true, render: textCell },
                  { title: 'Hex', dataIndex: 'hex_prefix', width: 280, ellipsis: true, render: textCell },
                ]}
              />
            </Card>
          ) : null}
        </>
      ) : (
        <Card className="data-card">
          <div className="empty-state">
            <Radar size={24} />
            <strong>等待执行 Safu Overview 自动化测试</strong>
            <span>点击“立即运行”后，系统会用 Playwright 打开 Overview，捕获 WebSocket 数据并与 MT5 持仓汇总做只读对比。</span>
          </div>
        </Card>
      )}
    </Space>
  );
}

function SafuOverviewReport({ result }: { result: SafuOverviewRun }) {
  const [reportSourceFilter, setReportSourceFilter] = useState('ALL');
  const [reportSymbolQuery, setReportSymbolQuery] = useState('');
  const total = result.rows.length;
  const passRate = total ? Math.round((result.pass_rows / total) * 100) : 0;
  const verdictTone = result.status === 'PASS' ? 'pass' : result.status === 'ERROR' ? 'warn' : 'fail';
  const sortedRows = filterOverviewRows(result.rows, reportSymbolQuery, reportSourceFilter).sort((left, right) => {
    const leftRank = left.result === 'PASS' ? 1 : 0;
    const rightRank = right.result === 'PASS' ? 1 : 0;
    return leftRank - rightRank;
  });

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
            <p>{result.status === 'PASS' ? `Safu Overview 与 ${result.db_source} 汇总一致。` : result.message}</p>
          </div>
          <div className={`allure-verdict allure-verdict-${verdictTone}`}>
            <span>{result.status === 'PASS' ? 'PASSED' : result.status === 'ERROR' ? 'ERROR' : 'FAILED'}</span>
            <strong>{passRate}%</strong>
            <small>Pass Rate</small>
          </div>
        </div>
        <div className="allure-meta-grid">
          <Info label="Run" value={result.run_id} />
          <Info label="WebSocket 帧" value={result.websocket_frame_count} />
          <Info label="参与行数" value={result.parsed_row_count} />
          <Info label="Source" value={sourceLabel(result.source_filter)} />
          <Info label="查询维度" value={(result.group_by_labels || result.group_by || []).join(' + ') || '-'} />
          <Info label="耗时" value={`${result.duration_ms}ms`} />
        </div>
      </Card>

      <div className="allure-summary-grid">
        <AllureMetric label="Test Cases" value={total} caption={result.include_source_dimension ? 'Symbol + Source 维度' : 'Symbol 维度'} />
        <AllureMetric label="Passed" value={result.pass_rows} caption="字段一致" tone="passed" />
        <AllureMetric label="Failed" value={result.fail_rows} caption="字段差异" tone="failed" />
        <AllureMetric label="Safu Symbols" value={result.safu_symbol_count} caption="Source 聚合" />
        <AllureMetric label="DB Symbols" value={result.db_symbol_count} caption={result.source_filter === 'ALL' ? 'MT4 + MT5' : result.source_filter} />
      </div>

      <LastQuoteToleranceReport />

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Test Cases</h3>
            <span>每一行代表一个 Symbol 的 Overview 与数据库聚合值对比；失败数据排在前面，成功数据排在后面。</span>
          </div>
          <StatusBadge status={result.status} />
        </div>
        <div className="overview-report-toolbar">
          <span className="form-label">Source</span>
          <Select
            value={reportSourceFilter}
            onChange={setReportSourceFilter}
            style={{ width: 140 }}
            options={OVERVIEW_SOURCE_FILTER_OPTIONS}
          />
          <span className="form-label">Symbol</span>
          <Input.Search
            allowClear
            value={reportSymbolQuery}
            onChange={(event) => setReportSymbolQuery(event.target.value)}
            placeholder="输入 Symbol，例如 XAUUSD"
            style={{ width: 240 }}
          />
          <Typography.Text type="secondary">{sortedRows.length} / {result.rows.length}</Typography.Text>
        </div>
        <OverviewTable rows={sortedRows} pageSize={20} />
      </Card>
    </div>
  );
}

function SummaryCards({ result }: { result: SafuOverviewRun }) {
  return (
    <Row gutter={[16, 16]}>
      <Col xs={12} md={6}>
        <MetricCard
          className={result.status === 'PASS' ? 'metric-pass' : result.status === 'ERROR' ? 'metric-warn' : 'metric-error'}
          title="测试结果"
          value={result.status}
          icon={result.status === 'PASS' ? <ShieldCheck size={18} /> : <ShieldX size={18} />}
        />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className="metric-info" title="Safu Symbol" value={result.safu_symbol_count} icon={<Radar size={18} />} />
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
  icon: ReactNode;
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
          <div className="metric-note">Safu Overview</div>
        </div>
      </div>
    </Card>
  );
}

function OverviewTable({ rows, loading = false, pageSize = 20 }: { rows: SafuOverviewRow[]; loading?: boolean; pageSize?: number }) {
  return (
    <div className="table-wrap safu-overview-table">
      <Table
        rowKey="key"
        loading={loading}
        dataSource={rows}
        tableLayout="fixed"
        scroll={{ x: 3090, y: 'calc(100vh - 350px)' }}
        rowClassName={(row) => (row.result === 'PASS' ? 'overview-row-pass' : 'overview-row-fail')}
        pagination={{
          total: rows.length,
          pageSize,
          hideOnSinglePage: false,
          showSizeChanger: false,
          showTotal: (total) => `共 ${total} 条`,
        }}
        expandable={{
          expandedRowRender: (row) => <DiffDetails row={row} />,
          rowExpandable: (row) => row.diffs.length > 0,
        }}
        columns={[
          { title: '结果', dataIndex: 'result', width: 82, fixed: 'left', render: (value: string) => <StatusBadge status={value} /> },
          { title: 'Symbol', dataIndex: 'symbol', width: 125, fixed: 'left', ellipsis: true },
          { title: 'Source', dataIndex: 'source', width: 92, fixed: 'left', ellipsis: true, render: textCell },
          { title: 'NET LOTS', width: 120, align: 'right' as const, render: (_value, row) => metricPair(row, 'net_lots') },
          { title: 'LONG LOTS', width: 120, align: 'right' as const, render: (_value, row) => metricPair(row, 'long_lots') },
          { title: 'SHORT LOTS', width: 120, align: 'right' as const, render: (_value, row) => metricPair(row, 'short_lots') },
          { title: 'NET VOLUME', width: 130, align: 'right' as const, render: (_value, row) => metricPair(row, 'net_volume') },
          { title: 'COMPANY P&L', width: 140, align: 'right' as const, render: (_value, row) => metricPair(row, 'company_pnl') },
          { title: 'MARKET VOLUME USD', width: 155, align: 'right' as const, render: (_value, row) => metricPair(row, 'market_volume_usd') },
          { title: 'LAST QUOTE', width: 125, align: 'right' as const, render: (_value, row) => metricPair(row, 'last_quote') },
          { title: 'CLOSE LOTS', width: 120, align: 'right' as const, render: (_value, row) => metricPair(row, 'close_lots') },
          { title: 'LONG VWAP', width: 130, align: 'right' as const, render: (_value, row) => metricPair(row, 'long_vwap') },
          { title: 'SHORT VWAP', width: 130, align: 'right' as const, render: (_value, row) => metricPair(row, 'short_vwap') },
          { title: 'PROFIT PER MILLION', width: 160, align: 'right' as const, render: (_value, row) => metricPair(row, 'profit_per_million') },
          { title: 'UNREALISED EOD', width: 145, align: 'right' as const, render: (_value, row) => metricPair(row, 'unrealised_eod') },
          { title: 'REALISED EOD', width: 140, align: 'right' as const, render: (_value, row) => metricPair(row, 'realised_eod') },
          { title: 'UNREALISED MT', width: 145, align: 'right' as const, render: (_value, row) => metricPair(row, 'unrealised_mt') },
          { title: 'REALISED MT', width: 130, align: 'right' as const, render: (_value, row) => metricPair(row, 'realised_mt') },
          { title: 'SWAP EOD', width: 130, align: 'right' as const, render: (_value, row) => metricPair(row, 'swap_eod') },
          { title: 'VOLUME TRADED USD', width: 155, align: 'right' as const, render: (_value, row) => metricPair(row, 'volume_traded_usd') },
          { title: 'COMMISSION', width: 135, align: 'right' as const, render: (_value, row) => metricPair(row, 'commission') },
          { title: 'REBATE', width: 150, render: () => <span className="overview-pending-field">开发正在优化中，待接入</span> },
          { title: '对比概览', dataIndex: 'diffs', width: 135, fixed: 'right', render: (_diffs, row) => <ComparisonSummary row={row} /> },
        ]}
      />
    </div>
  );
}

function metricPair(row: SafuOverviewRow, field: keyof Pick<SafuOverviewMetrics, 'net_lots' | 'long_lots' | 'short_lots' | 'net_volume' | 'market_volume_usd' | 'last_quote' | 'close_lots' | 'long_vwap' | 'short_vwap' | 'profit_per_million' | 'unrealised_eod' | 'realised_eod' | 'unrealised_mt' | 'realised_mt' | 'swap_eod' | 'volume_traded_usd' | 'commission' | 'company_pnl'>) {
  const valueFormatter = [
    'market_volume_usd', 'last_quote', 'long_vwap', 'short_vwap', 'profit_per_million',
    'unrealised_eod', 'realised_eod', 'unrealised_mt', 'realised_mt', 'swap_eod', 'volume_traded_usd', 'commission', 'company_pnl',
  ].includes(field) ? fixedTwoDecimalCell : numberCell;
  return (
    <ComparePair
      leftLabel="Safu"
      leftValue={row.safu?.[field]}
      rightLabel="DB"
      rightValue={row.db?.[field]}
      mismatch={hasDiff(row, field)}
      valueFormatter={valueFormatter}
    />
  );
}

function LastQuoteToleranceReport() {
  return (
    <Card className="allure-panel">
      <div className="allure-panel-head">
        <div>
          <h3>LAST QUOTE 容差说明</h3>
          <span>用于说明实时行情字段的测试允许偏差，不额外生成逐 Symbol 对比数据。</span>
        </div>
      </div>
      <Alert
        type="info"
        showIcon
        message="容差范围：DB Last Quote 的 ±0.05%（±5 bps）"
        description="LAST QUOTE 为实时变动行情，Safu WebSocket 与数据库的采集时刻不同，允许两者存在不超过 DB Last Quote 绝对值 0.05% 的偏差；为避免接近 0 的报价容差为 0，最小绝对容差为 0.000001。超出该范围时判定为失败。"
      />
    </Card>
  );
}

function ComparePair({
  leftLabel,
  leftValue,
  rightLabel,
  rightValue,
  mismatch = false,
  valueFormatter = numberCell,
}: {
  leftLabel: string;
  leftValue: unknown;
  rightLabel: string;
  rightValue: unknown;
  mismatch?: boolean;
  valueFormatter?: (value: unknown) => string;
}) {
  return (
    <div className={mismatch ? 'compare-pair compare-pair-mismatch' : 'compare-pair'}>
      <span>{leftLabel}</span>
      <b>{valueFormatter(leftValue)}</b>
      <span>{rightLabel}</span>
      <b>{valueFormatter(rightValue)}</b>
    </div>
  );
}

function DiffDetails({ row }: { row: SafuOverviewRow }) {
  const totalFields = Object.keys(OVERVIEW_FIELD_LABELS).length;
  const passedFields = Math.max(0, totalFields - row.diffs.length);
  return (
    <div className="overview-diff-panel">
      <div className="overview-diff-panel-head">
        <div>
          <strong>{row.symbol} / {row.source} · 失败字段明细</strong>
          <span>只展示不一致字段；红色数值表示该项未通过。</span>
        </div>
        <div className="overview-diff-counts">
          <span className="overview-count overview-count-pass">{passedFields} 项通过</span>
          <span className="overview-count overview-count-fail">{row.diffs.length} 项失败</span>
        </div>
      </div>
      <div className="overview-diff-sheet-wrap">
        <table className="overview-diff-sheet">
          <thead><tr><th>字段</th><th>Safu</th><th>DB</th><th>比较差值</th><th>容差</th><th>模式</th><th>说明</th></tr></thead>
          <tbody>
            {row.diffs.map((diff) => (
              <tr key={`${row.key}:${diff.field}`}>
                <td><strong>{diff.label || diff.field}</strong></td>
                <td className="num fail-value">{overviewDiffNumberCell(diff.safu, diff)}</td>
                <td className="num fail-value">{overviewDiffNumberCell(diff.db, diff)}</td>
                <td className="num fail-value">{overviewDiffNumberCell(diff.diff, diff)}</td>
                <td className="num">{overviewToleranceCell(diff)}</td>
                <td>{diff.comparison_mode === 'inverse_sign' ? '反向比较' : diff.comparison_mode === 'absolute_value' ? '绝对值比较' : '直接比较'}</td>
                <td>{diff.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ComparisonSummary({ row }: { row: SafuOverviewRow }) {
  const failed = row.diffs?.length || 0;
  return (
    <div className={failed ? 'overview-comparison-summary overview-comparison-summary-fail' : 'overview-comparison-summary overview-comparison-summary-pass'}>
      <strong>{failed ? `${failed} FAIL` : 'PASS'}</strong>
      <span>{failed ? '展开明细' : '全部一致'}</span>
    </div>
  );
}

const OVERVIEW_FIELD_LABELS: Record<string, string> = {
  net_lots: 'NET LOTS', long_lots: 'LONG LOTS', short_lots: 'SHORT LOTS', net_volume: 'NET VOLUME',
  company_pnl: 'COMPANY P&L', market_volume_usd: 'MARKET VOLUME USD', last_quote: 'LAST QUOTE', close_lots: 'CLOSE LOTS',
  long_vwap: 'LONG VWAP',
  short_vwap: 'SHORT VWAP',
  profit_per_million: 'PROFIT PER MILLION',
  unrealised_eod: 'UNREALISED EOD', realised_eod: 'REALISED EOD', unrealised_mt: 'UNREALISED MT', realised_mt: 'REALISED MT', swap_eod: 'SWAP EOD', volume_traded_usd: 'VOLUME TRADED USD',
  commission: 'COMMISSION',
};

function hasDiff(row: SafuOverviewRow, field: string) {
  return (row.diffs || []).some((diff) => diff.field === field);
}

function Info({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="basic-info-row">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function AllureMetric({
  label,
  value,
  caption,
  tone = 'info',
}: {
  label: string;
  value: ReactNode;
  caption: string;
  tone?: 'passed' | 'failed' | 'broken' | 'warning' | 'info';
}) {
  return (
    <div className={`allure-metric allure-metric-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{caption}</small>
    </div>
  );
}

function numberCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  return number.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function fixedTwoDecimalCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  const normalized = Object.is(number, -0) ? 0 : number;
  return normalized.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function overviewDiffNumberCell(value: unknown, diff: Pick<SafuOverviewDiff, 'field'>) {
  return diff.field === 'realised_mt' || diff.field === 'volume_traded_usd' ? fixedTwoDecimalCell(value) : numberCell(value);
}

function overviewToleranceCell(diff: Pick<SafuOverviewDiff, 'tolerance' | 'tolerance_mode' | 'tolerance_ratio'>) {
  if (diff.tolerance_mode === 'relative' && diff.tolerance_ratio) {
    return `${numberCell(diff.tolerance)} (${numberCell(diff.tolerance_ratio * 10_000)} bps)`;
  }
  return numberCell(diff.tolerance);
}

function sourceLabel(value: unknown) {
  const raw = String(value || 'ALL');
  if (raw === 'MT4Live') return 'MT4Live';
  if (raw === 'MT5Live') return 'MT5Live';
  return '全部';
}

function textCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

function filterRowsBySymbol(rows: SafuOverviewRow[], query: string) {
  const normalized = query.trim().toUpperCase();
  if (!normalized) return rows;
  return rows.filter((row) => String(row.symbol || '').toUpperCase().includes(normalized));
}

function filterOverviewRows(rows: SafuOverviewRow[], symbolQuery: string, sourceFilter: string) {
  const bySymbol = filterRowsBySymbol(rows, symbolQuery);
  if (sourceFilter === 'ALL') return bySymbol;
  const expected = sourceFilter.toUpperCase().replace(/\s+/g, '');
  return bySymbol.filter((row) => String(row.source || '').toUpperCase().replace(/\s+/g, '') === expected);
}

function discardLegacyStoredResults() {
  try {
    Object.keys(sessionStorage)
      .filter((key) => key.startsWith('safu-overview:last-run:'))
      .forEach((key) => sessionStorage.removeItem(key));
  } catch {
    // Storage may be disabled by browser policy. Overview does not depend on it.
  }
}
