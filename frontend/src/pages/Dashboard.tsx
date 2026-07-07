import { Card, Col, Row, Space, Table, Typography } from 'antd';
import { AlertTriangle, BellRing, CheckCircle2, Gauge, RadioTower, ShieldAlert, Timer, UsersRound, Workflow, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { DashboardSummary, MonitorRun } from '../api/types';
import { StatusBadge } from '../components/StatusBadge';

export default function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.dashboard().then(setData).finally(() => setLoading(false));
  }, []);
  const dimensionSummary = data?.latest_dimension_summary || {};
  const comparableDimensionSummary = data?.comparable_dimension_summary || {};

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <RadioTower size={14} />
              Live Control Room
            </div>
            <h1 className="hero-title">监控大盘</h1>
            <div className="hero-copy">
              聚合指标、数据源、规则、监控运行、报表快照和告警状态，面向多账户、多币种、多系统的数据一致性监控。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>Metric Driven</strong>
              <span>每个指标绑定数据源、对比规则、目标解析、监控与报表</span>
            </div>
            <div className="command-tile">
              <strong>Reusable Rules</strong>
              <span>时间序列、余额对账、主键表、聚合指标统一进入规则中心</span>
            </div>
            <div className="command-tile">
              <strong>Auditable Reports</strong>
              <span>每次运行沉淀快照，保留维度汇总、Top 差异和 artifact 引用</span>
            </div>
          </div>
        </div>
      </section>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6} xl={4}><Metric className="metric-teal" icon={<Workflow size={18} />} title="Metrics" value={data?.metric_count} note={`${data?.active_metric_count ?? 0} active`} loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-info" icon={<Gauge size={18} />} title="Sources" value={data?.data_source_count} note="connectors" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-info" icon={<CheckCircle2 size={18} />} title="Rules" value={data?.compare_rule_count} note="policies" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-teal" icon={<UsersRound size={18} />} title="Targets" value={data?.target_count} note="accounts/products" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-info" icon={<Timer size={18} />} title="Reports" value={data?.report_count} note="snapshots" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-warn" icon={<BellRing size={18} />} title="Alerts" value={data?.open_incident_count} note="open" loading={loading} /></Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={12} md={6} xl={4}><Metric className="metric-pass" icon={<CheckCircle2 size={18} />} title="PASS" value={data?.pass_count} note="monitor status" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-warn" icon={<AlertTriangle size={18} />} title="WARN" value={data?.warn_count} note="monitor status" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-fail" icon={<XCircle size={18} />} title="FAIL" value={data?.fail_count} note="monitor status" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-error" icon={<ShieldAlert size={18} />} title="ERROR" value={data?.error_count} note="monitor status" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-info" icon={<Gauge size={18} />} title="Max Diff" value={data?.max_abs_diff ?? 0} precision={2} note="historical max" loading={loading} /></Col>
        <Col xs={12} md={6} xl={4}><Metric className="metric-warn" icon={<BellRing size={18} />} title="Abnormal" value={data?.abnormal_points} note="points" loading={loading} /></Col>
      </Row>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>指标健康矩阵</h3>
            <span>从指标定义到最近一次运行，把 source、rule、monitor、report 串成一张运营视图</span>
          </div>
          <Workflow size={18} color="#2567e8" />
        </div>
        <div className="table-wrap">
          <Table
            rowKey={(row) => String(row.metric_id)}
            size="small"
            dataSource={arrayFrom(data?.metric_health)}
            pagination={false}
            columns={[
              {
                title: '指标',
                dataIndex: 'title',
                render: (value, row) => (
                  <div className="run-id-cell">
                    <Link to={`/metrics?metric=${String(row.metric_id || '')}`}>{String(value || '-')}</Link>
                    <span>{String(row.metric_type || '-')} · {String(row.domain || '-')}</span>
                  </div>
                ),
              },
              { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={String(status || 'UNKNOWN')} /> },
              { title: 'Monitor', dataIndex: 'monitor_count', align: 'right' as const },
              { title: 'Targets', dataIndex: 'target_count', align: 'right' as const },
              {
                title: 'Sources',
                align: 'right' as const,
                render: (_, row) => `${Number(row.active_source_count || 0)}/${Number(row.data_source_count || 0)}`,
              },
              { title: 'Rules', dataIndex: 'rule_count', align: 'right' as const },
              { title: 'Max Diff', dataIndex: 'max_abs_diff', align: 'right' as const, render: (value) => formatMetric(value, 2) },
              { title: '异常点', dataIndex: 'abnormal_points', align: 'right' as const },
              { title: '缺失点', dataIndex: 'missing_points', align: 'right' as const },
              {
                title: 'Latest Run',
                dataIndex: 'latest_run',
                render: (run) => latestRunCell(run),
              },
              {
                title: 'Report',
                dataIndex: 'latest_report',
                render: (report) => latestReportCell(report),
              },
            ]}
          />
        </div>
      </Card>

      <Card>
        <div className="section-heading">
          <div>
            <h3>最新运行维度统计</h3>
            <span>账户、产品、server、账户组和来源都会按同一套维度 rollup</span>
          </div>
          <UsersRound size={18} color="#0f8f83" />
        </div>
        <div className="dimension-grid">
          <DimensionBlock title="Status" data={recordFrom(dimensionSummary.by_status)} />
          <DimensionBlock title="Symbol" data={recordFrom(dimensionSummary.by_symbol)} />
          <DimensionBlock title="Currency" data={recordFrom(dimensionSummary.by_currency)} />
          <DimensionBlock title="Wallet Type" data={recordFrom(dimensionSummary.by_wallet_type)} />
          <DimensionBlock title="Account Group" data={recordFrom(dimensionSummary.by_account_group)} />
          <DimensionBlock title="Account Source" data={recordFrom(dimensionSummary.by_account_source)} />
        </div>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={8}>
          <TopMetricCard
            title="最大偏差 Top"
            subtitle={data?.latest_comparable_run ? `Run ${data.latest_comparable_run.id}` : '暂无可比 run'}
            metric="max_abs_diff"
            precision={2}
            data={arrayFrom(comparableDimensionSummary.top_max_abs_diff)}
          />
        </Col>
        <Col xs={24} xl={8}>
          <TopMetricCard
            title="缺失点 Top"
            subtitle="按 target 缺失时间点数量排序"
            metric="missing_points"
            data={arrayFrom(comparableDimensionSummary.top_missing_points)}
          />
        </Col>
        <Col xs={24} xl={8}>
          <TopMetricCard
            title="异常点 Top"
            subtitle="按 target 超阈值点数量排序"
            metric="abnormal_points"
            data={arrayFrom(comparableDimensionSummary.top_abnormal_points)}
          />
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={15}>
          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>最新运行</h3>
                <span>按最近执行时间排序，展示状态、异常点和耗时</span>
              </div>
              <Timer size={18} color="#0f8f83" />
            </div>
            <div className="table-wrap">
            <Table
              rowKey="id"
              size="small"
              dataSource={data?.latest_runs || []}
              pagination={false}
              columns={[
                { title: 'Run', dataIndex: 'id', ellipsis: true, render: (value, row) => <RunCell id={value} meta={row.monitor_id} /> },
                { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
                { title: '异常点', dataIndex: 'abnormal_points' },
                { title: '缺失点', dataIndex: 'missing_points' },
                { title: '最大偏差', dataIndex: 'max_abs_diff', render: (value) => formatNumber(value) },
                { title: '耗时', dataIndex: 'duration_ms', render: (value) => `${value ?? 0} ms` },
              ]}
            />
            </div>
          </Card>
        </Col>
        <Col xs={24} xl={9}>
          <Card className="data-card">
            <div className="data-card-header">
              <div>
                <h3>打开告警</h3>
                <span>未确认 incident 会持续停留在这里</span>
              </div>
              <AlertTriangle size={18} color="#b7791f" />
            </div>
            <div className="table-wrap">
            <Table
              rowKey="id"
              size="small"
              dataSource={data?.open_incidents || []}
              pagination={false}
              columns={[
                { title: '级别', dataIndex: 'severity', render: (value) => <Severity value={value} /> },
                { title: '标题', dataIndex: 'title', ellipsis: true },
                { title: '状态', dataIndex: 'status' },
              ]}
            />
            </div>
          </Card>
        </Col>
      </Row>
    </Space>
  );
}

function TopMetricCard({
  title,
  subtitle,
  metric,
  precision,
  data,
}: {
  title: string;
  subtitle: string;
  metric: string;
  precision?: number;
  data: Array<Record<string, unknown>>;
}) {
  return (
    <Card className="data-card">
      <div className="data-card-header">
        <div>
          <h3>{title}</h3>
          <span>{subtitle}</span>
        </div>
      </div>
      <div className="table-wrap">
        <Table
          rowKey={(row) => String(row.target_id || `${row.login || '-'}-${row.symbol || '-'}-${metric}`)}
          size="small"
          dataSource={data}
          pagination={false}
          columns={[
            {
              title: 'Target',
              dataIndex: 'target_id',
              ellipsis: true,
              render: (_, row) => (
                <RunCell
                  id={String(row.account_id || row.login || row.target_id || '-')}
                  meta={String(row.currency || row.symbol || row.wallet_type || row.target_id || '-')}
                />
              ),
            },
            { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={String(status || 'UNKNOWN')} /> },
            { title: '值', dataIndex: metric, align: 'right' as const, render: (value) => formatMetric(value, precision) },
          ]}
          locale={{ emptyText: '暂无数据' }}
        />
      </div>
    </Card>
  );
}

function Metric({
  title,
  value,
  precision,
  loading,
  icon,
  note,
  className,
}: {
  title: string;
  value?: number;
  precision?: number;
  loading: boolean;
  icon: ReactNode;
  note: string;
  className: string;
}) {
  const formatted = typeof value === 'number' ? value.toFixed(precision ?? 0) : '0';
  return (
    <Card loading={loading} className={`metric-card ${className}`}>
      <div className="metric-body">
        <div className="metric-title">
          <span>{title}</span>
          <span className="metric-icon">{icon}</span>
        </div>
        <div>
          <div className="metric-value">{formatted}</div>
          <div className="metric-note">{note}</div>
        </div>
      </div>
    </Card>
  );
}

function DimensionBlock({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  return (
    <div className="dimension-block">
      <span>{title}</span>
      {entries.length ? (
        entries.map(([key, value]) => (
          <div className="dimension-row" key={key}>
            <strong>{key}</strong>
            <em>{value}</em>
          </div>
        ))
      ) : (
        <div className="dimension-empty">No data</div>
      )}
    </div>
  );
}

function recordFrom(value: unknown): Record<string, number> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>).map(([key, count]) => [key, Number(count || 0)]),
  );
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}

function latestRunCell(value: unknown) {
  const run = asRecord(value);
  if (!run.id) return '-';
  return (
    <div className="run-id-cell">
      <strong>{String(run.id)}</strong>
      <span>{new Date(String(run.started_at)).toLocaleString()}</span>
    </div>
  );
}

function latestReportCell(value: unknown) {
  const report = asRecord(value);
  if (!report.id) return '-';
  return (
    <div className="run-id-cell">
      <strong>{String(report.status || '-')}</strong>
      <span>{String(report.id)}</span>
    </div>
  );
}

function formatMetric(value: unknown, precision = 0) {
  if (value === null || value === undefined || value === '') return '-';
  const numberValue = Number(value);
  if (!Number.isFinite(numberValue)) return String(value);
  return numberValue.toFixed(precision);
}

function RunCell({ id, meta }: { id: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{id}</strong>
      <span>{meta}</span>
    </div>
  );
}

function Severity({ value }: { value: string }) {
  const severity = String(value || 'info').toLowerCase();
  return (
    <span className={`severity-cell severity-${severity}`}>
      <span className="severity-dot" />
      {value}
    </span>
  );
}

function formatNumber(value: MonitorRun['max_abs_diff']) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(2);
}
