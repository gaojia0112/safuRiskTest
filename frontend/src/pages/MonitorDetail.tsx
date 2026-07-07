import { App, Button, Card, Col, Input, Row, Select, Space, Table, Tabs, Typography } from 'antd';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  DatabaseZap,
  FileText,
  FileSearch,
  Gauge,
  GitCompareArrows,
  Play,
  RefreshCw,
  Rows3,
  Target,
  UsersRound,
  Workflow,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { api } from '../api/client';
import type { ComparisonDetail, Finding, Monitor, MonitorRun, MonitorTargets, ReportSnapshot } from '../api/types';
import { DiffChart } from '../components/DiffChart';
import { JsonBlock } from '../components/JsonBlock';
import { StatusBadge } from '../components/StatusBadge';

export default function MonitorDetail({ simpleMode = false }: { simpleMode?: boolean }) {
  const { message } = App.useApp();
  const { id } = useParams();
  const [monitor, setMonitor] = useState<Monitor | null>(null);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [reports, setReports] = useState<ReportSnapshot[]>([]);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [details, setDetails] = useState<ComparisonDetail[]>([]);
  const [monitorTargets, setMonitorTargets] = useState<MonitorTargets | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [targetSearch, setTargetSearch] = useState('');
  const [targetStatus, setTargetStatus] = useState<string>('ALL');
  const [activeTab, setActiveTab] = useState('chart');
  const [running, setRunning] = useState(false);
  const [reportRefreshing, setReportRefreshing] = useState(false);

  const load = async () => {
    if (!id) return;
    const [monitorData, targetData, runData, reportData] = await Promise.all([
      api.monitor(id),
      api.monitorTargets(id),
      api.runs(),
      api.reports(),
    ]);
    setMonitor(monitorData);
    setMonitorTargets(targetData);
    const monitorRuns = runData.filter((run) => run.monitor_id === id);
    setRuns(monitorRuns);
    setReports(reportData.filter((report) => report.monitor_id === id));
  };

  useEffect(() => {
    load();
  }, [id]);

  useEffect(() => {
    if (monitor && monitor.monitor_type !== 'time_series_compare') {
      setActiveTab('details');
    }
  }, [monitor?.id]);

  const latestRun = runs[0];
  const chartCandidateRuns = useMemo(() => runs.filter(hasComparableDetails), [runs]);
  const activeRunId =
    selectedRunId && runs.some((runItem) => runItem.id === selectedRunId)
      ? selectedRunId
      : chartCandidateRuns[0]?.id ?? latestRun?.id ?? null;
  const activeRun = runs.find((runItem) => runItem.id === activeRunId) ?? null;
  const activeReport = useMemo(
    () => reports.find((report) => report.run_id === activeRunId) ?? null,
    [reports, activeRunId],
  );
  const activeReportTargets = useMemo(() => timeDecayReportTargets(activeReport), [activeReport]);
  const isTimeDecayMonitor =
    monitor?.id === 'monitor_time_decay_balance_curve' ||
    String(monitor?.schema_definition?.metric_id || '') === 'metric_time_decay_balance_curve';
  const targetCount = Number(monitorTargets?.stats?.total ?? monitor?.targets.length ?? 0);
  const latestDimensionSummary = latestRun?.summary?.dimension_summary || {};
  const detailTargetIds = useMemo(() => unique(details.map((detail) => detail.target_id)), [details]);
  const resolvedTargetIds = useMemo(
    () => unique((monitorTargets?.targets || []).map((target) => String(target.target_id)).filter(Boolean)),
    [monitorTargets],
  );
  const reportTargetIds = useMemo(
    () => unique(activeReportTargets.map((target) => String(target.target_id || '')).filter(Boolean)),
    [activeReportTargets],
  );
  const targetOptionIds = useMemo(
    () => unique([...resolvedTargetIds, ...detailTargetIds, ...reportTargetIds]),
    [resolvedTargetIds, detailTargetIds, reportTargetIds],
  );
  const activeTargetId =
    selectedTargetId && targetOptionIds.includes(selectedTargetId)
      ? selectedTargetId
      : detailTargetIds[0] ?? targetOptionIds[0] ?? null;
  const chartPoints = useMemo(
    () =>
      details.filter(
        (detail) =>
          detail.time_value !== null &&
          detail.time_value > -999999 &&
          (!activeTargetId || detail.target_id === activeTargetId),
      ),
    [details, activeTargetId],
  );
  const chartStats = useMemo(() => chartPointStats(chartPoints), [chartPoints]);
  const targetRows = useMemo(() => buildTargetRows(monitorTargets, activeRun), [monitorTargets, activeRun]);
  const filteredTargetRows = useMemo(
    () => filterTargetRows(targetRows, targetSearch, targetStatus),
    [targetRows, targetSearch, targetStatus],
  );
  const selectedTargetRow = useMemo(
    () => targetRows.find((row) => String(row.target_id) === String(activeTargetId)) || null,
    [targetRows, activeTargetId],
  );
  const sourceOverview = useMemo(
    () => buildSourceOverview(monitorTargets, monitor),
    [monitorTargets, monitor],
  );
  const latestStatusCounts = recordFrom((latestDimensionSummary as Record<string, unknown>).by_status);
  const hasAuthError = targetRows.some((row) =>
    String(row.error_message || '').toLowerCase().includes('auth') ||
    String(row.error_message || '').toLowerCase().includes('token'),
  );
  const threshold = ruleThreshold(monitor);
  const compareWindow = ruleWindow(monitor);
  const fallbackReportRows = useMemo(
    () => buildReportRows(details, activeTargetId, threshold),
    [details, activeTargetId, threshold],
  );
  const activeReportTarget = useMemo(
    () =>
      activeReportTargets.find((target) => String(target.target_id) === String(activeTargetId)) ||
      activeReportTargets[0] ||
      null,
    [activeReportTargets, activeTargetId],
  );
  const snapshotReportRows = useMemo(
    () => buildSnapshotReportRows(activeReportTarget, threshold),
    [activeReportTarget, threshold],
  );
  const visibleReportRows = snapshotReportRows.length ? snapshotReportRows : fallbackReportRows;
  const snapshotChartPoints = useMemo(() => buildSnapshotChartPoints(snapshotReportRows), [snapshotReportRows]);
  const reportChartPoints = snapshotChartPoints.length ? snapshotChartPoints : chartPoints;
  const reportConditions = useMemo(
    () => buildReportConditions(activeReportTarget, selectedTargetRow, monitorTargets, threshold, compareWindow, activeRun),
    [activeReportTarget, selectedTargetRow, monitorTargets, threshold, compareWindow, activeRun],
  );

  useEffect(() => {
    if (!activeRunId) {
      setFindings([]);
      setDetails([]);
      return;
    }
    Promise.all([api.findings(activeRunId), api.details(activeRunId)]).then(([findingData, detailData]) => {
      setFindings(findingData);
      setDetails(detailData);
    });
  }, [activeRunId]);

  const run = async () => {
    if (!id) return;
    setRunning(true);
    try {
      const result = await api.runMonitor(id);
      message.success(`运行完成：${result.status}`);
      await load();
      setSelectedRunId(result.id);
      setActiveTab('report');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '运行失败');
    } finally {
      setRunning(false);
    }
  };

  const refreshReport = async () => {
    if (!activeRunId) return;
    setReportRefreshing(true);
    try {
      await api.generateReport(activeRunId);
      message.success('报表已刷新');
      await load();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '刷新报表失败');
    } finally {
      setReportRefreshing(false);
    }
  };

  if (!monitor) return null;

  return (
    <Space direction="vertical" size={18} className="page">
      <section className="detail-hero">
        <div className="page-heading">
          <div>
            <div className="page-kicker">
              <GitCompareArrows size={14} />
              {simpleMode ? 'safu自动化测试' : 'Monitor Definition'}
            </div>
            <Typography.Title level={2}>{monitor.title}</Typography.Title>
            <Typography.Text type="secondary">{monitor.name}</Typography.Text>
            <div className="detail-hero-meta">
              <span className="detail-pill">{monitor.domain}</span>
              <span className="detail-pill">{monitor.monitor_type}</span>
              <span className="detail-pill">Owner: {monitor.owner}</span>
              <span className="detail-pill">Targets: {targetCount}</span>
            </div>
          </div>
          <Button type="primary" size="large" icon={<Play size={16} />} loading={running} onClick={run}>立即运行</Button>
        </div>
      </section>

      {isTimeDecayMonitor ? (
        <TimeDecaySourcePanel
          sourceOverview={sourceOverview}
          targetCount={targetCount}
          statusCounts={latestStatusCounts}
          hasAuthError={hasAuthError}
          simpleMode={simpleMode}
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={8}>
          <Card>
            <div className="section-heading">
              <div>
                <h3>Monitor 状态</h3>
                <span>当前定义与启用状态</span>
              </div>
              <Activity size={18} color="#0f8f83" />
            </div>
            <div className="summary-grid" style={{ marginTop: 16 }}>
              <SummaryTile label="状态" value={<StatusBadge status={monitor.status} />} />
              <SummaryTile label="负责人" value={<span className="compact-value">{monitor.owner}</span>} />
              <SummaryTile label="业务域" value={monitor.domain} />
              <SummaryTile label="解析目标" value={targetCount} />
            </div>
          </Card>
        </Col>
        <Col xs={24} xl={16}>
          <Card>
            <div className="section-heading">
              <div>
                <h3>最近运行</h3>
                <span>最新 run 的质量结论与关键指标</span>
              </div>
              <Clock3 size={18} color="#2f6fed" />
            </div>
            {latestRun ? (
              <div className="summary-grid" style={{ marginTop: 16 }}>
                <SummaryTile label="状态" value={<StatusBadge status={latestRun.status} />} />
                <SummaryTile label="Targets" value={latestRun.total_targets} />
                <SummaryTile label="最大偏差" value={latestRun.max_abs_diff?.toFixed(2) ?? '-'} />
                <SummaryTile label="异常点" value={latestRun.abnormal_points} />
                <SummaryTile label="缺失点" value={latestRun.missing_points} />
                <SummaryTile label="耗时" value={`${latestRun.duration_ms ?? 0} ms`} />
              </div>
            ) : (
              <div className="empty-state">暂无运行记录</div>
            )}
          </Card>
        </Col>
      </Row>

      <div className="page-heading">
        <div>
          <Typography.Title level={2}>运行观测</Typography.Title>
          <Typography.Text type="secondary">
            {simpleMode ? '选择 run 和 login，看曲线、偏差、异常点与多账号执行结果。' : '曲线、异常点、schema 与目标配置。'}
          </Typography.Text>
        </div>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          {
            key: 'chart',
            label: '曲线与偏差',
            children: (
              <Card>
                  <div className="chart-shell">
                  <div className="chart-toolbar">
                    <span className="chart-chip"><Target size={13} /> {compareWindow.min}s 到 {compareWindow.max}s</span>
                    <span className="chart-chip"><Gauge size={13} /> Threshold {threshold}</span>
                    <span className="chart-chip"><AlertTriangle size={13} /> 极值与缺失点单独标记</span>
                    <Select
                      className="run-select"
                      size="small"
                      value={activeRunId ?? undefined}
                      placeholder="选择 run"
                      onChange={(value) => setSelectedRunId(value)}
                      options={runs.map((runItem) => ({
                        value: runItem.id,
                        label: `${runItem.status} · ${new Date(runItem.started_at).toLocaleString()} · ${runItem.id}`,
                      }))}
                    />
                    <Select
                      className="target-select"
                      size="small"
                      value={activeTargetId ?? undefined}
                      placeholder="选择账户/产品"
                      onChange={(value) => setSelectedTargetId(value)}
                      options={targetOptionIds.map((targetId) => ({
                        value: targetId,
                        label: targetLabel(targetId, monitorTargets),
                      }))}
                    />
                  </div>
                  {activeRun && activeRun.id !== latestRun?.id ? (
                    <div className="chart-note">
                      最新 run 是 {latestRun?.status}，当前曲线展示的是最近一次有曲线明细的历史 run：{activeRun.id}
                    </div>
                  ) : null}
                  {chartPoints.length ? (
                    <div className="chart-kpi-row">
                      <ChartKpi label="Target" value={activeTargetId ? targetLabel(activeTargetId, monitorTargets) : '-'} />
                      <ChartKpi label="Points" value={chartStats.points} />
                      <ChartKpi label="Max Abs Diff" value={formatNumber(chartStats.maxAbsDiff)} />
                      <ChartKpi label="Missing" value={chartStats.missing} />
                      <ChartKpi label="Abnormal" value={chartStats.abnormal} />
                    </div>
                  ) : null}
                  {chartPoints.length ? (
                      <DiffChart points={chartPoints} threshold={threshold} />
                  ) : (
                    <div className="empty-state">
                      <div>
                        <strong>{activeTargetId ? targetLabel(activeTargetId, monitorTargets) : '当前选择'}</strong>
                        <span>
                          {selectedTargetRow?.error_message ||
                            '这个 login 在当前 run 没有曲线明细，通常是接口、鉴权或解析失败导致。'}
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              </Card>
            ),
          },
          {
            key: 'accounts',
            label: simpleMode ? '多账号结果' : '账户与维度',
            children: (
              <Space direction="vertical" size={16} className="page">
                <Card>
                  <div className="section-heading">
                    <div>
                      <h3>{simpleMode ? '多账号范围' : 'Client Financials 多账号 Target Scope'}</h3>
                      <span>
                        {simpleMode
                          ? '当前先按 20 个 login 批量执行，每个 login 独立展示对比结果'
                          : '从 Safurisk Client Financials 页面来源解析 login，按 login / symbol / server 生成标准 target'}
                      </span>
                    </div>
                    <FileSearch size={18} color="#0f8f83" />
                  </div>
                  <div className="account-command-grid">
                    <SourceMetric label="来源页面" value={sourceOverview.pageUrl} />
                    <SourceMetric label="目标上限" value={`${sourceOverview.limit} logins`} />
                    <SourceMetric label={simpleMode ? '当前账号' : '解析模式'} value={simpleMode ? targetCount : sourceOverview.mode} />
                    <SourceMetric label={simpleMode ? '最新状态' : 'Resolved'} value={simpleMode ? latestRun?.status || '-' : targetCount} />
                  </div>
                  <div className="dimension-grid">
                    <DimensionBlock title="Symbol" data={recordFrom(monitorTargets?.stats?.by_symbol)} />
                    <DimensionBlock title="Safurisk MT" data={recordFrom(monitorTargets?.stats?.by_safurisk_mt)} />
                    <DimensionBlock title="RiskHub Server" data={recordFrom(monitorTargets?.stats?.by_riskhub_server_id)} />
                    {simpleMode ? null : <DimensionBlock title="Account Group" data={recordFrom(monitorTargets?.stats?.by_account_group)} />}
                    {simpleMode ? null : <DimensionBlock title="Account Source" data={recordFrom(monitorTargets?.stats?.by_account_source)} />}
                    {simpleMode ? null : <DimensionBlock title="Source Mode" data={recordFrom(monitorTargets?.stats?.by_target_source_mode)} />}
                    <DimensionBlock title="Latest Status" data={recordFrom((latestDimensionSummary as Record<string, unknown>).by_status)} />
                  </div>
                </Card>
                <Card className="data-card">
                  <div className="data-card-header">
                    <div>
                      <h3>{targetCount} Login 对比矩阵</h3>
                      <span>当前查看 run：{activeRun?.id ?? '-'}，每一行都是一个独立账户的 Time Decay 对比任务</span>
                    </div>
                    <UsersRound size={18} color="#2f6fed" />
                  </div>
                  <div className="target-filter-bar">
                    <Input.Search
                      allowClear
                      placeholder="搜索 login / symbol / target"
                      value={targetSearch}
                      onChange={(event) => setTargetSearch(event.target.value)}
                    />
                    <Select
                      value={targetStatus}
                      onChange={setTargetStatus}
                      options={[
                        { label: '全部状态', value: 'ALL' },
                        { label: 'PASS', value: 'PASS' },
                        { label: 'WARN', value: 'WARN' },
                        { label: 'FAIL', value: 'FAIL' },
                        { label: 'ERROR', value: 'ERROR' },
                        { label: 'UNKNOWN', value: 'UNKNOWN' },
                      ]}
                    />
                  </div>
                  <div className="table-wrap">
                    <Table
                      rowKey={(row) => String(row.target_id)}
                      dataSource={filteredTargetRows}
                      pagination={{ pageSize: 10 }}
                      columns={[
                        {
                          title: 'Login',
                          dataIndex: 'login',
                          render: (_, row) => (
                            <div className="target-login-cell">
                              <strong>{String(row.login)}</strong>
                              <span>{String(row.target_id)}</span>
                            </div>
                          ),
                        },
                        { title: 'Symbol', dataIndex: 'symbol' },
                        { title: 'Safurisk MT', dataIndex: 'safurisk_mt' },
                        { title: 'RiskHub Server', dataIndex: 'riskhub_server_id' },
                        ...(simpleMode
                          ? []
                          : [
                              { title: 'Group', dataIndex: 'account_group' },
                              { title: 'Rank', dataIndex: 'source_rank', align: 'right' as const },
                              { title: 'Source', dataIndex: 'account_source', ellipsis: true },
                            ]),
                        { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                        { title: '最大偏差', dataIndex: 'max_abs_diff', align: 'right' as const, render: formatNumber },
                        { title: '缺失点', dataIndex: 'missing_points', align: 'right' as const },
                        { title: '异常点', dataIndex: 'abnormal_points', align: 'right' as const },
                        { title: '错误原因', dataIndex: 'error_message', ellipsis: true, render: emptyDash },
                        {
                          title: '操作',
                          render: (_, row) => (
                            <Button
                              size="small"
                              onClick={() => {
                                if (activeRunId) setSelectedRunId(activeRunId);
                                setSelectedTargetId(String(row.target_id));
                                setActiveTab('chart');
                              }}
                            >
                              查看曲线
                            </Button>
                          ),
                        },
                      ]}
                    />
                  </div>
                </Card>
              </Space>
            ),
          },
          {
            key: 'findings',
            label: simpleMode ? '异常点' : '异常明细',
            children: (
              <Card className="data-card">
                <div className="data-card-header">
                  <div>
                    <h3>{simpleMode ? '异常点' : 'Finding 明细'}</h3>
                    <span>{simpleMode ? '当前 run 的异常、缺失、接口错误都会集中在这里' : `当前查看 run：${activeRun?.id ?? '-'}`}</span>
                  </div>
                  <AlertTriangle size={18} color="#b7791f" />
                </div>
                <div className="table-wrap">
                <Table
                  rowKey="id"
                  dataSource={findings}
                  columns={[
                    { title: '级别', dataIndex: 'severity', render: (value) => <Severity value={value} /> },
                    { title: 'Target', dataIndex: 'target_id', ellipsis: true },
                    { title: '类型', dataIndex: 'finding_type' },
                    { title: '时间', dataIndex: 'time_value', render: (value) => (value === null ? '-' : `${value}s`) },
                    { title: 'Left', dataIndex: 'left_value', render: numberCell },
                    { title: 'Right', dataIndex: 'right_value', render: numberCell },
                    { title: 'Abs Diff', dataIndex: 'abs_diff', render: numberCell },
                    { title: 'Flags', dataIndex: 'flags', render: (flags) => <span className="flag-text-cell">{flagText(flags)}</span> },
                  ]}
                />
                </div>
              </Card>
            ),
          },
          ...(simpleMode ? [
          {
            key: 'report',
            label: '报表',
            children: (
              <Space direction="vertical" size={16} className="page">
                <Card>
                  <div className="section-heading">
                    <div>
                      <h3>Login 曲线报表</h3>
                      <span>按当前 run、login、symbol、日期范围和阈值生成</span>
                    </div>
                    <Space>
                      <Button
                        size="small"
                        icon={<RefreshCw size={14} />}
                        loading={reportRefreshing}
                        disabled={!activeRunId}
                        onClick={refreshReport}
                      >
                        刷新报表
                      </Button>
                      <FileText size={18} color="#2f6fed" />
                    </Space>
                  </div>
                  <div className="report-selector-row">
                    <Select
                      value={activeTargetId ?? undefined}
                      placeholder="选择报表 login"
                      onChange={(value) => setSelectedTargetId(value)}
                      options={targetOptionIds.map((targetId) => ({
                        value: targetId,
                        label: targetLabel(targetId, monitorTargets),
                      }))}
                    />
                    <span className="report-source-badge">
                      {activeReport ? `已落库 · ${activeReport.id}` : '运行详情'}
                    </span>
                  </div>
                  <div className="account-command-grid">
                    <SourceMetric label="Login" value={reportConditions.login} />
                    <SourceMetric label="Symbol" value={reportConditions.symbol} />
                    <SourceMetric label="日期范围" value={reportConditions.dateRange} />
                    <SourceMetric label="阈值" value={`abs diff <= ${reportConditions.threshold}`} />
                  </div>
                  <div className="account-command-grid report-condition-grid">
                    <SourceMetric label="Safurisk MT" value={reportConditions.safuriskMt} />
                    <SourceMetric label="RiskHub Server" value={reportConditions.riskhubServerId} />
                    <SourceMetric label="时间窗口" value={`${reportConditions.windowMin}s 到 ${reportConditions.windowMax}s`} />
                    <SourceMetric label="Run" value={reportConditions.runId} />
                  </div>
                </Card>
                <Card>
                  <div className="section-heading" style={{ marginBottom: 12 }}>
                    <div>
                      <h3>曲线图</h3>
                      <span>Safurisk、RiskHub 和 Abs Diff 同图展示，红色虚线是阈值</span>
                    </div>
                    <Gauge size={18} color="#0f8f83" />
                  </div>
                  {reportChartPoints.length ? (
                    <DiffChart points={reportChartPoints} threshold={reportConditions.threshold} />
                  ) : (
                    <div className="empty-state">
                      <div>
                        <strong>{activeTargetId ? targetLabel(activeTargetId, monitorTargets) : '当前选择'}</strong>
                        <span>{selectedTargetRow?.error_message || '当前 login 没有可展示的 x-y 曲线数据。'}</span>
                      </div>
                    </div>
                  )}
                </Card>
                <Card className="data-card">
                  <div className="data-card-header">
                    <div>
                      <h3>Time Decay X-Y 数据</h3>
                      <span>每一行是一个 time-decay x 轴点，展示两边 y 值、差值和阈值判断</span>
                    </div>
                    <Rows3 size={18} color="#2f6fed" />
                  </div>
                  <div className="table-wrap">
                    <Table
                      rowKey={(row) => `${row.target_id}-${row.time}`}
                      dataSource={visibleReportRows}
                      pagination={{ pageSize: 12 }}
                      columns={[
                        { title: 'X(time)', dataIndex: 'x' },
                        { title: 'Safurisk Y', dataIndex: 'safurisk_y', align: 'right' as const, render: numberCell },
                        { title: 'RiskHub Y', dataIndex: 'riskhub_y', align: 'right' as const, render: numberCell },
                        { title: 'Diff', dataIndex: 'diff', align: 'right' as const, render: numberCell },
                        { title: 'Abs Diff', dataIndex: 'abs_diff', align: 'right' as const, render: numberCell },
                        { title: '阈值', dataIndex: 'threshold', align: 'right' as const, render: numberCell },
                        { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                        { title: 'Flags', dataIndex: 'flags', render: (flags) => <span className="flag-text-cell">{flagText(flags)}</span> },
                      ]}
                    />
                  </div>
                </Card>
              </Space>
            ),
          },
          ] : []),
          ...(simpleMode ? [] : [
          {
            key: 'details',
            label: '对账明细',
            children: (
              <Card className="data-card">
                <div className="data-card-header">
                  <div>
                    <h3>Comparison Details</h3>
                    <span>当前查看 run：{activeRun?.id ?? '-'}，所有指标类型都会落到统一明细模型</span>
                  </div>
                  <GitCompareArrows size={18} color="#2f6fed" />
                </div>
                <div className="table-wrap">
                  <Table
                    rowKey="id"
                    dataSource={details}
                    pagination={{ pageSize: 12 }}
                    columns={[
                      { title: 'Target', dataIndex: 'target_id', ellipsis: true },
                      { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                      { title: '级别', dataIndex: 'severity', render: (value) => <Severity value={value} /> },
                      { title: '时间', dataIndex: 'time_value', render: (value) => (value === null ? '-' : `${value}s`) },
                      { title: 'Left', dataIndex: 'left_value', render: numberCell },
                      { title: 'Right', dataIndex: 'right_value', render: numberCell },
                      { title: 'Diff', dataIndex: 'diff', render: numberCell },
                      { title: 'Abs Diff', dataIndex: 'abs_diff', render: numberCell },
                      { title: 'Flags', dataIndex: 'flags', render: (flags) => <span className="flag-text-cell">{flagText(flags)}</span> },
                    ]}
                  />
                </div>
              </Card>
            ),
          },
          { key: 'schema', label: 'Schema', children: <Card><JsonBlock value={monitor.schema_definition} /></Card> },
          { key: 'rule', label: '对比规则', children: <Card><JsonBlock value={monitor.compare_rule} /></Card> },
          { key: 'targets', label: 'Target Source', children: <Card><JsonBlock value={monitorTargets || monitor.targets} /></Card> },
          ]),
        ]}
      />
    </Space>
  );
}

interface SourceOverview {
  id: string;
  type: string;
  mode: string;
  pageUrl: string;
  limit: number;
  resolvedTargets: number;
  description: string;
}

function TimeDecaySourcePanel({
  sourceOverview,
  targetCount,
  statusCounts,
  hasAuthError,
  simpleMode,
}: {
  sourceOverview: SourceOverview;
  targetCount: number;
  statusCounts: Record<string, number>;
  hasAuthError: boolean;
  simpleMode: boolean;
}) {
  const pass = Number(statusCounts.PASS || 0);
  const warn = Number(statusCounts.WARN || 0);
  const fail = Number(statusCounts.FAIL || 0);
  const error = Number(statusCounts.ERROR || 0);
  return (
    <Card className="time-decay-source-card">
      <div className="source-panel-head">
        <div>
          <span className="source-eyebrow">{simpleMode ? '第一版监控范围' : 'Multi Account Time Decay Scope'}</span>
          <h3>
            {simpleMode
              ? `平仓资金余额走势图：前 ${sourceOverview.limit || 30} 个 login 批量比对`
              : `Safurisk Client Financials 前 ${sourceOverview.limit || 30} 个 login 批量比对`}
          </h3>
          <p>
            {simpleMode
              ? '从 Safurisk Client Financials 取账号范围，逐个拉取 Safurisk 与 RiskHub 曲线，在 -30s 到 480s 窗口内按同一时刻偏差判断是否正常。'
              : sourceOverview.description}
          </p>
        </div>
        <div className={hasAuthError ? 'source-health source-health-warn' : 'source-health'}>
          {hasAuthError ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
          <span>{hasAuthError ? 'Auth 需要刷新' : '范围已就绪'}</span>
        </div>
      </div>

      <div className="source-flow">
        <SourceNode
          icon={<FileSearch size={18} />}
          label={simpleMode ? '账号来源' : 'Safurisk Page'}
          value={sourceOverview.pageUrl}
        />
        <ArrowRight className="source-arrow" size={18} />
        <SourceNode
          icon={simpleMode ? <Rows3 size={18} /> : <DatabaseZap size={18} />}
          label={simpleMode ? '监控账号' : 'Target Resolver'}
          value={simpleMode ? `${targetCount} logins` : `${sourceOverview.type} · ${sourceOverview.mode}`}
        />
        <ArrowRight className="source-arrow" size={18} />
        <SourceNode
          icon={simpleMode ? <Gauge size={18} /> : <Rows3 size={18} />}
          label={simpleMode ? '对比规则' : 'Login Fan-out'}
          value={simpleMode ? '-30s 到 480s · 偏差 <= 40' : `${targetCount} resolved targets`}
        />
        <ArrowRight className="source-arrow" size={18} />
        <SourceNode
          icon={<Workflow size={18} />}
          label={simpleMode ? '执行结果' : 'Per Login Compare'}
          value={`PASS ${pass} · WARN ${warn} · FAIL ${fail} · ERROR ${error}`}
        />
      </div>
    </Card>
  );
}

function SourceNode({ icon, label, value }: { icon: ReactNode; label: string; value: ReactNode }) {
  return (
    <div className="source-node">
      <div className="source-node-icon">{icon}</div>
      <div>
        <span>{label}</span>
        <strong>{value}</strong>
      </div>
    </div>
  );
}

function SourceMetric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="source-metric">
      <span>{label}</span>
      <strong>{value || '-'}</strong>
    </div>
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

function buildSourceOverview(monitorTargets: MonitorTargets | null, monitor: Monitor | null): SourceOverview {
  const schema = asRecord(monitor?.schema_definition);
  const resolution = asRecord(monitorTargets?.target_resolution || schema.target_resolution);
  const sources = arrayFrom(resolution.sources);
  const sourceStats = arrayFrom(monitorTargets?.stats?.resolved_sources);
  const clientSource =
    sources.find((source) => String(source.id || '').includes('client_financials')) ||
    sources.find((source) => String(source.type || '').includes('client_financials')) ||
    sources[0] ||
    {};
  const stat =
    sourceStats.find((item) => String(item.id || '') === String(clientSource.id || '')) ||
    sourceStats[0] ||
    {};
  const limit = Number(clientSource.target_limit || clientSource.limit || stat.configured_limit || monitorTargets?.stats?.total || 0);
  return {
    id: String(clientSource.id || stat.id || '-'),
    type: String(clientSource.type || stat.type || '-'),
    mode: String(stat.mode || clientSource.resolver_mode || clientSource.mode || '-'),
    pageUrl: String(clientSource.page_url || stat.page_url || '-'),
    limit,
    resolvedTargets: Number(stat.resolved_targets || monitorTargets?.stats?.total || 0),
    description: String(
      clientSource.description ||
        '从 Safurisk Client Financials 页面解析 login，再按账户逐个执行 Time Decay 曲线一致性比对。',
    ),
  };
}

function buildTargetRows(monitorTargets: MonitorTargets | null, activeRun: MonitorRun | null) {
  const runTargets = arrayFrom((activeRun?.summary as Record<string, unknown> | undefined)?.targets);
  const runTargetMap = new Map(runTargets.map((target) => [String(target.target_id), target]));
  return (monitorTargets?.targets || []).map((target) => {
    const targetId = String(target.target_id);
    const dimensions = asRecord(target.dimensions);
    const runTarget = runTargetMap.get(targetId) || {};
    return {
      target_id: targetId,
      login: String(target.login ?? dimensions.login ?? '-'),
      symbol: String(target.symbol ?? dimensions.symbol ?? '-'),
      safurisk_mt: String(target.safurisk_mt ?? dimensions.safurisk_mt ?? '-'),
      riskhub_server_id: String(target.riskhub_server_id ?? dimensions.riskhub_server_id ?? '-'),
      account_group: String(dimensions.account_group ?? target.account_group ?? '-'),
      account_source: String(dimensions.account_source ?? target.account_source ?? '-'),
      priority: String(dimensions.priority ?? target.priority ?? '-'),
      source_rank: Number(dimensions.source_rank ?? target.source_rank ?? 0) || '-',
      target_source_mode: String(dimensions.target_source_mode ?? target.target_source_mode ?? '-'),
      source_page_url: String(dimensions.source_page_url ?? target.source_page_url ?? '-'),
      status: String(runTarget.status ?? 'UNKNOWN'),
      max_abs_diff: numberOrNull(runTarget.max_abs_diff),
      missing_points: Number(runTarget.missing_points ?? 0),
      abnormal_points: Number(runTarget.abnormal_points ?? 0),
      error_message: String(runTarget.error_message ?? ''),
    };
  });
}

function filterTargetRows(rows: Array<Record<string, unknown>>, search: string, status: string) {
  const keyword = search.trim().toLowerCase();
  return rows.filter((row) => {
    const statusMatch = status === 'ALL' || String(row.status) === status;
    const text = `${row.target_id} ${row.login} ${row.symbol} ${row.account_group} ${row.account_source}`.toLowerCase();
    return statusMatch && (!keyword || text.includes(keyword));
  });
}

function buildReportRows(details: ComparisonDetail[], activeTargetId: string | null, threshold: number) {
  return details
    .filter((detail) => detail.time_value !== null && detail.time_value > -999999)
    .filter((detail) => !activeTargetId || detail.target_id === activeTargetId)
    .map((detail) => ({
      target_id: detail.target_id,
      time: detail.time_value,
      x: `${detail.time_value}s`,
      safurisk_y: detail.left_value,
      riskhub_y: detail.right_value,
      diff: detail.diff,
      abs_diff: detail.abs_diff,
      threshold,
      status: detail.status,
      flags: normalizeFlags(detail.flags),
    }))
    .sort((left, right) => Number(left.time || 0) - Number(right.time || 0));
}

function timeDecayReportTargets(report: ReportSnapshot | null) {
  const summary = asRecord(report?.summary);
  const timeDecay = asRecord(summary.time_decay);
  return arrayFrom(timeDecay.targets);
}

function buildSnapshotReportRows(target: Record<string, unknown> | null, fallbackThreshold: number) {
  const targetId = String(target?.target_id || '');
  return arrayFrom(target?.xy_data)
    .map((row) => {
      const thresholdValue = numberOrNull(row.threshold) ?? fallbackThreshold;
      const time = numberOrNull(row.time);
      return {
        target_id: targetId,
        time,
        x: String(row.x || (time === null ? '-' : `${time}s`)),
        safurisk_y: numberOrNull(row.safurisk_y),
        riskhub_y: numberOrNull(row.riskhub_y),
        diff: numberOrNull(row.diff),
        abs_diff: numberOrNull(row.abs_diff),
        threshold: thresholdValue,
        status: String(row.status || 'UNKNOWN'),
        severity: String(row.severity || ''),
        flags: normalizeFlags(row.flags),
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

function buildReportConditions(
  target: Record<string, unknown> | null,
  row: Record<string, unknown> | null,
  monitorTargets: MonitorTargets | null,
  fallbackThreshold: number,
  fallbackWindow: { min: number; max: number },
  activeRun: MonitorRun | null,
) {
  const conditions = asRecord(target?.search_conditions);
  const thresholds = asRecord(conditions.thresholds);
  const window = asRecord(conditions.window);
  const threshold = numberOrNull(conditions.threshold) ?? numberOrNull(thresholds.abs_diff_normal_lte) ?? fallbackThreshold;
  const windowMin = numberOrNull(window.min) ?? numberOrNull(window.min_time_inclusive) ?? fallbackWindow.min;
  const windowMax = numberOrNull(window.max) ?? numberOrNull(window.max_time_inclusive) ?? fallbackWindow.max;
  const login = conditions.login ?? target?.login ?? row?.login ?? '-';
  const symbol = conditions.symbol ?? target?.symbol ?? row?.symbol ?? '-';
  const safuriskMt = conditions.safurisk_mt ?? row?.safurisk_mt ?? '-';
  const riskhubServerId = conditions.riskhub_server_id ?? row?.riskhub_server_id ?? '-';
  const startDate = conditions.start_date ?? targetStartDate(row, monitorTargets);
  const endDate = conditions.end_date ?? targetEndDate(row, monitorTargets);
  return {
    login: String(login || '-'),
    symbol: String(symbol || '-'),
    safuriskMt: String(safuriskMt || '-'),
    riskhubServerId: String(riskhubServerId || '-'),
    dateRange: `${String(startDate || '-')} ~ ${String(endDate || '-')}`,
    threshold,
    windowMin,
    windowMax,
    runId: activeRun?.id || '-',
  };
}

function ruleThreshold(monitor: Monitor | null) {
  const rule = asRecord(monitor?.compare_rule);
  const thresholds = asRecord(rule.thresholds);
  const value = Number(thresholds.abs_diff_normal_lte ?? 40);
  return Number.isFinite(value) ? value : 40;
}

function ruleWindow(monitor: Monitor | null) {
  const rule = asRecord(monitor?.compare_rule);
  const window = asRecord(rule.window);
  const min = Number(window.min_time_inclusive ?? -30);
  const max = Number(window.max_time_inclusive ?? 480);
  return {
    min: Number.isFinite(min) ? min : -30,
    max: Number.isFinite(max) ? max : 480,
  };
}

function targetDateRange(row: Record<string, unknown> | null, monitorTargets: MonitorTargets | null) {
  if (!row) return '-';
  const startDate = String(targetStartDate(row, monitorTargets) || '-');
  const endDate = String(targetEndDate(row, monitorTargets) || '-');
  return `${startDate} ~ ${endDate}`;
}

function targetStartDate(row: Record<string, unknown> | null, monitorTargets: MonitorTargets | null) {
  if (!row) return null;
  const target = (monitorTargets?.targets || []).find((item) => String(item.target_id) === String(row.target_id));
  const conditions = asRecord(target?.search_conditions);
  return target?.start_date ?? conditions.start_date ?? null;
}

function targetEndDate(row: Record<string, unknown> | null, monitorTargets: MonitorTargets | null) {
  if (!row) return null;
  const target = (monitorTargets?.targets || []).find((item) => String(item.target_id) === String(row.target_id));
  const conditions = asRecord(target?.search_conditions);
  return target?.end_date ?? conditions.end_date ?? null;
}


function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}

function numberOrNull(value: unknown) {
  if (value === null || value === undefined || value === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function targetLabel(targetId: string, monitorTargets: MonitorTargets | null) {
  const target = (monitorTargets?.targets || []).find((item) => String(item.target_id) === targetId);
  if (!target) return targetId;
  const dimensions = asRecord(target.dimensions);
  const login = String(target.login ?? '-');
  const symbol = String(target.symbol ?? '-');
  const mt = String(target.safurisk_mt ?? '-');
  const server = String(target.riskhub_server_id ?? '-');
  const rank = dimensions.source_rank || target.source_rank;
  const prefix = rank ? `#${rank} ` : '';
  return `${prefix}${login} · ${symbol} · Safu ${mt} · RH ${server}`;
}

function ChartKpi({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="chart-kpi">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function chartPointStats(points: ComparisonDetail[]) {
  const absDiffs = points
    .map((point) => point.abs_diff)
    .filter((value): value is number => value !== null && value !== undefined);
  return {
    points: points.length,
    maxAbsDiff: absDiffs.length ? Math.max(...absDiffs) : null,
    missing: points.filter((point) => point.status.startsWith('missing')).length,
    abnormal: points.filter((point) => point.status === 'abnormal').length,
  };
}

function unique(values: string[]) {
  return Array.from(new Set(values));
}

function hasComparableDetails(run: MonitorRun) {
  const detailsCount = Number((run.summary as Record<string, unknown>)?.details_count || 0);
  return run.max_abs_diff !== null || (run.status !== 'ERROR' && detailsCount > 1);
}

function SummaryTile({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="summary-tile">
      <span>{label}</span>
      <strong>{value}</strong>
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

function numberCell(value: number | null) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(4);
}

function flagText(flags: unknown) {
  if (!Array.isArray(flags)) return '-';
  return flags.map(String).join(', ');
}

function normalizeFlags(flags: unknown) {
  return Array.isArray(flags) ? flags.map(String) : [];
}

function formatNumber(value: number | null) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(2);
}

function emptyDash(value: unknown) {
  const text = String(value || '').trim();
  return text || '-';
}
