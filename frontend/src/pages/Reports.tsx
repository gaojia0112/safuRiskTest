import { App, Button, Card, Drawer, Input, Select, Space, Table, Typography } from 'antd';
import { FileClock, FileText, Gauge, Layers3, RefreshCw, Rows3 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { api } from '../api/client';
import type { MetricDefinition, MonitorRun, ReportSnapshot } from '../api/types';
import { DiffChart } from '../components/DiffChart';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function Reports() {
  const { message } = App.useApp();
  const [reports, setReports] = useState<ReportSnapshot[]>([]);
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [selected, setSelected] = useState<ReportSnapshot | null>(null);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [metricId, setMetricId] = useState('ALL');
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [reportData, metricData, runData] = await Promise.all([api.reports(), api.metrics(), api.runs()]);
      setReports(reportData);
      setMetrics(metricData);
      setRuns(runData);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const filtered = useMemo(() => filterReports(reports, metricId, keyword), [reports, metricId, keyword]);
  const reportRunIds = new Set(reports.map((report) => report.run_id));
  const runnableRun = runs.find((run) => !reportRunIds.has(run.id));
  const selectedTargets = useMemo(() => timeDecayReportTargets(selected), [selected]);
  const selectedTarget =
    selectedTargets.find((target) => String(target.target_id) === String(selectedTargetId)) ||
    selectedTargets[0] ||
    null;
  const selectedRows = useMemo(() => buildSnapshotReportRows(selectedTarget), [selectedTarget]);
  const selectedChartPoints = useMemo(() => buildSnapshotChartPoints(selectedRows), [selectedRows]);
  const selectedConditions = useMemo(() => buildReportConditions(selectedTarget), [selectedTarget]);

  useEffect(() => {
    setSelectedTargetId(null);
  }, [selected?.id]);

  const generate = async () => {
    if (!runnableRun) return;
    setGenerating(true);
    try {
      await api.generateReport(runnableRun.id);
      message.success('报表已生成');
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '生成报表失败');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <div className="page-heading">
        <div>
          <div className="page-kicker">
            <FileText size={14} />
            Report Center
          </div>
          <Typography.Title level={2}>报表中心</Typography.Title>
          <Typography.Text type="secondary">保存每次一致性运行后的业务化快照，支持审计和复盘。</Typography.Text>
        </div>
        <Button icon={<RefreshCw size={16} />} loading={generating} disabled={!runnableRun} onClick={generate}>
          从最新 Run 生成
        </Button>
      </div>

      <Card className="data-card">
        <div className="data-card-header">
          <div>
            <h3>Report Snapshots</h3>
            <span>报表保存指标、监控、run、维度汇总、Top 差异和 artifact 引用</span>
          </div>
          <div className="catalog-filter">
            <Input.Search allowClear placeholder="搜索 report / run / monitor" value={keyword} onChange={(event) => setKeyword(event.target.value)} />
            <Select
              value={metricId}
              onChange={setMetricId}
              options={[
                { label: '全部指标', value: 'ALL' },
                ...metrics.map((metric) => ({ label: metric.title, value: metric.id })),
              ]}
            />
          </div>
        </div>
        <div className="table-wrap">
          <Table
            rowKey="id"
            loading={loading}
            dataSource={filtered}
            pagination={{ pageSize: 12 }}
            onRow={(record) => ({ onClick: () => setSelected(record) })}
            columns={[
              { title: '报表', dataIndex: 'title', render: (value, row) => <NameCell title={value} meta={row.id} /> },
              { title: '指标', dataIndex: 'metric_id', render: (value) => metricTitle(String(value), metrics) },
              { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={value} /> },
              { title: 'Targets', dataIndex: ['summary', 'total_targets'] },
              { title: '异常点', dataIndex: ['summary', 'abnormal_points'] },
              { title: '缺失点', dataIndex: ['summary', 'missing_points'] },
              { title: '最大偏差', dataIndex: ['summary', 'max_abs_diff'], render: numberCell },
              { title: 'Artifacts', dataIndex: 'artifacts', render: (value) => arrayFrom(value).length },
              { title: '创建时间', dataIndex: 'created_at', render: (value) => new Date(value).toLocaleString() },
            ]}
          />
        </div>
      </Card>

      <Drawer width={1120} title={selected?.title} open={Boolean(selected)} onClose={() => setSelected(null)}>
        {selected ? (
          <Space direction="vertical" size={16} className="page">
            <div className="drawer-summary">
              <SummaryItem label="Status" value={<StatusBadge status={selected.status} />} />
              <SummaryItem label="Metric" value={metricTitle(selected.metric_id, metrics)} />
              <SummaryItem label="Run" value={<span className="compact-value">{selected.run_id}</span>} />
              <SummaryItem label="Artifacts" value={arrayFrom(selected.artifacts).length} />
            </div>
            {selectedTargets.length ? (
              <>
                <Card>
                  <div className="section-heading">
                    <div>
                      <h3>Login 曲线报表</h3>
                      <span>按搜索条件沉淀的 Time Decay 曲线快照</span>
                    </div>
                    <FileClock size={18} color="#2f6fed" />
                  </div>
                  <div className="report-selector-row">
                    <Select
                      value={String(selectedTarget?.target_id || '')}
                      onChange={setSelectedTargetId}
                      options={selectedTargets.map((target) => ({
                        value: String(target.target_id),
                        label: reportTargetLabel(target),
                      }))}
                    />
                    <span className="report-source-badge">{selected.report_type}</span>
                  </div>
                  <div className="account-command-grid">
                    <ReportMetric label="Login" value={selectedConditions.login} />
                    <ReportMetric label="Symbol" value={selectedConditions.symbol} />
                    <ReportMetric label="日期范围" value={selectedConditions.dateRange} />
                    <ReportMetric label="阈值" value={`abs diff <= ${selectedConditions.threshold}`} />
                  </div>
                  <div className="account-command-grid report-condition-grid">
                    <ReportMetric label="Safurisk MT" value={selectedConditions.safuriskMt} />
                    <ReportMetric label="RiskHub Server" value={selectedConditions.riskhubServerId} />
                    <ReportMetric label="时间窗口" value={`${selectedConditions.windowMin}s 到 ${selectedConditions.windowMax}s`} />
                    <ReportMetric label="Target" value={String(selectedTarget?.target_id || '-')} />
                  </div>
                </Card>
                <Card>
                  <div className="section-heading" style={{ marginBottom: 12 }}>
                    <div>
                      <h3>曲线图</h3>
                      <span>Safurisk、RiskHub、Abs Diff 与阈值线</span>
                    </div>
                    <Gauge size={18} color="#0f8f83" />
                  </div>
                  {selectedChartPoints.length ? (
                    <DiffChart points={selectedChartPoints} threshold={selectedConditions.threshold} />
                  ) : (
                    <div className="empty-state">当前 target 没有可展示的曲线点</div>
                  )}
                </Card>
                <Card className="data-card">
                  <div className="data-card-header">
                    <div>
                      <h3>Time Decay X-Y 数据</h3>
                      <span>x 轴为 time-decay 秒数，y 轴为两套系统返回值</span>
                    </div>
                    <Rows3 size={18} color="#2f6fed" />
                  </div>
                  <div className="table-wrap">
                    <Table
                      rowKey={(row) => `${row.target_id}-${row.time}`}
                      dataSource={selectedRows}
                      pagination={{ pageSize: 12 }}
                      columns={[
                        { title: 'X(time)', dataIndex: 'x' },
                        { title: 'Safurisk Y', dataIndex: 'safurisk_y', align: 'right' as const, render: number4Cell },
                        { title: 'RiskHub Y', dataIndex: 'riskhub_y', align: 'right' as const, render: number4Cell },
                        { title: 'Diff', dataIndex: 'diff', align: 'right' as const, render: number4Cell },
                        { title: 'Abs Diff', dataIndex: 'abs_diff', align: 'right' as const, render: number4Cell },
                        { title: '阈值', dataIndex: 'threshold', align: 'right' as const, render: number4Cell },
                        { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                        { title: 'Flags', dataIndex: 'flags', render: (flags) => <span className="flag-text-cell">{flagText(flags)}</span> },
                      ]}
                    />
                  </div>
                </Card>
              </>
            ) : (
              <Card>
                <div className="section-heading" style={{ marginBottom: 12 }}>
                  <div>
                    <h3>Summary</h3>
                    <span>报表聚合信息</span>
                  </div>
                  <FileClock size={18} color="#2f6fed" />
                </div>
                <JsonBlock value={selected.summary} />
              </Card>
            )}
            <Card>
              <div className="section-heading" style={{ marginBottom: 12 }}>
                <div>
                  <h3>Dimensions</h3>
                  <span>维度 rollup</span>
                </div>
                <Layers3 size={18} color="#0f8f83" />
              </div>
              <JsonBlock value={selected.dimensions} />
            </Card>
          </Space>
        ) : null}
      </Drawer>
    </Space>
  );
}

function filterReports(reports: ReportSnapshot[], metricId: string, keyword: string) {
  const text = keyword.trim().toLowerCase();
  return reports.filter((report) => {
    const metricMatch = metricId === 'ALL' || report.metric_id === metricId;
    const haystack = `${report.id} ${report.title} ${report.run_id} ${report.monitor_id}`.toLowerCase();
    return metricMatch && (!text || haystack.includes(text));
  });
}

function metricTitle(metricId: string, metrics: MetricDefinition[]) {
  return metrics.find((metric) => metric.id === metricId)?.title || metricId;
}

function arrayFrom(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function recordArrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}

function timeDecayReportTargets(report: ReportSnapshot | null) {
  const summary = asRecord(report?.summary);
  const timeDecay = asRecord(summary.time_decay);
  return recordArrayFrom(timeDecay.targets);
}

function buildSnapshotReportRows(target: Record<string, unknown> | null) {
  const targetId = String(target?.target_id || '');
  return recordArrayFrom(target?.xy_data)
    .map((row) => {
      const time = numberOrNull(row.time);
      return {
        target_id: targetId,
        time,
        x: String(row.x || (time === null ? '-' : `${time}s`)),
        safurisk_y: numberOrNull(row.safurisk_y),
        riskhub_y: numberOrNull(row.riskhub_y),
        diff: numberOrNull(row.diff),
        abs_diff: numberOrNull(row.abs_diff),
        threshold: numberOrNull(row.threshold),
        status: String(row.status || 'UNKNOWN'),
        flags: row.flags,
      };
    })
    .sort((left, right) => Number(left.time || 0) - Number(right.time || 0));
}

function buildSnapshotChartPoints(rows: ReturnType<typeof buildSnapshotReportRows>) {
  return rows.map((row) => ({
    time: row.time,
    left_value: row.safurisk_y,
    right_value: row.riskhub_y,
    abs_diff: row.abs_diff,
  }));
}

function buildReportConditions(target: Record<string, unknown> | null) {
  const conditions = asRecord(target?.search_conditions);
  const window = asRecord(conditions.window);
  const threshold = numberOrNull(conditions.threshold) ?? 40;
  const windowMin = numberOrNull(window.min) ?? -30;
  const windowMax = numberOrNull(window.max) ?? 480;
  return {
    login: String(conditions.login ?? target?.login ?? '-'),
    symbol: String(conditions.symbol ?? target?.symbol ?? '-'),
    safuriskMt: String(conditions.safurisk_mt ?? '-'),
    riskhubServerId: String(conditions.riskhub_server_id ?? '-'),
    dateRange: `${String(conditions.start_date || '-')} ~ ${String(conditions.end_date || '-')}`,
    threshold,
    windowMin,
    windowMax,
  };
}

function reportTargetLabel(target: Record<string, unknown>) {
  const conditions = asRecord(target.search_conditions);
  const login = conditions.login ?? target.login ?? '-';
  const symbol = conditions.symbol ?? target.symbol ?? '-';
  const status = target.status ?? '-';
  return `${login} · ${symbol} · ${status}`;
}

function numberCell(value: number | null) {
  if (value === null || value === undefined) return '-';
  return Number(value).toFixed(2);
}

function number4Cell(value: number | null) {
  if (value === null || value === undefined) return '-';
  return Number(value).toFixed(4);
}

function numberOrNull(value: unknown) {
  if (value === null || value === undefined || value === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function flagText(flags: unknown) {
  if (!Array.isArray(flags)) return '-';
  return flags.map(String).join(', ');
}

function NameCell({ title, meta }: { title: string; meta: string }) {
  return (
    <div className="run-id-cell">
      <strong>{title}</strong>
      <span>{meta}</span>
    </div>
  );
}

function SummaryItem({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function ReportMetric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="source-metric">
      <span>{label}</span>
      <strong>{value || '-'}</strong>
    </div>
  );
}
