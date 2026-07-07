import { App, Button, Card, Col, Row, Select, Space, Table, Tabs, Tag, Typography } from 'antd';
import { ArrowRight, Boxes, DatabaseZap, FileText, GitCompareArrows, Play, RadioTower } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type {
  CompareRuleDefinition,
  DataSourceDefinition,
  MetricDefinition,
  Monitor,
  MonitorRun,
  ReportSnapshot,
} from '../api/types';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function MetricWorkbench() {
  const { message } = App.useApp();
  const [searchParams, setSearchParams] = useSearchParams();
  const [metrics, setMetrics] = useState<MetricDefinition[]>([]);
  const [dataSources, setDataSources] = useState<DataSourceDefinition[]>([]);
  const [rules, setRules] = useState<CompareRuleDefinition[]>([]);
  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [reports, setReports] = useState<ReportSnapshot[]>([]);
  const [selectedMetricId, setSelectedMetricId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningMonitorId, setRunningMonitorId] = useState<string | null>(null);
  const metricFromUrl = searchParams.get('metric');

  const load = async () => {
    setLoading(true);
    try {
      const [metricData, sourceData, ruleData, monitorData, runData, reportData] = await Promise.all([
        api.metrics(),
        api.dataSources(),
        api.compareRules(),
        api.monitors(),
        api.runs(),
        api.reports(),
      ]);
      setMetrics(metricData);
      setDataSources(sourceData);
      setRules(ruleData);
      setMonitors(monitorData);
      setRuns(runData);
      setReports(reportData);
      setSelectedMetricId(
        (current) =>
          current ||
          metricData.find((metric) => metric.id === metricFromUrl)?.id ||
          metricData.find((metric) => metric.status === 'ACTIVE')?.id ||
          metricData[0]?.id ||
          null,
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (metricFromUrl && metrics.some((metric) => metric.id === metricFromUrl)) {
      setSelectedMetricId(metricFromUrl);
    }
  }, [metricFromUrl, metrics]);

  const selectMetric = (metricId: string) => {
    setSelectedMetricId(metricId);
    setSearchParams({ metric: metricId });
  };

  const selectedMetric = metrics.find((metric) => metric.id === selectedMetricId) || metrics[0] || null;
  const metricSourceIds = useMemo(() => sourceIdsForMetric(selectedMetric), [selectedMetric]);
  const metricRuleIds = useMemo(() => stringList(selectedMetric?.compare_rule_ids), [selectedMetric]);
  const metricMonitorIds = useMemo(() => stringList(selectedMetric?.monitor_ids), [selectedMetric]);
  const metricSources = dataSources.filter((source) => metricSourceIds.includes(source.id));
  const metricRules = rules.filter((rule) => metricRuleIds.includes(rule.id));
  const metricMonitors = monitors.filter(
    (monitor) => metricMonitorIds.includes(monitor.id) || monitorMetricId(monitor) === selectedMetric?.id,
  );
  const metricRuns = runs.filter((run) => metricMonitors.some((monitor) => monitor.id === run.monitor_id));
  const metricReports = reports.filter((report) => report.metric_id === selectedMetric?.id);
  const primaryMonitor = metricMonitors[0];

  const runMetricMonitor = async (monitor: Monitor | undefined) => {
    if (!monitor) return;
    setRunningMonitorId(monitor.id);
    try {
      const result = await api.runMonitor(monitor.id);
      message.success(`运行完成：${result.status}`);
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '运行失败');
    } finally {
      setRunningMonitorId(null);
    }
  };

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="hero-panel">
        <div className="hero-layout">
          <div>
            <div className="page-kicker">
              <RadioTower size={14} />
              Metric Operations
            </div>
            <h1 className="hero-title">指标工作台</h1>
            <div className="hero-copy">
              用指标作为平台入口，统一管理数据源、对比规则、监控任务和报表快照。Time Decay、币种余额对账、账户权益快照都应该是同一套能力的不同指标实例。
            </div>
          </div>
          <div className="hero-command">
            <div className="command-tile">
              <strong>指标可切换</strong>
              <span>每个指标绑定数据源、规则、监控和报表视图</span>
            </div>
            <div className="command-tile">
              <strong>规则可复用</strong>
              <span>时间序列、余额对账、主键表、聚合指标统一建模</span>
            </div>
            <div className="command-tile">
              <strong>报表落库</strong>
              <span>每次运行可以沉淀 report snapshot 供追溯</span>
            </div>
          </div>
        </div>
      </section>

      <div className="metric-workbench">
        <aside className="metric-rail">
          <div className="metric-rail-header">
            <span>Metric Catalog</span>
            <strong>{metrics.length}</strong>
          </div>
          <Select
            className="metric-switcher"
            value={selectedMetric?.id}
            loading={loading}
            onChange={selectMetric}
            options={metrics.map((metric) => ({ value: metric.id, label: metric.title }))}
          />
          <div className="metric-list">
            {metrics.map((metric) => (
              <button
                className={`metric-list-item ${metric.id === selectedMetric?.id ? 'active' : ''}`}
                key={metric.id}
                onClick={() => selectMetric(metric.id)}
              >
                <span>{metric.title}</span>
                <em>{metric.metric_type}</em>
                <StatusBadge status={metric.status} />
              </button>
            ))}
          </div>
        </aside>

        <main className="metric-main">
          {selectedMetric ? (
            <>
              <Card>
                <div className="metric-overview">
                  <div>
                    <div className="page-kicker">
                      <Boxes size={14} />
                      {selectedMetric.domain}
                    </div>
                    <Typography.Title level={2}>{selectedMetric.title}</Typography.Title>
                    <Typography.Text type="secondary">{selectedMetric.description}</Typography.Text>
                    <div className="metric-tags">
                      {stringList(selectedMetric.tags).map((tag) => <Tag key={tag}>{tag}</Tag>)}
                    </div>
                    <Space className="metric-actions">
                      <Button
                        type="primary"
                        icon={<Play size={16} />}
                        disabled={!primaryMonitor}
                        loading={runningMonitorId === primaryMonitor?.id}
                        onClick={() => runMetricMonitor(primaryMonitor)}
                      >
                        运行指标监控
                      </Button>
                      {primaryMonitor ? <Link to={`/monitors/${primaryMonitor.id}`}>查看监控详情</Link> : null}
                    </Space>
                  </div>
                  <div className="summary-grid metric-summary-grid">
                    <SummaryTile label="状态" value={<StatusBadge status={selectedMetric.status} />} />
                    <SummaryTile label="类型" value={<span className="compact-value">{selectedMetric.metric_type}</span>} />
                    <SummaryTile label="数据源" value={metricSources.length} />
                    <SummaryTile label="规则" value={metricRules.length} />
                    <SummaryTile label="监控" value={metricMonitors.length} />
                    <SummaryTile label="报表" value={metricReports.length} />
                  </div>
                </div>
              </Card>

              <MetricFlow
                sources={metricSources}
                rules={metricRules}
                monitors={metricMonitors}
                reports={metricReports}
              />

              <Tabs
                items={[
                  {
                    key: 'sources',
                    label: '数据源',
                    children: (
                      <Card className="data-card">
                        <div className="data-card-header">
                          <div>
                            <h3>Data Sources</h3>
                            <span>指标从这些 source 采集左右两侧数据</span>
                          </div>
                          <DatabaseZap size={18} color="#0f8f83" />
                        </div>
                        <div className="table-wrap">
                          <Table
                            rowKey="id"
                            dataSource={metricSources}
                            pagination={false}
                            columns={[
                              { title: '名称', dataIndex: 'name' },
                              { title: '系统', dataIndex: 'system' },
                              { title: '类型', dataIndex: 'source_type' },
                              { title: '环境', dataIndex: 'environment' },
                              { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
                              { title: 'Endpoint', dataIndex: 'endpoint', ellipsis: true },
                            ]}
                          />
                        </div>
                      </Card>
                    ),
                  },
                  {
                    key: 'rules',
                    label: '对比规则',
                    children: (
                      <Row gutter={[16, 16]}>
                        {metricRules.map((rule) => (
                          <Col xs={24} xl={12} key={rule.id}>
                            <Card>
                              <div className="section-heading" style={{ marginBottom: 12 }}>
                                <div>
                                  <h3>{rule.name}</h3>
                                  <span>{rule.rule_type}</span>
                                </div>
                                <GitCompareArrows size={18} color="#2f6fed" />
                              </div>
                              <Typography.Paragraph type="secondary">{rule.description}</Typography.Paragraph>
                              <JsonBlock value={{ config: rule.config, severity_policy: rule.severity_policy }} />
                            </Card>
                          </Col>
                        ))}
                      </Row>
                    ),
                  },
                  {
                    key: 'monitors',
                    label: '监控与报表',
                    children: (
                      <Space direction="vertical" size={16} className="page">
                        <Card className="data-card">
                          <div className="data-card-header">
                            <div>
                              <h3>Monitor Runs</h3>
                              <span>指标下的监控任务和最近执行</span>
                            </div>
                            <Play size={18} color="#0f8f83" />
                          </div>
                          <div className="table-wrap">
                            <Table
                              rowKey="id"
                              dataSource={metricMonitors}
                              pagination={false}
                              columns={[
                                { title: '监控项', dataIndex: 'title', render: (value, row) => <Link to={`/monitors/${row.id}`}>{value}</Link> },
                                { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
                                { title: '类型', dataIndex: 'monitor_type' },
                                { title: '负责人', dataIndex: 'owner' },
                                {
                                  title: '操作',
                                  render: (_, row) => (
                                    <Button size="small" icon={<Play size={14} />} loading={runningMonitorId === row.id} onClick={() => runMetricMonitor(row)}>
                                      运行
                                    </Button>
                                  ),
                                },
                              ]}
                            />
                          </div>
                        </Card>

                        <Card className="data-card">
                          <div className="data-card-header">
                            <div>
                              <h3>Report Snapshots</h3>
                              <span>运行结果沉淀后的报表快照，支持审计追溯</span>
                            </div>
                            <FileText size={18} color="#b7791f" />
                          </div>
                          <div className="table-wrap">
                            <Table
                              rowKey="id"
                              dataSource={metricReports}
                              pagination={{ pageSize: 8 }}
                              columns={[
                                { title: '报表', dataIndex: 'title', ellipsis: true },
                                { title: '状态', dataIndex: 'status', render: (status) => <StatusBadge status={status} /> },
                                { title: 'Run', dataIndex: 'run_id', ellipsis: true },
                                { title: 'Targets', dataIndex: ['summary', 'total_targets'] },
                                { title: 'Max Diff', dataIndex: ['summary', 'max_abs_diff'], render: numberCell },
                                { title: '创建时间', dataIndex: 'created_at', render: (value) => new Date(value).toLocaleString() },
                              ]}
                              locale={{
                                emptyText: metricRuns.length ? (
                                  <Button onClick={() => generateLatestReport(metricRuns[0]?.id, load, message)}>从最新 run 生成报表</Button>
                                ) : '暂无报表',
                              }}
                            />
                          </div>
                        </Card>
                      </Space>
                    ),
                  },
                  {
                    key: 'schema',
                    label: '指标 Schema',
                    children: (
                      <Card>
                        <JsonBlock value={selectedMetric} />
                      </Card>
                    ),
                  },
                ]}
              />
            </>
          ) : (
            <Card loading />
          )}
        </main>
      </div>
    </Space>
  );
}

async function generateLatestReport(
  runId: string | undefined,
  reload: () => Promise<void>,
  messageApi: { success: (content: string) => void; error: (content: string) => void },
) {
  if (!runId) return;
  try {
    await api.generateReport(runId);
    messageApi.success('报表已生成');
    await reload();
  } catch (error) {
    messageApi.error(error instanceof Error ? error.message : '生成报表失败');
  }
}

function sourceIdsForMetric(metric: MetricDefinition | null) {
  return arrayFrom(metric?.datasets).map((dataset) => String(dataset.source_id)).filter(Boolean);
}

function monitorMetricId(monitor: Monitor) {
  return String((monitor.schema_definition || {}).metric_id || '');
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function numberCell(value: number | null) {
  if (value === null || value === undefined) return '-';
  return Number(value).toFixed(2);
}

function MetricFlow({
  sources,
  rules,
  monitors,
  reports,
}: {
  sources: DataSourceDefinition[];
  rules: CompareRuleDefinition[];
  monitors: Monitor[];
  reports: ReportSnapshot[];
}) {
  return (
    <Card className="metric-flow-card">
      <div className="section-heading">
        <div>
          <h3>Data Flow Topology</h3>
          <span>指标运行链路：数据源采集、规则比较、监控执行、报表沉淀</span>
        </div>
      </div>
      <div className="metric-flow">
        <FlowStage icon={<DatabaseZap size={16} />} label="Data Sources" count={sources.length} items={sources.map((source) => source.system)} />
        <ArrowRight className="flow-arrow" size={18} />
        <FlowStage icon={<GitCompareArrows size={16} />} label="Compare Rules" count={rules.length} items={rules.map((rule) => rule.rule_type)} />
        <ArrowRight className="flow-arrow" size={18} />
        <FlowStage icon={<Play size={16} />} label="Monitors" count={monitors.length} items={monitors.map((monitor) => monitor.status)} />
        <ArrowRight className="flow-arrow" size={18} />
        <FlowStage icon={<FileText size={16} />} label="Reports" count={reports.length} items={reports.slice(0, 3).map((report) => report.status)} />
      </div>
    </Card>
  );
}

function FlowStage({
  icon,
  label,
  count,
  items,
}: {
  icon: ReactNode;
  label: string;
  count: number;
  items: string[];
}) {
  return (
    <div className="flow-stage">
      <div className="flow-stage-head">
        <span>{icon}</span>
        <strong>{label}</strong>
        <em>{count}</em>
      </div>
      <div className="flow-stage-items">
        {items.length ? items.slice(0, 4).map((item, index) => <span key={`${item}-${index}`}>{item}</span>) : <span>not configured</span>}
      </div>
    </div>
  );
}

function SummaryTile({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
