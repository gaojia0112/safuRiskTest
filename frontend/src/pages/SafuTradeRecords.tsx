import { Alert, App, Button, Card, Col, Row, Space, Table, Typography } from 'antd';
import { BarChart3, Database, ExternalLink, GitCompareArrows, PlayCircle, RotateCcw, Save, ShieldCheck, ShieldX } from 'lucide-react';
import type { ReactNode } from 'react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { SafuTradeCompareRow, SafuTradeDiff, SafuTradeRecordRow, SafuTradeRecordsRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';
import { downloadFileFromUrl } from '../utils/download';

const STORAGE_KEY = 'safu-trade-records:last-run';

type SafuTradeRecordsView = 'overview' | 'report';

export default function SafuTradeRecords({ view = 'overview' }: { view?: SafuTradeRecordsView }) {
  const { message } = App.useApp();
  const [result, setResult] = useState<SafuTradeRecordsRun | null>(() => loadStoredResult());
  const [loading, setLoading] = useState(false);
  const [savingReport, setSavingReport] = useState(false);
  const failedRows = useMemo(() => result?.rows.filter((row) => row.result !== 'PASS') ?? [], [result]);

  const run = async () => {
    setLoading(true);
    try {
      const next = await api.runSafuTradeRecords();
      setResult(next);
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      if (next.status === 'PASS') {
        message.success('平仓交易记录对比通过');
      } else {
        message.error(`平仓交易记录对比未通过，发现 ${next.fail_rows} 条异常`);
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : '平仓交易记录对比执行失败');
    } finally {
      setLoading(false);
    }
  };

  const clearResult = () => {
    setResult(null);
    sessionStorage.removeItem(STORAGE_KEY);
  };

  const saveReport = async () => {
    if (!result) return;
    setSavingReport(true);
    try {
      const filename = `safu-trade-records-report-${result.run_id}.html`;
      const saved = await api.saveSafuTradeRecordsReport(result);
      const next = { ...result, ...saved };
      setResult(next);
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      downloadFileFromUrl(saved.download_url, filename);
      message.success('平仓交易记录报告已保存到本地');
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
            <Typography.Title level={2}>平仓交易记录报告</Typography.Title>
            <Typography.Text type="secondary">
              Safu 平仓交易与 MT4 / MT5 报表库的最近一次对比结果。
            </Typography.Text>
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
            <Link to="/safu-alter/trade-records">
              <Button icon={<GitCompareArrows size={16} />}>返回平仓交易记录对比</Button>
            </Link>
          </div>
        </div>

        {result ? (
          <SafuTradeRecordsReport result={result} failedRows={failedRows} />
        ) : (
          <Card className="data-card">
            <div className="empty-state">
              <BarChart3 size={24} />
              <strong>暂无对比结果</strong>
              <span>先执行平仓交易记录对比，完成后可在这里查看和保存报告。</span>
              <Link to="/safu-alter/trade-records">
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
            <GitCompareArrows size={14} />
            MT Close Trades
          </div>
          <Typography.Title level={2}>平仓交易记录对比</Typography.Title>
          <Typography.Text type="secondary">
            基于 Safu monitoring case 列表，根据 mt=41 / mt=51 分别查询 MT4 / MT5 报表库，并与 Safu 平仓交易接口逐笔校验。
          </Typography.Text>
        </div>
        <div className="page-actions">
          {result ? (
            <Link to="/safu-alter/trade-records/report">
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
            <span>固定请求 risk-alert/cases monitoring；mt=41 查询 MT4_TRADES，mt=51 查询 mt5_orders_history。</span>
          </div>
        </div>
      </Card>

      {result ? (
        <>
          <SummaryCards result={result} />
          <Alert
            type={result.status === 'PASS' ? 'success' : 'error'}
            showIcon
            message={`${result.module} · ${result.status}`}
            description={`接口 case：${result.total_api_cases}；MT 账户：${result.target_accounts ?? result.target_cases}；Safu trades：${result.total_api_trade_rows ?? 0}；DB trades：${result.total_trade_rows}；耗时：${result.duration_ms}ms。`}
          />

          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>Login 平仓交易记录对比</h3>
                <span>每个 login / MT 一行，展开后按 trade / ticket 展示 Safu 接口值与数据库值。</span>
              </div>
            </div>
            <TradeRecordsTable rows={result.rows} loading={loading} />
          </Card>

          {failedRows.length ? (
            <Card className="data-card">
              <div className="data-card-header">
                <div>
                  <h3>失败明细</h3>
                  <span>仅展示未通过的 case，方便快速定位给开发。</span>
                </div>
              </div>
              <TradeRecordsTable rows={failedRows} pageSize={8} />
            </Card>
          ) : null}
        </>
      ) : (
        <Card className="data-card">
          <div className="empty-state">
            <Database size={24} />
            <strong>等待执行平仓交易记录对比</strong>
            <span>点击“立即运行”后，会拉取 Safu monitoring case，并查询 MT4 / MT5 最近 1 个月已关闭交易做只读对比。</span>
          </div>
        </Card>
      )}
    </Space>
  );
}

function SafuTradeRecordsReport({ result, failedRows }: { result: SafuTradeRecordsRun; failedRows: SafuTradeRecordRow[] }) {
  const total = result.rows.length;
  const passRate = total ? Math.round((result.pass_rows / total) * 100) : 0;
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
            <p>{result.status === 'PASS' ? 'Safu 平仓交易记录与 MT4 / MT5 数据一致。' : '平仓交易记录自动化测试发现 Safu / MT 数据差异。'}</p>
          </div>
          <div className={`allure-verdict allure-verdict-${verdictTone}`}>
            <span>{result.status === 'PASS' ? 'PASSED' : 'FAILED'}</span>
            <strong>{passRate}%</strong>
            <small>Pass Rate</small>
          </div>
        </div>
        <div className="allure-meta-grid">
          <Info label="Run" value={result.run_id} />
          <Info label="子模块" value="平仓交易记录对比" />
          <Info label="Source" value={result.source_filter} />
          <Info label="Position" value="close" />
          <Info label="时间范围" value={tradeWindowText(result)} />
          <Info label="本地报告" value={result.local_report?.latest_path || '未保存'} />
        </div>
      </Card>

      <div className="allure-summary-grid">
        <AllureMetric label="Test Cases" value={total} caption="login / MT 维度" />
        <AllureMetric label="Passed" value={result.pass_rows} caption="逐笔一致" tone="passed" />
        <AllureMetric label="Failed" value={result.fail_rows} caption="存在缺失或字段差异" tone="failed" />
        <AllureMetric label="Safu Trades" value={result.total_api_trade_rows} caption="接口平仓订单" />
        <AllureMetric label="DB Trades" value={result.total_trade_rows} caption="MT4 / MT5 平仓订单" />
      </div>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Test Cases</h3>
            <span>每一行代表一个 login / MT 平仓交易记录对比结果</span>
          </div>
          <StatusBadge status={result.status} />
        </div>
        <TradeRecordsTable rows={result.rows} />
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Failure Details</h3>
            <span>仅展示未通过的 login，展开后可查看 trade / ticket 级别字段差异</span>
          </div>
          <StatusBadge status={failedRows.length ? 'FAIL' : 'PASS'} />
        </div>
        {failedRows.length ? <TradeRecordsTable rows={failedRows} pageSize={8} /> : <div className="empty-state compact-empty">暂无失败明细</div>}
      </Card>
    </div>
  );
}

function SummaryCards({ result }: { result: SafuTradeRecordsRun }) {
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
        <MetricCard className="metric-info" title="MT Case" value={result.target_cases} icon={<GitCompareArrows size={18} />} />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className="metric-pass" title="通过" value={result.pass_rows} icon={<ShieldCheck size={18} />} />
      </Col>
      <Col xs={12} md={6}>
        <MetricCard className={result.fail_rows ? 'metric-error' : 'metric-pass'} title="失败" value={result.fail_rows} icon={<ShieldX size={18} />} />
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
          <div className="metric-note">MT Close Trades</div>
        </div>
      </div>
    </Card>
  );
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

function TradeRecordsTable({ rows, loading = false, pageSize = 12 }: { rows: SafuTradeRecordRow[]; loading?: boolean; pageSize?: number }) {
  return (
    <div className="table-wrap trade-records-table">
      <Table
        size="middle"
        rowKey="key"
        loading={loading}
        dataSource={rows}
        tableLayout="fixed"
        scroll={{ x: 1180 }}
        pagination={{
          total: rows.length,
          pageSize,
          hideOnSinglePage: false,
          showSizeChanger: false,
          showTotal: (total) => `共 ${total} 条`,
        }}
        expandable={{
          expandedRowRender: (row) => <ExpandedDetails row={row} />,
          rowExpandable: (row) => row.compare_diffs.length > 0 || row.trades.length > 0,
        }}
        columns={[
          { title: '结果', dataIndex: 'result', width: 86, fixed: 'left', render: (value: string) => <StatusBadge status={value} /> },
          {
            title: 'Login / MT',
            width: 130,
            render: (_value, row) => (
              <CompactCell primary={valueCell(row.login)} secondary={`${row.source} · MT ${valueCell(row.mt)} · ${row.db_source || 'DB'}`} />
            ),
          },
          {
            title: 'Cases',
            width: 120,
            render: (_value, row) => <CompactCell primary={row.case_ids?.length || 0} secondary={(row.case_ids || []).join(', ') || '-'} />,
          },
          {
            title: 'Symbols',
            width: 170,
            render: (_value, row) => <CompactCell primary={row.symbol || '-'} secondary={row.rule_name || '-'} strong />,
          },
          {
            title: 'Trades',
            width: 170,
            render: (_value, row) => (
              <ComparePair
                leftLabel="API"
                leftValue={row.api_trade_count}
                rightLabel="DB"
                rightValue={row.db_trade_count}
              />
            ),
          },
          {
            title: 'Matched',
            width: 120,
            align: 'right' as const,
            render: (_value, row) => <CompactCell primary={row.matched_trade_count} secondary={`miss DB ${row.missing_db_count}`} align="right" />,
          },
          { title: '差异字段', dataIndex: 'compare_diffs', width: 300, render: diffSummary },
          { title: '最后触发', dataIndex: 'last_trigger_at', width: 160, render: valueCell },
        ]}
      />
    </div>
  );
}

function ExpandedDetails({ row }: { row: SafuTradeRecordRow }) {
  return (
    <Space direction="vertical" size={12} className="expanded-detail">
      {row.trades.length ? (
        <Table
          size="small"
          rowKey={(trade) => `${row.key}:${trade.trade}`}
          dataSource={row.trades}
          pagination={false}
          tableLayout="fixed"
          scroll={{ x: 2360 }}
          columns={[
            { title: '结果', dataIndex: 'result', width: 90, render: (value: string) => <StatusBadge status={value} /> },
            { title: 'Trade', dataIndex: 'trade', width: 95, render: (_value, trade) => <TradeCell trade={trade} /> },
            { title: 'Symbol', width: 135, render: (_value, trade) => <TradeComparePair trade={trade} field="symbol" apiValue={trade.api?.symbol} dbValue={trade.db?.symbol} /> },
            { title: 'Volume', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="volume" apiValue={trade.api?.volume_lots} dbValue={trade.db?.volume_lots} /> },
            { title: 'Entry Time', width: 220, render: (_value, trade) => <TradeComparePair trade={trade} field="entryDateTime" apiValue={trade.api?.open_time} dbValue={trade.db?.open_time} /> },
            { title: 'Exit Time', width: 220, render: (_value, trade) => <TradeComparePair trade={trade} field="exitDateTime" apiValue={trade.api?.close_time} dbValue={trade.db?.close_time} /> },
            { title: 'Entry Price', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="entryPrice" apiValue={trade.api?.open_price} dbValue={trade.db?.open_price} /> },
            { title: 'Exit Price', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="exitPrice" apiValue={trade.api?.close_price} dbValue={trade.db?.close_price} /> },
            { title: 'SL', width: 100, render: (_value, trade) => <TradeComparePair trade={trade} field="sl" apiValue={trade.api?.sl} dbValue={trade.db?.sl} /> },
            { title: 'TP', width: 100, render: (_value, trade) => <TradeComparePair trade={trade} field="tp" apiValue={trade.api?.tp} dbValue={trade.db?.tp} /> },
            { title: 'Reason', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="reason" apiValue={trade.api?.reason} dbValue={mt4ReasonLabel(trade.db?.reason)} /> },
            { title: 'Commission', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="commission" apiValue={trade.api?.commission} dbValue={trade.db?.commission} /> },
            { title: 'Swaps', width: 120, render: (_value, trade) => <TradeComparePair trade={trade} field="swaps" apiValue={trade.api?.swaps} dbValue={trade.db?.swaps} /> },
            { title: 'Profit', width: 125, render: (_value, trade) => <TradeComparePair trade={trade} field="profit" apiValue={trade.api?.profit} dbValue={trade.db?.profit} /> },
            { title: 'Remark', width: 210, render: (_value, trade) => <TradeComparePair trade={trade} field="remark" apiValue={trade.api?.comment} dbValue={trade.db?.comment} /> },
          ]}
        />
      ) : null}
    </Space>
  );
}

function CompactCell({
  primary,
  secondary,
  strong = false,
  align = 'left',
}: {
  primary: ReactNode;
  secondary?: ReactNode;
  strong?: boolean;
  align?: 'left' | 'right';
}) {
  return (
    <div className={`compact-cell compact-cell-${align}`}>
      <span className={strong ? 'compact-cell-primary compact-cell-strong' : 'compact-cell-primary'}>{primary}</span>
      {secondary ? <small>{secondary}</small> : null}
    </div>
  );
}

function ComparePair({
  leftLabel,
  leftValue,
  rightLabel,
  rightValue,
  mismatch = false,
  title,
}: {
  leftLabel: string;
  leftValue: unknown;
  rightLabel: string;
  rightValue: unknown;
  mismatch?: boolean;
  title?: string;
}) {
  return (
    <div className={mismatch ? 'compare-pair compare-pair-mismatch' : 'compare-pair'} title={title}>
      <span>{leftLabel}</span>
      <b>{numberCell(leftValue)}</b>
      <span>{rightLabel}</span>
      <b>{numberCell(rightValue)}</b>
    </div>
  );
}

function TradeComparePair({
  trade,
  field,
  apiValue,
  dbValue,
}: {
  trade: SafuTradeCompareRow;
  field: string;
  apiValue: unknown;
  dbValue: unknown;
}) {
  const mismatch = hasTradeDiff(trade, field);
  return (
    <ComparePair
      leftLabel="API"
      leftValue={apiValue}
      rightLabel="DB"
      rightValue={dbValue}
      mismatch={mismatch}
      title={mismatch ? diffMessageForField(trade, field) : undefined}
    />
  );
}

function TradeCell({ trade }: { trade: SafuTradeCompareRow }) {
  const mismatch = hasTradeDiff(trade, 'trade');
  return (
    <div className={mismatch ? 'trade-ticket-cell trade-ticket-cell-mismatch' : 'trade-ticket-cell'} title={mismatch ? diffMessageForField(trade, 'trade') : undefined}>
      <strong>{trade.trade ?? '-'}</strong>
      {mismatch ? <small>{trade.api ? 'DB missing' : 'API missing'}</small> : null}
    </div>
  );
}

function hasTradeDiff(trade: SafuTradeCompareRow, field: string) {
  return (trade.diffs || []).some((diff) => diff.field === field);
}

function diffMessageForField(trade: SafuTradeCompareRow, field: string) {
  return (trade.diffs || [])
    .filter((diff) => diff.field === field)
    .map((diff) => diff.message)
    .join('；');
}

function mt4ReasonLabel(value: unknown) {
  const reason = Number(value);
  const labels: Record<number, string> = {
    0: 'Client',
    1: 'Expert',
    2: 'Dealer',
    3: 'Signal',
    4: 'Gateway',
    5: 'Mobile',
    6: 'Web',
    7: 'API',
  };
  return Number.isFinite(reason) && labels[reason] ? labels[reason] : value;
}

function diffSummary(diffs: SafuTradeDiff[]) {
  if (!diffs?.length) return '无';
  const visibleDiffs = diffs.slice(0, 4);
  const hiddenCount = Math.max(0, diffs.length - visibleDiffs.length);
  return (
    <div className="field-diff-list">
      {visibleDiffs.map((diff, index) => (
        <div className="field-diff-item" key={`${diff.trade}:${diff.field}:${index}`}>
          <strong>{diff.field}</strong>
          <span>{diff.message}</span>
        </div>
      ))}
      {hiddenCount ? (
        <div className="field-diff-item field-diff-more">
          <strong>+{hiddenCount}</strong>
        </div>
      ) : null}
    </div>
  );
}

function valueCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

function numberCell(value: unknown) {
  if (value === null || value === undefined || value === '') return '-';
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  return number.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function tradeWindowText(result: SafuTradeRecordsRun) {
  const window = result.trade_window;
  const start = window?.api_start_date || window?.close_time_from;
  const end = window?.api_end_date;
  if (start && end) return `${start} ~ ${end}`;
  return start || '-';
}

function loadStoredResult(): SafuTradeRecordsRun | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SafuTradeRecordsRun>;
    if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.rows)) return null;
    return parsed as SafuTradeRecordsRun;
  } catch {
    return null;
  }
}
