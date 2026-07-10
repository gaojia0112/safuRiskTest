import { Alert, App, Button, Card, DatePicker, Input, InputNumber, Select, Space, Spin, Table, Tooltip } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { BarChart3, Clock3, Download, ExternalLink, Gauge, GitCompareArrows, KeyRound, Play, RefreshCw, RotateCcw, Save, Table2, Target } from 'lucide-react';
import type { ReactNode } from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { ComparisonDetail, Monitor, MonitorRun, MonitorTargets } from '../api/types';
import { DiffChart } from '../components/DiffChart';
import { StatusBadge } from '../components/StatusBadge';
import { saveBinaryFile, saveHtmlText } from '../utils/download';

const MONITOR_ID = 'monitor_time_decay_balance_curve';
const SAFURISK_WEB_BASE_URL = 'https://safurisk.com';
const RISKHUB_WEB_BASE_URL = 'https://riskhub-mh.sigmarisk.com.au';
const NO_TRADE_SYMBOL_PLACEHOLDER = '__NO_SYMBOL__';
const NO_TRADE_SYMBOL_NOTICE = '此用户当前无交易symbol';
const RISKHUB_NO_EXACT_SERIES_ERROR = 'riskhub response has no exact series for';
const RISKHUB_NO_EXACT_SERIES_NOTICE = '执行错误：riskhub response has no exact series for';
const OVERVIEW_SOURCE_OPTIONS = [
  { label: '全部 Source', value: 'all' },
  { label: 'MT5Live', value: 'MT5Live' },
  { label: 'MT4Live', value: 'MT4Live' },
];
const TARGET_LIMIT_OPTIONS = [
  { label: '取 10 个', value: '10' },
  { label: '取 20 个', value: '20' },
  { label: '取 30 个', value: '30' },
  { label: '自定义', value: 'custom' },
];
const { RangePicker } = DatePicker;

type TimeDecayView = 'overview' | 'login-report' | 'xy-detail' | 'allure-report';
type TimeDecayPositionMode = 'close' | 'open' | 'close&open';

type PointRow = {
  key: string;
  target_id: string;
  time: number | null;
  x: string;
  safurisk_y: number | null;
  riskhub_y: number | null;
  diff: number | null;
  abs_diff: number | null;
  status: string;
  flags: string[];
};

type XYDetailExportRow = PointRow & {
  login: string;
  symbol: string;
  position: string;
  safuriskMt: string;
  riskhubServerId: string;
  dateRange: string;
};

type ComparisonOption = {
  value: string;
  label: ReactNode;
  searchText: string;
  targetId: string;
};

type LoginReportRow = {
  key: string;
  targetId: string;
  login: string;
  symbol: string;
  status: string;
  position: string;
  sourceRank: number | null;
  netLots: number | null;
  selectedSymbolCloseCount: number | null;
  selectedSymbolCount: number | null;
  safuriskSymbolCount: number | null;
  safuriskSymbolCloseCount: number | null;
  riskhubSymbolCount: number | null;
  safuriskMt: string;
  riskhubServerId: string;
  safuriskOrderType: string;
  riskhubAction: string;
  dateRange: string;
  points: number;
  commonPoints: number | null;
  abnormalPoints: number;
  overThresholdPoints: number;
  overThresholdTimes: string;
  overThresholdDetails: string[];
  missingPoints: number;
  maxAbsDiff: number | null;
  avgAbsDiff: number | null;
  p95AbsDiff: number | null;
  worstTime: string;
  worstSafurisk: number | null;
  worstRiskhub: number | null;
  worstAbsDiff: number | null;
  coverage: string;
  conclusion: string;
  notice: string;
  skipTimeDecay: boolean;
  symbolUnavailable: boolean;
  errorMessage: string;
  safuriskUrl: string;
  riskhubUrl: string;
};

type LoginSymbolMeta = {
  count: number;
  index: number;
};

type SourceState = {
  visible: boolean;
  alertType: 'success' | 'info' | 'warning' | 'error';
  title: string;
  description: string;
  emptyDescription: string;
  runDisabledReason: string;
};

type TimeWindow = {
  min: number;
  max: number;
  maxExclusive: boolean;
};

type DateRangeValue = [Dayjs, Dayjs] | null;

type TestReport = {
  title: string;
  generatedAt: string;
  runId: string;
  runStatus: string;
  maxAbsDiff: number | null;
  dateRange: string;
  window: string;
  threshold: number;
  position: string;
  source: string;
  totalLogins: number;
  verdict: string;
  tone: 'pass' | 'warn' | 'fail' | 'info';
  markdown: string;
};

export default function TimeDecayCompare({
  view = 'overview',
  positionMode = 'close',
}: {
  view?: TimeDecayView;
  positionMode?: TimeDecayPositionMode;
}) {
  const { message } = App.useApp();
  const positionCopy = timeDecayPositionCopy(positionMode);
  const modeBasePath = timeDecayModeBasePath(positionMode);
  const [monitor, setMonitor] = useState<Monitor | null>(null);
  const [monitorTargets, setMonitorTargets] = useState<MonitorTargets | null>(null);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [details, setDetails] = useState<ComparisonDetail[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedTargetId, setSelectedTargetId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [savingReport, setSavingReport] = useState(false);
  const detailRequestSeq = useRef(0);
  const dateRangeInitialized = useRef(false);
  const [runDateRange, setRunDateRange] = useState<DateRangeValue>(null);
  const [manualLoginInput, setManualLoginInput] = useState('');
  const [overviewSource, setOverviewSource] = useState('all');
  const [targetLimitMode, setTargetLimitMode] = useState('30');
  const [customTargetLimit, setCustomTargetLimit] = useState<number | null>(30);
  const [targetOffset, setTargetOffset] = useState<number | null>(0);

  const load = async (preferredRunId?: string | null, options: { resolveTargets?: boolean } = {}) => {
    setLoading(true);
    try {
      const [monitorData, targetData, runData] = await Promise.all([
        api.monitor(MONITOR_ID),
        options.resolveTargets ? api.monitorTargets(MONITOR_ID) : Promise.resolve(null),
        api.runs(),
      ]);
      const monitorRuns = runData
        .filter((run) => run.monitor_id === MONITOR_ID)
        .filter((run) => runMatchesPositionMode(run, positionMode))
        .sort((left, right) => compareRunsForPosition(left, right, positionMode));
      setMonitor(monitorData);
      if (targetData) {
        setMonitorTargets(targetData);
      }
      setRuns(monitorRuns);
      setSelectedRunId(selectRunId(monitorRuns, preferredRunId === undefined ? selectedRunId : preferredRunId));
    } catch (error) {
      message.error(error instanceof Error ? error.message : '加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelectedRunId(null);
    setSelectedTargetId(null);
    load(null);
  }, [positionMode]);

  useEffect(() => {
    if (dateRangeInitialized.current || !monitor) return;
    setRunDateRange(plannedQueryDateRangeValue(monitor));
    dateRangeInitialized.current = true;
  }, [monitor]);

  useEffect(() => {
    if (!selectedRunId) {
      setDetails([]);
      return;
    }

    const requestSeq = detailRequestSeq.current + 1;
    detailRequestSeq.current = requestSeq;
    setDetailLoading(true);
    api
      .details(selectedRunId)
      .then((data) => {
        if (detailRequestSeq.current === requestSeq) {
          setDetails(data);
        }
      })
      .catch((error) => {
        if (detailRequestSeq.current === requestSeq) {
          setDetails([]);
          message.error(error instanceof Error ? error.message : '加载对比明细失败');
        }
      })
      .finally(() => {
        if (detailRequestSeq.current === requestSeq) {
          setDetailLoading(false);
        }
      });
  }, [selectedRunId]);

  const activeRun = runs.find((run) => run.id === selectedRunId) ?? null;
  const latestRun = runs[0] ?? null;
  const threshold = ruleThreshold(monitor);
  const compareWindow = ruleWindow(monitor);
  const plannedDateRange = useMemo(() => plannedQueryDateRange(monitor), [monitor]);
  const selectedRunDateRangeText = dateRangeText(runDateRange) || plannedDateRange;
  const filteredMonitorTargets = useMemo(
    () => filterMonitorTargetsByPosition(monitorTargets, positionMode),
    [monitorTargets, positionMode],
  );
  const sourceTargetCount = numberOrNull(filteredMonitorTargets?.stats?.total) ?? 0;
  const comparisonOptions = useMemo(
    () => buildComparisonOptions(filteredMonitorTargets, activeRun, threshold, positionMode),
    [filteredMonitorTargets, activeRun, threshold, positionMode],
  );
  const sourceWarning = filteredMonitorTargets?.warnings?.[0] || '';
  const sourceState = useMemo(
    () => (filteredMonitorTargets ? targetSourceState(sourceWarning, sourceTargetCount) : idleTargetSourceState()),
    [filteredMonitorTargets, sourceWarning, sourceTargetCount],
  );
  const targetsResolved = filteredMonitorTargets !== null;
  const hasResolvedTargets = !targetsResolved || sourceTargetCount > 0;
  const targetOptionIds = useMemo(() => comparisonOptions.map((option) => option.targetId), [comparisonOptions]);
  const activeTargetId =
    selectedTargetId && targetOptionIds.includes(selectedTargetId)
      ? selectedTargetId
      : targetOptionIds[0] ?? null;
  const activeComparisonValue = activeTargetId ?? undefined;
  const displayRun = activeRun;
  const activeTarget = useMemo(
    () => (filteredMonitorTargets?.targets || []).find((target) => String(target.target_id) === String(activeTargetId)) || null,
    [filteredMonitorTargets, activeTargetId],
  );
  const activeTargetSummary = useMemo(
    () => runTargetSummary(activeRun, activeTargetId),
    [activeRun, activeTargetId],
  );
  const chartPoints = useMemo(
    () =>
      activeTargetId
        ? details.filter(
            (detail) =>
              detail.time_value !== null &&
              timeInWindow(detail.time_value, compareWindow) &&
              detail.target_id === activeTargetId,
          )
        : [],
    [details, activeTargetId, compareWindow.min, compareWindow.max, compareWindow.maxExclusive],
  );
  const pointRows = useMemo(() => buildPointRows(chartPoints, threshold), [chartPoints, threshold]);
  const stats = useMemo(() => chartPointStats(chartPoints), [chartPoints]);
  const conditions = useMemo(
    () => targetConditions(activeTarget, activeTargetSummary, compareWindow, threshold),
    [activeTarget, activeTargetSummary, compareWindow, threshold],
  );
  const loginReportRows = useMemo(
    () => buildLoginReportRows(activeRun, details, filteredMonitorTargets, compareWindow, threshold, positionMode),
    [activeRun, details, filteredMonitorTargets, compareWindow.min, compareWindow.max, compareWindow.maxExclusive, threshold, positionMode],
  );
  const activeLoginReportRow = useMemo(
    () => loginReportRows.find((row) => row.targetId === activeTargetId) || null,
    [loginReportRows, activeTargetId],
  );
  const allXYPointRows = useMemo(
    () => buildAllXYPointRows(details, loginReportRows, compareWindow, threshold),
    [details, loginReportRows, compareWindow.min, compareWindow.max, compareWindow.maxExclusive, threshold],
  );
  const resolvedTargetCount = targetsResolved ? sourceTargetCount : uniqueLoginCount(loginReportRows);
  const hasDisplayData = comparisonOptions.length > 0;
  const testReport = useMemo(
    () => buildTestReport(activeRun, loginReportRows, compareWindow, threshold),
    [activeRun, loginReportRows, compareWindow.min, compareWindow.max, compareWindow.maxExclusive, threshold],
  );
  const readableReportHighlights = useMemo(
    () => buildReadableReportHighlights(testReport, activeRun, loginReportRows),
    [testReport, activeRun, loginReportRows],
  );
  const reportStatusCounts = useMemo(() => statusCounts(loginReportRows), [loginReportRows]);
  const reportMissingPoints = useMemo(
    () => loginReportRows.reduce((sum, row) => sum + row.missingPoints, 0),
    [loginReportRows],
  );
  const pageCopy = timeDecayViewCopy(view, positionCopy.label);
  const hasClearableResult = Boolean(activeRun || runs.length || details.length || monitorTargets);

  useEffect(() => {
    if (!activeTargetId || !runs.length) return;
    setSelectedRunId((current) => selectRunIdForTarget(runs, activeTargetId, current));
  }, [activeTargetId, runs]);

  const runMonitor = async () => {
    if (!hasResolvedTargets) {
      message.warning(sourceState.runDisabledReason);
      return;
    }
    if (!runDateRange) {
      message.warning('请选择 Time Decay 查询日期范围');
      return;
    }

    const manualLogins = parseManualLoginInput(manualLoginInput);
    if (manualLogins.invalid.length) {
      message.warning(`手动添加 login 只支持数字：${manualLogins.invalid.join('、')}`);
      return;
    }
    const targetLimit = resolvedTargetLimit(targetLimitMode, customTargetLimit);
    if (targetLimit === null) {
      message.warning('取值数量请输入 1-100 的整数');
      return;
    }
    const resolvedOffset = resolvedTargetOffset(targetOffset);
    if (resolvedOffset === null) {
      message.warning('跳过数量请输入 0-1000 的整数');
      return;
    }

    setRunning(true);
    try {
      const result = await api.runMonitor(MONITOR_ID, {
        start_date: formatDayjsDate(runDateRange[0]),
        end_date: formatDayjsDate(runDateRange[1]),
        position_mode: positionMode,
        manual_logins: manualLogins.logins,
        overview_source: overviewSource === 'all' ? undefined : overviewSource,
        target_limit: targetLimit,
        target_offset: resolvedOffset,
      });
      const firstTargetId = firstRunTargetId(result);
      setRuns((current) => upsertRun(current, result));
      setSelectedRunId(result.id);
      setSelectedTargetId(firstTargetId);
      if (result.status === 'ERROR' && result.error_message) {
        message.error(`执行失败：${result.error_message}`);
      } else if (result.error_targets || result.fail_targets) {
        message.warning(`执行完成：${result.fail_targets} 个失败，${result.error_targets} 个错误，Run ${result.id}`);
      } else if (result.warn_targets) {
        message.warning(`执行完成：${result.warn_targets} 个账号需关注，Run ${result.id}`);
      } else {
        message.success(`执行完成：全部通过，Run ${result.id}`);
      }
      await load(result.id);
      setSelectedRunId(result.id);
      setSelectedTargetId(firstTargetId);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '运行失败');
    } finally {
      setRunning(false);
    }
  };

  const clearResult = () => {
    setRuns([]);
    setDetails([]);
    setMonitorTargets(null);
    setSelectedRunId(null);
    setSelectedTargetId(null);
    message.success('Time Decay 对比结果已清空');
  };

  const exportTestReport = async () => {
    if (!testReport || !activeRun) return;
    setExporting(true);
    try {
      submitExcelDownload({
        report: testReport,
        rows: loginReportRows,
      });
      message.success(`Excel 已导出：${loginReportRows.length} 条列表数据`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '导出 Excel 失败');
    } finally {
      setExporting(false);
    }
  };

  const exportAllXYDetails = async () => {
    if (!activeRun) {
      message.warning('没有可导出的 Run，请先运行对比');
      return;
    }
    if (!allXYPointRows.length) {
      message.warning(detailLoading ? 'X-Y 明细还在加载，请稍后再导出' : '当前 Run 没有可导出的 X-Y 明细');
      return;
    }
    setExporting(true);
    try {
      const content = buildXYDetailsXlsx(activeRun, testReport, allXYPointRows);
      saveBinaryFile(
        timeDecayXYDetailFilename(positionMode, activeRun),
        content,
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      );
      message.success(`X-Y 明细 Excel 已导出：${allXYPointRows.length} 个点位，覆盖 ${uniqueXYLogins(allXYPointRows)} 个 login`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : '导出 X-Y 明细失败');
    } finally {
      setExporting(false);
    }
  };

  const saveLocalReport = async () => {
    if (!activeRun || !testReport) {
      message.warning('没有可保存的 Time Decay 报告，请先运行对比');
      return;
    }
    setSavingReport(true);
    try {
      const saved = await downloadCurrentTimeDecayReport({
        run: activeRun,
        report: testReport,
        rows: loginReportRows,
        highlights: readableReportHighlights,
      });
      if (saved) message.success('Time Decay 报告已保存到本地');
    } catch (error) {
      message.error(error instanceof Error ? error.message : '保存本地报告失败');
    } finally {
      setSavingReport(false);
    }
  };

  if (loading && !monitor) {
    return (
      <div className="basic-loading">
        <Spin />
      </div>
    );
  }

  return (
    <Space direction="vertical" size={16} className="basic-page">
      <section className="basic-header">
        <div>
          <div className="basic-kicker">
            <GitCompareArrows size={14} />
            Time Decay · {positionCopy.label}
          </div>
          <h1>{pageCopy.title}</h1>
          <div className="basic-subtitle">{pageCopy.subtitle}</div>
        </div>
        <div className="basic-header-actions">
          {displayRun ? <StatusBadge status={displayRun.status} /> : null}
          {view === 'allure-report' ? (
            <>
              <Button type="primary" icon={<Save size={15} />} onClick={saveLocalReport} loading={savingReport} disabled={!activeRun}>
                保存本地报告
              </Button>
            </>
          ) : null}
          <div className="time-decay-run-range">
            <span>查询日期</span>
            <RangePicker
              value={runDateRange}
              format="YYYY-MM-DD"
              allowClear={false}
              disabled={running}
              onChange={(value) => {
                setRunDateRange(value?.[0] && value?.[1] ? [value[0], value[1]] : null);
              }}
              placeholder={['开始日期', '结束日期']}
            />
          </div>
          {view === 'overview' ? (
            <div className="time-decay-overview-source">
              <span>Source</span>
              <Select
                value={overviewSource}
                options={OVERVIEW_SOURCE_OPTIONS}
                disabled={running}
                onChange={setOverviewSource}
                popupMatchSelectWidth={false}
              />
            </div>
          ) : null}
          {view === 'overview' ? (
            <div className="time-decay-target-limit">
              <span>取值数量</span>
              <Select
                value={targetLimitMode}
                options={TARGET_LIMIT_OPTIONS}
                disabled={running}
                onChange={setTargetLimitMode}
                popupMatchSelectWidth={false}
              />
              {targetLimitMode === 'custom' ? (
                <InputNumber
                  min={1}
                  max={100}
                  precision={0}
                  value={customTargetLimit}
                  disabled={running}
                  onChange={(value) => setCustomTargetLimit(value)}
                  placeholder="1-100"
                />
              ) : null}
            </div>
          ) : null}
          {view === 'overview' ? (
            <div className="time-decay-target-offset">
              <span>跳过前</span>
              <InputNumber
                min={0}
                max={1000}
                precision={0}
                value={targetOffset}
                disabled={running}
                onChange={(value) => setTargetOffset(value)}
                placeholder="0"
              />
            </div>
          ) : null}
          {view === 'overview' ? (
            <div className="time-decay-manual-login">
              <span>手动 Login</span>
              <Input
                allowClear
                disabled={running}
                value={manualLoginInput}
                onChange={(event) => setManualLoginInput(event.target.value)}
                placeholder="输入 login，多个用逗号/空格分隔"
              />
            </div>
          ) : null}
          {view === 'overview' ? (
            <Button icon={<RotateCcw size={15} />} onClick={clearResult} disabled={loading || running || !hasClearableResult}>
              清空结果
            </Button>
          ) : null}
          <Tooltip title={!hasResolvedTargets ? sourceState.runDisabledReason : ''}>
            <Button
              type="primary"
              icon={<Play size={15} />}
              onClick={runMonitor}
              loading={running}
              disabled={!hasResolvedTargets}
            >
              立即运行
            </Button>
          </Tooltip>
        </div>
      </section>

      {view === 'overview' ? (
        <div className="basic-kpi-grid">
          <Kpi label="Run 状态" value={testReport ? <StatusBadge status={testReport.runStatus} /> : '-'} />
          <Kpi label="账号数" value={resolvedTargetCount || '-'} />
          <Kpi label="最大偏差" value={formatNumber(testReport?.maxAbsDiff)} />
          <Kpi label="缺失点" value={reportMissingPoints} />
          <Kpi label="阈值" value={threshold} />
        </div>
      ) : null}

      {activeRun ? (
        <div className="basic-run-context">
          <span>
            当前 Run
            <strong>{activeRun.id}</strong>
          </span>
          <span>
            执行时间
            <strong>{runExecutionRange(activeRun)}</strong>
          </span>
          <span>
            查询范围
            <strong>{activeRun ? runQueryDateRange(activeRun) || selectedRunDateRangeText : selectedRunDateRangeText}</strong>
          </span>
        </div>
      ) : null}

      {sourceState.visible ? (
        <Alert
          className="basic-source-warning"
          type={sourceState.alertType}
          showIcon
          message={sourceState.title}
          description={
            <div className="source-warning-body">
              <span>{sourceState.description}</span>
              {sourceWarning ? <code>{sourceWarning}</code> : null}
            </div>
          }
          action={
            <Button size="small" icon={<RefreshCw size={13} />} onClick={() => load(undefined, { resolveTargets: true })} loading={loading}>
              重新拉取
            </Button>
          }
        />
      ) : null}

      {targetsResolved && !hasResolvedTargets && !hasDisplayData ? (
        <Card className="basic-unavailable-card">
          <div className="basic-unavailable-head">
            <div className="basic-unavailable-icon">
              <KeyRound size={19} />
            </div>
            <div>
              <h2>未获取到真实 Login</h2>
              <span>{sourceState.emptyDescription}</span>
            </div>
          </div>
          <div className="source-diagnostics">
            <Info label="账号来源" value="Safurisk Overview export" />
            <Info label="选择规则" value="netLots 降序前 30" />
            <Info label="去重规则" value="login 唯一" />
            <Info label="当前账号数" value={resolvedTargetCount} />
          </div>
        </Card>
      ) : (
        <>
          {view !== 'login-report' && view !== 'allure-report' ? (
            <Card className="basic-control-card">
              <div className="basic-controls basic-controls-single">
                <label>
                  <span>对比记录</span>
                  <Select
                    showSearch
                    value={activeComparisonValue}
                    onChange={(value) => {
                      setSelectedTargetId(value);
                      setSelectedRunId(selectRunIdForTarget(runs, value, selectedRunId));
                    }}
                    optionFilterProp="searchText"
                    options={comparisonOptions}
                    placeholder="选择 login / symbol / 查询日期"
                  />
                </label>
              </div>
            </Card>
          ) : null}

          {view === 'overview' ? (
            <>
              <Card className="basic-chart-card">
                <div className="basic-card-head">
                  <div>
                    <h2>曲线对比</h2>
                    <span>{activeTargetId ? targetLabel(activeTargetId, filteredMonitorTargets, activeRun) : '请选择 login'}</span>
                  </div>
                  <div className="basic-mini-pills">
                    <span>
                      <Clock3 size={13} />
                      {windowText(compareWindow)}
                    </span>
                    <span>
                      <Gauge size={13} />
                      {`< ${threshold}`}
                    </span>
                  </div>
                </div>

                <div className="basic-chart-layout">
                  <div className="basic-chart-main">
                    {detailLoading ? (
                      <div className="basic-loading basic-loading-card">
                        <Spin />
                      </div>
                    ) : chartPoints.length ? (
                      <DiffChart
                        points={chartPoints}
                        threshold={threshold}
                        minTime={compareWindow.min}
                        maxTime={compareWindow.max}
                        maxTimeExclusive={compareWindow.maxExclusive}
                        login={conditions.login}
                        symbol={conditions.symbol}
                      />
                    ) : (
                      <div className="empty-state basic-empty-state">
                        <div>
                          <strong>{activeTargetId ? targetLabel(activeTargetId, filteredMonitorTargets, activeRun) : '暂无曲线数据'}</strong>
                          <span>{String(activeTargetSummary?.error_message || '当前 run 没有可展示的 Time Decay 明细。')}</span>
                        </div>
                      </div>
                    )}
                  </div>

                  <aside className="basic-context-panel">
                    <div className="basic-context-title">
                      <Target size={15} />
                      当前条件
                    </div>
                    <Info label="Login" value={conditions.login} />
                    <Info label="Symbol" value={conditions.symbol} />
                    <Info label="Position" value={conditions.position} />
                    <Info label="Safurisk MT" value={conditions.safuriskMt} />
                    <Info label="RiskHub Server" value={conditions.riskhubServerId} />
                    <Info label="日期范围" value={conditions.dateRange} />
                    <Info label="点位数" value={stats.points} />
                    <Info label="当前账号状态" value={activeTargetSummary?.status ? <StatusBadge status={String(activeTargetSummary.status)} /> : '-'} />
                    <Info label="当前账号最大偏差" value={formatNumber(numberOrNull(activeTargetSummary?.max_abs_diff))} />
                    <Info label="最大偏差X轴时间" value={activeLoginReportRow?.worstTime || '-'} />
                  </aside>
                </div>
              </Card>

              <Card className="basic-module-link-card">
                <div className="basic-card-head">
                  <div>
                    <h2>Time Decay 数据视图</h2>
                    <span>长表已经拆到独立页面，当前页面只保留核心曲线</span>
                  </div>
                </div>
                <div className="basic-module-links">
                  <Link to={`${modeBasePath}/login-report`}>
                    <strong>{positionCopy.label} Login time decay对比报表</strong>
                    <span>只查看 {positionCopy.label} 状态下的批量结果、最大偏差、P95 和结论</span>
                  </Link>
                  <Link to={`${modeBasePath}/allure-report`}>
                    <strong>{positionCopy.label} Time Decay 测试报告</strong>
                    <span>查看 {positionCopy.label} 状态下的结果分布、用例列表和失败明细</span>
                  </Link>
                  <Link to={`${modeBasePath}/xy-detail`}>
                    <strong>{positionCopy.label} X-Y 对比明细</strong>
                    <span>查看当前 {positionCopy.label} 选中 login 的每个 time 点位、两套系统 y 值和 abs diff</span>
                  </Link>
                </div>
              </Card>
            </>
          ) : null}

          {view === 'login-report' ? (
            <Card className="data-card basic-report-card">
              <div className="data-card-header basic-table-header basic-report-header">
                <div>
	                  <h3>{positionCopy.label} Login time decay对比报表</h3>
                  <span>{activeRun ? `${uniqueLoginCount(loginReportRows)} 个 login · ${loginReportRows.length} 条 ${positionCopy.label} 记录` : '暂无批量结果'}</span>
                </div>
                <Button icon={<Download size={14} />} onClick={exportTestReport} disabled={!testReport} loading={exporting}>
                  导出 Excel
                </Button>
              </div>
              <div className="basic-report-summary">
                <ReportMetric label="批量结论" value={testReport?.verdict ?? '-'} tone={testReport?.tone ?? 'info'} wide />
                <ReportMetric label="失败记录" value={reportStatusCounts.FAIL} tone={reportStatusCounts.FAIL > 0 ? 'fail' : 'pass'} />
                <ReportMetric label="错误记录" value={reportStatusCounts.ERROR} tone={reportStatusCounts.ERROR > 0 ? 'fail' : 'pass'} />
                <ReportMetric label="告警记录" value={reportStatusCounts.WARN} tone={reportStatusCounts.WARN > 0 ? 'warn' : 'pass'} />
              </div>
              <div className="table-wrap trade-records-table time-decay-report-table">
                <Table
                  size="middle"
                  rowKey="key"
                  loading={detailLoading}
                  dataSource={loginReportRows}
                  tableLayout="fixed"
                  scroll={{ x: 1450 }}
                  pagination={tablePagination(loginReportRows.length, 12)}
                  expandable={{
                    expandedRowRender: (record: LoginReportRow) => <ReportExpand row={record} />,
                    rowExpandable: (record: LoginReportRow) => Boolean(record.errorMessage || record.worstAbsDiff !== null),
                  }}
                  columns={[
                    {
                      title: 'Login',
                      dataIndex: 'login',
                      width: 150,
                      ellipsis: true,
                      render: (_value: string, row: LoginReportRow) => (
                        <div className="report-login-cell">
                          <strong>{row.login}</strong>
                          <span>{row.symbol} · {row.position} · netLots {formatNumber(row.netLots)}</span>
                        </div>
                      ),
                    },
	                    { title: '状态', dataIndex: 'status', width: 82, render: (value: string) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                    { title: 'Position', dataIndex: 'position', width: 92, sorter: textSorter('position') },
                    {
                      title: 'URL',
                      dataIndex: 'safuriskUrl',
                      width: 82,
                      render: (_value: string, row: LoginReportRow) => <ReportUrlLinks row={row} />,
                    },
                    {
                      title: '最大偏差 / X轴时间',
                      dataIndex: 'maxAbsDiff',
                      width: 118,
                      align: 'right' as const,
                      sorter: numberSorter('maxAbsDiff'),
                      render: (_value: number | null, row: LoginReportRow) => <MaxDiffCell row={row} />,
                    },
                    { title: systemValueColumnTitle('Safu'), dataIndex: 'worstSafurisk', width: 88, align: 'right' as const, render: number4Cell },
                    { title: systemValueColumnTitle('RiskHub'), dataIndex: 'worstRiskhub', width: 94, align: 'right' as const, render: number4Cell },
	                    { title: 'P95偏差', dataIndex: 'p95AbsDiff', width: 78, align: 'right' as const, sorter: numberSorter('p95AbsDiff'), render: number2Cell },
                    { title: '平均偏差', dataIndex: 'avgAbsDiff', width: 78, align: 'right' as const, render: number2Cell },
                    { title: '缺失点', dataIndex: 'missingPoints', width: 68, align: 'right' as const, sorter: numberSorter('missingPoints') },
                    { title: '覆盖时间', dataIndex: 'coverage', width: 104, ellipsis: true },
                    { title: '系统', dataIndex: 'targetId', width: 96, ellipsis: true, render: (_value: string, row: LoginReportRow) => `Safu ${row.safuriskMt} / RH ${row.riskhubServerId}` },
                    { title: '结论', dataIndex: 'conclusion', width: 150, ellipsis: true },
                    { title: '提示', dataIndex: 'notice', width: 120, ellipsis: true, render: (value: string) => value || '-' },
                  ]}
                />
              </div>
            </Card>
          ) : null}

          {view === 'allure-report' ? (
            <AllureStyleReport
              activeRun={activeRun}
              testReport={testReport}
              rows={loginReportRows}
              counts={reportStatusCounts}
              threshold={threshold}
              missingPoints={reportMissingPoints}
              highlights={readableReportHighlights}
              detailLoading={detailLoading}
            />
          ) : null}

          {view === 'xy-detail' ? (
            <Card className="data-card basic-table-card">
              <div className="data-card-header basic-table-header">
                <div className="basic-context-title">
                  <Table2 size={15} />
                  X-Y 对比明细
                </div>
                <div className="basic-table-header-actions">
                  <span>{activeTargetId ? targetLabel(activeTargetId, filteredMonitorTargets, activeRun) : '请选择 login'}</span>
                  <Button
                    icon={<Download size={14} />}
                    onClick={exportAllXYDetails}
                    disabled={!activeRun || !allXYPointRows.length}
                    loading={exporting || detailLoading}
                  >
                    导出全部 Excel
                  </Button>
                </div>
              </div>
              <div className="basic-detail-condition-grid">
                <Info label="Login" value={conditions.login} />
                <Info label="Symbol" value={conditions.symbol} />
                <Info label="Position" value={conditions.position} />
                <Info label="Safurisk MT" value={conditions.safuriskMt} />
                <Info label="RiskHub Server" value={conditions.riskhubServerId} />
                <Info label="日期范围" value={conditions.dateRange} />
                <Info label="点位数" value={stats.points} />
                <Info label="最大偏差" value={formatNumber(numberOrNull(activeTargetSummary?.max_abs_diff))} />
              </div>
              <div className="table-wrap">
                <Table
                  rowKey="key"
                  loading={detailLoading}
                  dataSource={pointRows}
                  pagination={tablePagination(pointRows.length, 16)}
                  columns={[
                    { title: 'X(time)', dataIndex: 'x' },
                    { title: 'Safurisk Y', dataIndex: 'safurisk_y', align: 'right' as const, render: number4Cell },
                    { title: 'RiskHub Y', dataIndex: 'riskhub_y', align: 'right' as const, render: number4Cell },
                    { title: 'Diff', dataIndex: 'diff', align: 'right' as const, render: number4Cell },
                    { title: 'Abs Diff', dataIndex: 'abs_diff', align: 'right' as const, render: number4Cell },
                    { title: '状态', dataIndex: 'status', render: (value) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
                    { title: 'Flags', dataIndex: 'flags', render: flagText },
                  ]}
                />
              </div>
            </Card>
          ) : null}
        </>
      )}

      {activeTargetId && latestRun && activeRun && latestRun.id !== activeRun.id ? (
        <div className="basic-footnote">当前展示历史 run，最新 run 是 {runLabel(latestRun)}。</div>
      ) : null}
    </Space>
  );
}

function timeDecayViewCopy(view: TimeDecayView, positionLabel: string) {
  if (view === 'login-report') {
    return {
      title: `${positionLabel} Login time decay对比报表`,
      subtitle: `按真实 login 聚合查看 ${positionLabel} Time Decay 对比结果`,
    };
  }
  if (view === 'xy-detail') {
    return {
      title: `${positionLabel} X-Y 对比明细`,
      subtitle: `查看当前 login 在 ${positionLabel} 状态下每个 x 时间点上的 Safurisk / RiskHub y 值差异`,
    };
  }
  if (view === 'allure-report') {
    return {
      title: `${positionLabel} Time Decay 测试报告`,
      subtitle: `最近一次 ${positionLabel} 批量对比结果`,
    };
  }
  return {
    title: `${positionLabel} Time Decay走势一致性监控`,
    subtitle: `Safurisk 与 RiskHub ${positionLabel} 曲线对比`,
  };
}

function timeDecayPositionCopy(positionMode: TimeDecayPositionMode) {
  if (positionMode === 'open') {
    return { label: 'Open', orderType: '1', action: '1' };
  }
  if (positionMode === 'close&open') {
    return { label: 'Close&Open', orderType: '0', action: '0,1' };
  }
  return { label: 'Close', orderType: '2', action: '0' };
}

function timeDecayModeBasePath(positionMode: TimeDecayPositionMode) {
  if (positionMode === 'open') return '/time-decay/open';
  if (positionMode === 'close&open') return '/time-decay/close-open';
  return '/time-decay/close';
}

function filterMonitorTargetsByPosition(monitorTargets: MonitorTargets | null, positionMode: TimeDecayPositionMode): MonitorTargets | null {
  if (!monitorTargets) return null;
  const targets = (monitorTargets.targets || []).filter((target) => targetPosition(target) === positionMode);
  return {
    ...monitorTargets,
    stats: {
      ...(monitorTargets.stats || {}),
      total: targets.length,
      position_mode: positionMode,
    },
    targets,
  };
}

function runMatchesPositionMode(run: MonitorRun, positionMode: TimeDecayPositionMode) {
  const explicitMode = runExplicitPositionMode(run);
  if (explicitMode) return explicitMode === positionMode;
  const summary = asRecord(run.summary);
  const targets = arrayFrom(summary.targets);
  return targets.some((target) => targetPosition(target) === positionMode);
}

function compareRunsForPosition(left: MonitorRun, right: MonitorRun, positionMode: TimeDecayPositionMode) {
  const leftExact = runExplicitPositionMode(left) === positionMode ? 1 : 0;
  const rightExact = runExplicitPositionMode(right) === positionMode ? 1 : 0;
  if (leftExact !== rightExact) return rightExact - leftExact;
  const leftTime = Date.parse(left.started_at || '');
  const rightTime = Date.parse(right.started_at || '');
  return (Number.isFinite(rightTime) ? rightTime : 0) - (Number.isFinite(leftTime) ? leftTime : 0);
}

function runExplicitPositionMode(run: MonitorRun) {
  const summary = asRecord(run.summary);
  const targetResolution = asRecord(summary.target_resolution);
  return optionalText(targetResolution.position_mode);
}

function targetPosition(target: Record<string, unknown>) {
  const conditions = asRecord(target.search_conditions);
  const dimensions = asRecord(target.dimensions);
  return firstText(conditions.position, target.position, dimensions.position);
}

function Kpi({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="basic-kpi">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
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

function MaxDiffCell({ row }: { row: LoginReportRow }) {
  return (
    <div className="report-login-cell report-max-diff-cell">
      <strong>{number2Cell(row.maxAbsDiff)}</strong>
      <span>X轴 {row.worstTime || '-'}</span>
    </div>
  );
}

function tablePagination(total: number, pageSize: number) {
  return {
    total,
    pageSize,
    hideOnSinglePage: false,
    showSizeChanger: false,
    showTotal: (value: number) => `共 ${value} 条`,
  };
}

function ReportMetric({
  label,
  value,
  tone = 'info',
  wide = false,
}: {
  label: string;
  value: ReactNode;
  tone?: 'pass' | 'warn' | 'fail' | 'info';
  wide?: boolean;
}) {
  return (
    <div className={`basic-report-metric basic-report-metric-${tone}${wide ? ' basic-report-metric-wide' : ''}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function AllureStyleReport({
  activeRun,
  testReport,
  rows,
  counts,
  threshold,
  missingPoints,
  highlights,
  detailLoading,
}: {
  activeRun: MonitorRun | null;
  testReport: TestReport | null;
  rows: LoginReportRow[];
  counts: ReturnType<typeof statusCounts>;
  threshold: number;
  missingPoints: number;
  highlights: string[];
  detailLoading: boolean;
}) {
  const total = rows.length;
  const passed = counts.PASS;
  const passRateTotal = passRateEligibleTotal(counts);
  const passRate = passRateTotal ? Math.round((passed / passRateTotal) * 100) : 0;
  const maxAbsDiff = maxNumber(
    rows
      .map((row) => row.maxAbsDiff)
      .filter((value): value is number => value !== null && value !== undefined),
  );
  const skipped = rows.filter((row) => row.skipTimeDecay).length;
  const symbolUnavailable = rows.filter((row) => row.symbolUnavailable).length;
  const failedRows = topFailRows(rows).slice(0, 8);
  const caseRows = [...rows].sort(compareReportCaseRows);
  const position = caseRows[0]?.position || testReport?.position || '';
  const loginSymbolMeta = useMemo(() => buildLoginSymbolMeta(caseRows), [caseRows]);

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
            <p>{testReport?.verdict ?? '等待 Time Decay 批量对比结果'}</p>
          </div>
          <div className={`allure-verdict allure-verdict-${testReport?.tone ?? 'info'}`}>
            <span>{testReport?.tone === 'fail' ? 'FAILED' : testReport?.tone === 'warn' ? 'ATTENTION' : testReport?.tone === 'pass' ? 'PASSED' : 'PENDING'}</span>
            <strong>{passRate}%</strong>
            <small>Pass Rate，不含 ERROR</small>
          </div>
        </div>

        <div className="allure-meta-grid">
          <Info label="数据来源" value={testReport?.source ?? 'Safurisk Watch List Top 30'} />
          <Info label="X 轴窗口" value={testReport?.window ?? '-'} />
          <Info label="Position" value={testReport?.position ?? 'close'} />
          <Info label="阈值" value={`abs diff < ${threshold}`} />
        </div>
      </Card>

      <div className="allure-summary-grid">
        <AllureMetric label="Test Cases" value={total} caption={`${uniqueLoginCount(rows)} 个 login`} />
        <AllureMetric label="Passed" value={counts.PASS} caption="阈值内或特殊通过" tone="passed" />
        <AllureMetric label="Failed" value={counts.FAIL} caption="X轴时间超阈值" tone="failed" />
        <AllureMetric label="Broken" value={counts.ERROR} caption="执行错误" tone="broken" />
        <AllureMetric label="Warnings" value={counts.WARN} caption="缺失点或数量差异" tone="warning" />
        <AllureMetric label="Max Abs Diff" value={number2Cell(maxAbsDiff)} caption={`阈值 ${threshold}`} />
      </div>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Overview</h3>
            <span>本次执行的整体分布、异常点和特殊通过原因</span>
          </div>
          {testReport ? <StatusBadge status={testReport.runStatus} /> : null}
        </div>
        <div className="allure-overview-grid">
          <div className="allure-status-block">
            <div className="allure-status-bar" aria-label="status distribution">
              <AllureStatusSegment status="passed" count={counts.PASS} total={total} />
              <AllureStatusSegment status="failed" count={counts.FAIL} total={total} />
              <AllureStatusSegment status="broken" count={counts.ERROR} total={total} />
              <AllureStatusSegment status="warning" count={counts.WARN} total={total} />
              <AllureStatusSegment status="unknown" count={counts.UNKNOWN} total={total} />
            </div>
            <div className="allure-status-legend">
              <AllureLegend status="passed" label="PASS" value={counts.PASS} />
              <AllureLegend status="failed" label="FAIL" value={counts.FAIL} />
              <AllureLegend status="broken" label="ERROR" value={counts.ERROR} />
              <AllureLegend status="warning" label="WARN" value={counts.WARN} />
              <AllureLegend status="unknown" label="UNKNOWN" value={counts.UNKNOWN} />
            </div>
          </div>
          <div className="allure-facts">
            <Info label="缺失点" value={missingPoints} />
            <Info label="无交易 symbol" value={skipped} />
            <Info label="Symbol 不存在" value={symbolUnavailable} />
          </div>
        </div>
        <div className="allure-highlights">
          {highlights.map((item) => (
            <div key={item}>{item}</div>
          ))}
        </div>
      </Card>

      <Card className="allure-panel">
        <div className="allure-panel-head">
          <div>
            <h3>Test Cases</h3>
            <span>每一行代表一个真实 login 下的一个 symbol 对比结果，多 symbol login 会展示序号标志</span>
          </div>
        </div>
        {failedRows.length ? (
          <div className="allure-failure-list">
            {failedRows.map((row) => (
              <div key={`failure-${row.key}`} className={`allure-failure-item allure-failure-item-${statusClass(row.status)}`}>
                <div>
                  <strong>{row.login} / {row.symbol}</strong>
                  <span>{row.conclusion}</span>
                </div>
                <div>
                  <small>max</small>
                  <b>{number2Cell(row.maxAbsDiff)}</b>
                  <small>X轴 {row.worstTime || '-'}</small>
                </div>
              </div>
            ))}
          </div>
        ) : null}
              <div className="table-wrap trade-records-table time-decay-report-table">
          <Table
            size="middle"
            rowKey="key"
            loading={detailLoading}
            dataSource={caseRows}
            tableLayout="fixed"
            scroll={{ x: 1450 }}
            pagination={tablePagination(caseRows.length, 12)}
            expandable={{
              expandedRowRender: (record: LoginReportRow) => <ReportExpand row={record} />,
              rowExpandable: (record: LoginReportRow) => Boolean(record.errorMessage || record.notice || record.worstAbsDiff !== null),
            }}
            columns={[
              { title: '测试结果', dataIndex: 'status', width: 92, render: (value: string) => <StatusBadge status={String(value || 'UNKNOWN')} /> },
              {
                title: 'Login / Symbol',
                dataIndex: 'login',
                width: 150,
                ellipsis: true,
                render: (_value: string, row: LoginReportRow) => (
                  <div className="report-login-cell">
                    <strong>{row.login}</strong>
                    <span>{row.symbol} · {row.position}</span>
                  </div>
                ),
              },
              { title: 'Position', dataIndex: 'position', width: 92, sorter: textSorter('position') },
              {
                title: 'Symbol 标志',
                dataIndex: 'symbol',
                width: 108,
                render: (_value: string, row: LoginReportRow) => <SymbolCaseFlag row={row} meta={loginSymbolMeta.get(row.key)} />,
              },
              {
                title: '最大偏差 / X轴时间',
                dataIndex: 'maxAbsDiff',
                width: 118,
                align: 'right' as const,
                sorter: numberSorter('maxAbsDiff'),
                render: (_value: number | null, row: LoginReportRow) => <MaxDiffCell row={row} />,
              },
              { title: systemValueColumnTitle('Safu'), dataIndex: 'worstSafurisk', width: 88, align: 'right' as const, render: number4Cell },
              { title: systemValueColumnTitle('RiskHub'), dataIndex: 'worstRiskhub', width: 94, align: 'right' as const, render: number4Cell },
              { title: 'P95偏差', dataIndex: 'p95AbsDiff', width: 78, align: 'right' as const, sorter: numberSorter('p95AbsDiff'), render: number2Cell },
              { title: '缺失点', dataIndex: 'missingPoints', width: 68, align: 'right' as const, sorter: numberSorter('missingPoints') },
              { title: '覆盖时间', dataIndex: 'coverage', width: 104, ellipsis: true },
              { title: 'URL', dataIndex: 'safuriskUrl', width: 82, render: (_value: string, row: LoginReportRow) => <ReportUrlLinks row={row} /> },
              { title: '结论', dataIndex: 'conclusion', width: 150, ellipsis: true },
              { title: '提示', dataIndex: 'notice', width: 120, ellipsis: true, render: (value: string) => value || '-' },
            ]}
          />
        </div>
      </Card>
    </div>
  );
}

function AllureMetric({
  label,
  value,
  caption,
  tone = 'neutral',
}: {
  label: string;
  value: ReactNode;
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

function AllureStatusSegment({ status, count, total }: { status: string; count: number; total: number }) {
  if (!count) return null;
  const width = total ? Math.max(5, (count / total) * 100) : 0;
  return <span className={`allure-status-segment allure-status-${status}`} style={{ width: `${width}%` }} />;
}

function AllureLegend({ status, label, value }: { status: string; label: string; value: number }) {
  return (
    <span>
      <i className={`allure-dot allure-status-${status}`} />
      {label}
      <b>{value}</b>
    </span>
  );
}

function ReportExpand({ row }: { row: LoginReportRow }) {
  return (
    <div className="basic-report-expand">
      <Info label="Safu URL" value={<ExternalReportLink href={row.safuriskUrl}>Safu Time Decay</ExternalReportLink>} />
      <Info label="RiskHub URL" value={<ExternalReportLink href={row.riskhubUrl}>RiskHub Time Decay</ExternalReportLink>} />
      <Info label="查询日期" value={row.dateRange} />
      <Info label="Position" value={row.position} />
      <Info label="Safu close数量" value={integerCell(row.safuriskSymbolCloseCount)} />
      <Info label="点位数" value={row.points} />
      <Info label="最差时间点" value={row.worstTime} />
      <Info label="Safu最大偏差点Y值" value={number4Cell(row.worstSafurisk)} />
      <Info label="RiskHub最大偏差点Y值" value={number4Cell(row.worstRiskhub)} />
      <Info label="超阈值X轴时间" value={<OverThresholdDetails details={row.overThresholdDetails} />} />
      <Info label="最差 Abs Diff" value={number4Cell(row.worstAbsDiff)} />
      <Info label="提示" value={row.notice || '-'} />
      <Info label="错误信息" value={row.errorMessage || '-'} />
    </div>
  );
}

function OverThresholdDetails({ details }: { details: string[] }) {
  if (!details.length) return <span>-</span>;
  return (
    <div className="threshold-detail-list">
      {details.map((item) => (
        <span key={item}>{item}</span>
      ))}
    </div>
  );
}

function ReportUrlLinks({ row }: { row: LoginReportRow }) {
  return (
    <div className="report-url-cell">
      <ExternalReportLink href={row.safuriskUrl}>Safu</ExternalReportLink>
      <ExternalReportLink href={row.riskhubUrl}>RiskHub</ExternalReportLink>
    </div>
  );
}

function systemValueLabel(system: string, position: unknown) {
  return `${system} Y值`;
}

function systemValueColumnTitle(system: string) {
  return (
    <Tooltip title={`当前行最大偏差对应 X轴时间点的 ${system} Y值`}>
      <span>{systemValueLabel(system, '')}</span>
    </Tooltip>
  );
}

function SymbolCaseFlag({ row, meta }: { row: LoginReportRow; meta?: LoginSymbolMeta }) {
  const count = meta?.count ?? 1;
  const index = meta?.index ?? 1;
  const isMultiSymbol = count > 1;
  const label = isMultiSymbol ? `多 symbol ${index}/${count}` : '单 symbol';
  const tooltip = isMultiSymbol
    ? `login=${row.login} 本次包含 ${count} 条 symbol 记录，当前为 ${row.symbol}`
    : `login=${row.login} 本次只有 ${row.symbol} 一条 symbol 记录`;

  return (
    <Tooltip title={tooltip}>
      <span className={`symbol-case-flag ${isMultiSymbol ? 'symbol-case-flag-multi' : 'symbol-case-flag-single'}`}>
        {label}
      </span>
    </Tooltip>
  );
}

function ExternalReportLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer">
      <ExternalLink size={12} />
      <span>{children}</span>
    </a>
  );
}

function targetSourceState(warning: string, targetCount: number): SourceState {
  if (targetCount > 0 && !warning) {
    return {
      visible: false,
      alertType: 'success',
      title: '',
      description: '',
      emptyDescription: '',
      runDisabledReason: '',
    };
  }

  const normalized = warning.toLowerCase();
  const isAuthExpired =
    normalized.includes('authentication token has expired') ||
    normalized.includes('token has expired') ||
    normalized.includes('code=10002');
  const isInvalidLogin = normalized.includes('invalid login') || normalized.includes('code=10006');

  if (isAuthExpired || isInvalidLogin) {
    return {
      visible: true,
      alertType: 'error',
      title: 'Safurisk 登录态不可用',
      description: '当前无法从 Overview 拉取真实 login，Time Decay 对比不会使用模拟账号。',
      emptyDescription: '等待 Safurisk 有效登录态后，系统会重新按 netLots 降序获取前 30 个真实 login。',
      runDisabledReason: 'Safurisk 登录态不可用，无法获取真实 login。',
    };
  }

  if (warning) {
    return {
      visible: true,
      alertType: 'warning',
      title: '目标来源暂不可用',
      description: '当前没有解析到可用于 Time Decay 的真实 login。',
      emptyDescription: '目标来源恢复后会展示 Overview 中 netLots 最大的前 30 个 login。',
      runDisabledReason: '当前没有可运行的真实 login。',
    };
  }

  return {
    visible: targetCount === 0,
    alertType: 'info',
    title: '暂无可用账号',
    description: '当前目标来源没有返回 login。',
    emptyDescription: '暂无 Safurisk Overview 账号数据。',
    runDisabledReason: '当前没有可运行的真实 login。',
  };
}

function idleTargetSourceState(): SourceState {
  return {
    visible: false,
    alertType: 'info',
    title: '',
    description: '',
    emptyDescription: '',
    runDisabledReason: '',
  };
}

function buildComparisonOptions(
  monitorTargets: MonitorTargets | null,
  run: MonitorRun | null,
  threshold: number,
  positionMode: TimeDecayPositionMode,
): ComparisonOption[] {
  const runTargets = arrayFrom((run?.summary as Record<string, unknown> | undefined)?.targets);
  const targetById = new Map((monitorTargets?.targets || []).map((target) => [String(target.target_id || ''), target]));
  const resolvedTargets = (runTargets.length ? runTargets : monitorTargets?.targets || []).filter(
    (target) => targetPosition(target) === positionMode,
  );

  return resolvedTargets.flatMap((target) => {
    const targetId = String(target.target_id || '');
    if (!targetId) return [];

    const liveTarget = targetById.get(targetId) || {};
    const info = targetOptionInfo(liveTarget, target);
    const notice = targetNotice(liveTarget, target);
    const status = correctedTargetStatus(
      firstText(target.status, liveTarget.status, 'UNKNOWN'),
      numberOrNull(target.max_abs_diff ?? liveTarget.max_abs_diff),
      threshold,
      firstText(target.error_message, liveTarget.error_message, ''),
      notice,
    );
    const loginKey = info.login.trim();
    if (!loginKey || loginKey === '-') return [];
    const searchText = `${status} ${info.login} ${info.symbol} ${info.position} ${info.startDate} ${info.endDate}`;
    return [
      {
        value: targetId,
        label: comparisonLabel(info, status),
        searchText,
        targetId,
      },
    ];
  });
}

function comparisonLabel(info: { login: string; symbol: string; position: string; startDate: string; endDate: string }, status: string) {
  return (
    <span className="comparison-option-label">
      <span className={`comparison-option-status comparison-option-status-${status.toLowerCase()}`}>
        {status}
      </span>
      <span>{`${info.login} · ${info.symbol} · ${info.position} · ${info.startDate} ~ ${info.endDate}`}</span>
    </span>
  );
}

function targetOptionInfo(target: Record<string, unknown>, summary: Record<string, unknown>) {
  const targetConditions = asRecord(target.search_conditions);
  const summaryConditions = asRecord(summary.search_conditions);
  const targetDimensions = asRecord(target.dimensions);
  const summaryDimensions = asRecord(summary.dimensions);

  return {
    login: firstText(targetConditions.login, summaryConditions.login, target.login, summary.login, targetDimensions.login, summaryDimensions.login),
    symbol: displaySymbol(
      firstText(targetConditions.symbol, summaryConditions.symbol, target.symbol, summary.symbol, targetDimensions.symbol, summaryDimensions.symbol),
    ),
    position: firstText(
      targetConditions.position_label,
      summaryConditions.position_label,
      target.position_label,
      summary.position_label,
      targetDimensions.position_label,
      summaryDimensions.position_label,
      targetConditions.position,
      summaryConditions.position,
      target.position,
      summary.position,
      targetDimensions.position,
      summaryDimensions.position,
    ),
    startDate: firstText(
      targetConditions.start_date,
      summaryConditions.start_date,
      target.start_date,
      summary.start_date,
      targetDimensions.start_date,
      summaryDimensions.start_date,
    ),
    endDate: firstText(
      targetConditions.end_date,
      summaryConditions.end_date,
      target.end_date,
      summary.end_date,
      targetDimensions.end_date,
      summaryDimensions.end_date,
    ),
  };
}

function selectRunId(runs: MonitorRun[], preferredRunId?: string | null) {
  if (preferredRunId && runs.some((run) => run.id === preferredRunId)) return preferredRunId;
  return runs.find(hasComparableDetails)?.id ?? runs[0]?.id ?? null;
}

function selectRunIdForTarget(runs: MonitorRun[], targetId: string, preferredRunId?: string | null) {
  const preferredRun = preferredRunId ? runs.find((run) => run.id === preferredRunId) : null;
  if (preferredRun && runTargetSummary(preferredRun, targetId)) return preferredRun.id;

  return (
    runs.find((run) => runTargetSummary(run, targetId) && hasComparableDetails(run))?.id ??
    runs.find((run) => runTargetSummary(run, targetId))?.id ??
    runs.find(hasComparableDetails)?.id ??
    runs[0]?.id ??
    null
  );
}

function firstRunTargetId(run: MonitorRun | null) {
  const firstTarget = arrayFrom((run?.summary as Record<string, unknown> | undefined)?.targets)[0];
  return firstTarget?.target_id ? String(firstTarget.target_id) : null;
}

function upsertRun(runs: MonitorRun[], run: MonitorRun) {
  return [run, ...runs.filter((item) => item.id !== run.id)].sort((left, right) => {
    const leftTime = Date.parse(left.started_at || '');
    const rightTime = Date.parse(right.started_at || '');
    return (Number.isFinite(rightTime) ? rightTime : 0) - (Number.isFinite(leftTime) ? leftTime : 0);
  });
}

function hasComparableDetails(run: MonitorRun) {
  const detailsCount = Number((run.summary as Record<string, unknown>)?.details_count || 0);
  return run.max_abs_diff !== null || (run.status !== 'ERROR' && detailsCount > 1);
}

function runTargetSummary(run: MonitorRun | null, targetId: string | null) {
  if (!run || !targetId) return null;
  return arrayFrom((run.summary as Record<string, unknown>)?.targets).find(
    (target) => String(target.target_id) === String(targetId),
  ) || null;
}

function buildPointRows(points: ComparisonDetail[], threshold: number): PointRow[] {
  return points
    .map((point, index) => ({
      key: `${point.target_id}-${point.time_value ?? 'na'}-${index}`,
      target_id: point.target_id,
      time: point.time_value,
      x: point.time_value === null ? '-' : `${point.time_value}s`,
      safurisk_y: point.left_value,
      riskhub_y: point.right_value,
      diff: point.diff,
      abs_diff: point.abs_diff,
      status: correctedPointStatus(point.status, point.abs_diff, threshold),
      flags: normalizeFlags(point.flags),
    }))
    .sort((left, right) => Number(left.time || 0) - Number(right.time || 0));
}

function buildAllXYPointRows(
  details: ComparisonDetail[],
  reportRows: LoginReportRow[],
  window: TimeWindow,
  threshold: number,
): XYDetailExportRow[] {
  const reportRowByTarget = new Map(reportRows.map((row) => [row.targetId, row]));
  return details
    .filter((detail) => detail.time_value !== null && timeInWindow(detail.time_value, window))
    .map((detail, index) => {
      const reportRow = reportRowByTarget.get(detail.target_id);
      return {
        key: `${detail.target_id}-${detail.time_value ?? 'na'}-${index}`,
        target_id: detail.target_id,
        login: reportRow?.login || '-',
        symbol: reportRow?.symbol || '-',
        position: reportRow?.position || '-',
        safuriskMt: reportRow?.safuriskMt || '-',
        riskhubServerId: reportRow?.riskhubServerId || '-',
        dateRange: reportRow?.dateRange || '-',
        time: detail.time_value,
        x: detail.time_value === null ? '-' : `${detail.time_value}s`,
        safurisk_y: detail.left_value,
        riskhub_y: detail.right_value,
        diff: detail.diff,
        abs_diff: detail.abs_diff,
        status: correctedPointStatus(detail.status, detail.abs_diff, threshold),
        flags: normalizeFlags(detail.flags),
      };
    })
    .sort((left, right) => {
      const loginCompare = left.login.localeCompare(right.login);
      if (loginCompare !== 0) return loginCompare;
      const symbolCompare = left.symbol.localeCompare(right.symbol);
      if (symbolCompare !== 0) return symbolCompare;
      const positionCompare = left.position.localeCompare(right.position);
      if (positionCompare !== 0) return positionCompare;
      return Number(left.time || 0) - Number(right.time || 0);
    });
}

function chartPointStats(points: ComparisonDetail[]) {
  const absDiffs = points
    .map((point) => point.abs_diff)
    .filter((value): value is number => value !== null && value !== undefined);
  return {
    points: points.length,
    maxAbsDiff: absDiffs.length ? Math.max(...absDiffs) : null,
  };
}

function targetConditions(
  target: Record<string, unknown> | null,
  summary: Record<string, unknown> | null,
  window: TimeWindow,
  threshold: number,
) {
  const conditions = asRecord(target?.search_conditions);
  const summaryConditions = asRecord(summary?.search_conditions);
  const dimensions = asRecord(target?.dimensions);
  const summaryDimensions = asRecord(summary?.dimensions);
  const login = conditions.login ?? summaryConditions.login ?? target?.login ?? summary?.login ?? dimensions.login ?? summaryDimensions.login ?? '-';
  const symbol = conditions.symbol ?? summaryConditions.symbol ?? target?.symbol ?? summary?.symbol ?? dimensions.symbol ?? summaryDimensions.symbol ?? '-';
  const position =
    conditions.position_label ??
    summaryConditions.position_label ??
    target?.position_label ??
    summary?.position_label ??
    dimensions.position_label ??
    summaryDimensions.position_label ??
    conditions.position ??
    summaryConditions.position ??
    target?.position ??
    summary?.position ??
    dimensions.position ??
    summaryDimensions.position ??
    '-';
  const safuriskMt =
    conditions.safurisk_mt ?? summaryConditions.safurisk_mt ?? target?.safurisk_mt ?? summary?.safurisk_mt ?? dimensions.safurisk_mt ?? summaryDimensions.safurisk_mt ?? '-';
  const riskhubServerId =
    conditions.riskhub_server_id ??
    summaryConditions.riskhub_server_id ??
    target?.riskhub_server_id ??
    summary?.riskhub_server_id ??
    dimensions.riskhub_server_id ??
    summaryDimensions.riskhub_server_id ??
    '-';
  const startDate = conditions.start_date ?? summaryConditions.start_date ?? target?.start_date ?? summary?.start_date ?? dimensions.start_date ?? summaryDimensions.start_date ?? '-';
  const endDate = conditions.end_date ?? summaryConditions.end_date ?? target?.end_date ?? summary?.end_date ?? dimensions.end_date ?? summaryDimensions.end_date ?? '-';

  return {
    login: String(login || '-'),
    symbol: displaySymbol(symbol),
    position: String(position || '-'),
    safuriskMt: String(safuriskMt || '-'),
    riskhubServerId: String(riskhubServerId || '-'),
    dateRange: `${String(startDate || '-')} ~ ${String(endDate || '-')}`,
    window,
    threshold,
  };
}

function buildLoginReportRows(
  run: MonitorRun | null,
  details: ComparisonDetail[],
  monitorTargets: MonitorTargets | null,
  window: TimeWindow,
  threshold: number,
  positionMode: TimeDecayPositionMode,
): LoginReportRow[] {
  if (!run) return [];

  const detailsByTarget = new Map<string, ComparisonDetail[]>();
  for (const detail of details) {
    if (
      detail.time_value === null ||
      !timeInWindow(detail.time_value, window)
    ) {
      continue;
    }
    const bucket = detailsByTarget.get(detail.target_id) || [];
    bucket.push(detail);
    detailsByTarget.set(detail.target_id, bucket);
  }

  const targetById = new Map(
    (monitorTargets?.targets || []).map((target) => [String(target.target_id || ''), target]),
  );
  const summaries = arrayFrom((run.summary as Record<string, unknown>)?.targets);

  return summaries
    .flatMap((summary) => {
      const targetId = String(summary.target_id || '');
      if (!targetId) return [];

      const target = targetById.get(targetId) || {};
      const info = targetOptionInfo(target, summary);
      if (info.position !== positionMode) return [];
      const dimensions = { ...asRecord(target.dimensions), ...asRecord(summary.dimensions) };
      const conditions = { ...asRecord(target.search_conditions), ...asRecord(summary.search_conditions) };
      const login = firstText(conditions.login, summary.login, target.login, dimensions.login);
      if (!login || login === '-') return [];
      const notice = targetNotice(target, summary, dimensions);
      const noTradeSymbol = targetNoTradeSymbol(target, summary, dimensions);
      const symbolUnavailable = targetSymbolUnavailable(target, summary, dimensions) || isSymbolUnavailableNotice(notice);
      const comparisonSkipped = Boolean(notice) || noTradeSymbol || symbolUnavailable;

      const targetDetails = (detailsByTarget.get(targetId) || []).sort(
        (left, right) => Number(left.time_value || 0) - Number(right.time_value || 0),
      );
      const comparableDetails = targetDetails.filter((detail) => numberOrNull(detail.abs_diff) !== null);
      const absDiffs = comparableDetails
        .map((detail) => numberOrNull(detail.abs_diff))
        .filter((value): value is number => value !== null);
      const overThresholdDetails = comparableDetails
        .filter((detail) => {
          const value = numberOrNull(detail.abs_diff);
          return value !== null && value > threshold;
        })
        .map((detail) => {
          const time = detail.time_value === null || detail.time_value === undefined ? '-' : `${detail.time_value}s`;
          return `${time}(Safu ${number2Cell(numberOrNull(detail.left_value))} / RiskHub ${number2Cell(numberOrNull(detail.right_value))} / diff ${number2Cell(numberOrNull(detail.abs_diff))})`;
        });
      const overThresholdTimes = overThresholdDetails.join('、');
      const worstDetail = comparableDetails.reduce<ComparisonDetail | null>((current, detail) => {
        if (!current) return detail;
        return Number(detail.abs_diff || 0) > Number(current.abs_diff || 0) ? detail : current;
      }, null);
      const missingPoints = integerValue(summary.missing_points);
      const abnormalPoints = integerValue(summary.abnormal_points);
      const maxAbsDiff = numberOrNull(summary.max_abs_diff) ?? maxNumber(absDiffs);
      const status = correctedTargetStatus(
        String(summary.status || 'UNKNOWN'),
        maxAbsDiff,
        threshold,
        String(summary.error_message || ''),
        notice,
      );
      const overThresholdPoints = absDiffs.length
        ? absDiffs.filter((value) => value > threshold).length
        : abnormalPoints;
      const points = absDiffs.length || integerValue(summary.compared_points) || integerValue(summary.common_points);
      const sourceRank = numberOrNull(dimensions.source_rank ?? summary.source_rank ?? target.source_rank);
      const safuriskMt = firstText(conditions.safurisk_mt, summary.safurisk_mt, target.safurisk_mt, dimensions.safurisk_mt);
      const riskhubServerId = firstText(
        conditions.riskhub_server_id,
        summary.riskhub_server_id,
        target.riskhub_server_id,
        dimensions.riskhub_server_id,
      );
      const safuriskOrderType = firstText(
        conditions.safurisk_order_type,
        summary.safurisk_order_type,
        target.safurisk_order_type,
        dimensions.safurisk_order_type,
      );
      const riskhubAction = firstText(
        conditions.riskhub_action,
        summary.riskhub_action,
        target.riskhub_action,
        dimensions.riskhub_action,
      );
	      const symbol = noTradeSymbol
	        ? '-'
	        : displaySymbol(firstText(info.symbol, conditions.symbol, summary.symbol, target.symbol, dimensions.symbol));
	      const position = firstText(
	        conditions.position_label,
	        summary.position_label,
	        target.position_label,
	        dimensions.position_label,
	        conditions.position,
	        summary.position,
	        target.position,
	        dimensions.position,
	      );
	      const startDate = firstText(info.startDate, conditions.start_date, summary.start_date, target.start_date);
	      const endDate = firstText(info.endDate, conditions.end_date, summary.end_date, target.end_date);
	      const row: LoginReportRow = {
	        key: targetId,
	        targetId,
	        login,
	        symbol,
	        status,
	        position,
	        sourceRank,
	        netLots: numberOrNull(dimensions.net_lots ?? summary.net_lots ?? target.net_lots),
	        selectedSymbolCloseCount: numberOrNull(
	          summary.selected_symbol_close_count ??
	            conditions.selected_symbol_close_count ??
	            dimensions.selected_symbol_close_count ??
	            target.selected_symbol_close_count,
	        ),
	        selectedSymbolCount: numberOrNull(
	          summary.selected_symbol_count ??
	            conditions.selected_symbol_count ??
	            dimensions.selected_symbol_count ??
	            target.selected_symbol_count ??
	            summary.selected_symbol_close_count ??
	            conditions.selected_symbol_close_count ??
	            dimensions.selected_symbol_close_count ??
	            target.selected_symbol_close_count,
	        ),
	        safuriskSymbolCount: numberOrNull(
	          summary.safurisk_symbol_count ??
	            conditions.safurisk_symbol_count ??
	            dimensions.safurisk_symbol_count ??
	            target.safurisk_symbol_count ??
	            summary.selected_symbol_count ??
	            conditions.selected_symbol_count ??
	            dimensions.selected_symbol_count ??
	            target.selected_symbol_count ??
	            summary.selected_symbol_close_count ??
	            conditions.selected_symbol_close_count ??
	            dimensions.selected_symbol_close_count ??
	            target.selected_symbol_close_count,
	        ),
	        safuriskSymbolCloseCount: numberOrNull(
	          summary.safurisk_symbol_close_count ??
	            conditions.safurisk_symbol_close_count ??
	            dimensions.safurisk_symbol_close_count ??
	            target.safurisk_symbol_close_count ??
	            summary.selected_symbol_close_count ??
	            conditions.selected_symbol_close_count ??
	            dimensions.selected_symbol_close_count ??
	            target.selected_symbol_close_count,
	        ),
	        riskhubSymbolCount: numberOrNull(
	          summary.riskhub_symbol_count ??
	            conditions.riskhub_symbol_count ??
	            dimensions.riskhub_symbol_count ??
	            target.riskhub_symbol_count ??
	            summary.riskhub_source_count ??
	            target.riskhub_source_count,
	        ),
	        safuriskMt,
	        riskhubServerId,
	        safuriskOrderType,
	        riskhubAction,
	        dateRange: `${startDate} ~ ${endDate}`,
	        points,
	        commonPoints: numberOrNull(summary.common_points),
        abnormalPoints,
        overThresholdPoints,
        overThresholdTimes,
        overThresholdDetails,
        missingPoints,
        maxAbsDiff,
        avgAbsDiff: average(absDiffs),
        p95AbsDiff: percentile(absDiffs, 0.95),
        worstTime: worstDetail?.time_value === null || worstDetail?.time_value === undefined ? '-' : `${worstDetail.time_value}s`,
        worstSafurisk: numberOrNull(worstDetail?.left_value),
	        worstRiskhub: numberOrNull(worstDetail?.right_value),
	        worstAbsDiff: numberOrNull(worstDetail?.abs_diff),
	        coverage: comparisonSkipped ? '-' : `${windowText(window)} · ${points || 0}点`,
	        conclusion: notice || reportConclusion(status, overThresholdPoints, missingPoints, String(summary.error_message || '')),
	        notice,
	        skipTimeDecay: noTradeSymbol,
	        symbolUnavailable,
	        errorMessage: comparisonSkipped ? '' : String(summary.error_message || ''),
	        safuriskUrl: buildSafuriskTimeDecayUrl(login, safuriskMt),
	        riskhubUrl: buildRiskhubTimeDecayUrl({
	          login,
	          riskhubServerId,
	          symbol,
	          position,
	          action: riskhubAction,
	          startDate,
	          endDate,
	        }),
	      };
      return [row];
    })
    .sort((left, right) => {
      const statusDiff = reportStatusOrder(left.status) - reportStatusOrder(right.status);
      if (statusDiff !== 0) return statusDiff;
      const leftRank = left.sourceRank ?? Number.MAX_SAFE_INTEGER;
      const rightRank = right.sourceRank ?? Number.MAX_SAFE_INTEGER;
      if (leftRank !== rightRank) return leftRank - rightRank;
      const loginCompare = left.login.localeCompare(right.login);
      if (loginCompare !== 0) return loginCompare;
      return left.symbol.localeCompare(right.symbol) || left.position.localeCompare(right.position);
    });
}

function buildTestReport(
  run: MonitorRun | null,
  rows: LoginReportRow[],
  window: TimeWindow,
  threshold: number,
): TestReport | null {
  if (!run) return null;

  const firstRow = rows[0];
  const dateRange = firstRow?.dateRange ?? '-';
  const position = reportPositions(rows);
  const counts = statusCounts(rows);
  const failed = counts.FAIL;
  const errored = counts.ERROR;
  const warned = counts.WARN;
  const skipped = rows.filter((row) => row.skipTimeDecay).length;
  const reportStatus = reportStatusFromCounts(counts, rows.length, run.status);
  const maxAbsDiff = maxAbsDiffFromRows(rows);
  const tone: TestReport['tone'] = errored || failed ? 'fail' : warned ? 'warn' : reportStatus === 'PASS' ? 'pass' : 'info';
  const verdict =
    tone === 'fail'
      ? `未通过：${failed} 条 symbol 记录存在X轴时间到达/超过阈值，${errored} 条记录执行错误`
      : tone === 'warn'
        ? `需关注：${warned} 条 symbol 记录存在缺失点或数量差异`
        : tone === 'pass'
          ? skipped > 0
            ? `通过：可对比 symbol 记录均在阈值内，${skipped} 条记录无交易symbol已跳过`
            : '通过：所有 symbol 记录均在阈值内'
          : `待确认：Run 状态为 ${run.status}`;
  const report: Omit<TestReport, 'markdown'> = {
    title: 'Time Decay 批量 Login 对比报告',
    generatedAt: new Date().toLocaleString(),
    runId: run.id,
    runStatus: reportStatus,
    maxAbsDiff,
    dateRange,
    window: windowText(window),
    threshold,
    position,
    source: timeDecayDataSourceLabel(run),
    totalLogins: uniqueLoginCount(rows),
    verdict,
    tone,
  };

  return {
    ...report,
    markdown: buildTestReportMarkdown(report, run, rows),
  };
}

function buildTestReportMarkdown(
  report: Omit<TestReport, 'markdown'>,
  run: MonitorRun,
  rows: LoginReportRow[],
) {
  const counts = statusCounts(rows);
  const highlights = buildReadableReportHighlights(report, run, rows);
  const tableRows = rows.map((row) =>
    [
      row.login,
      row.symbol,
      row.position,
      row.status,
      numberText(row.maxAbsDiff),
      row.worstTime,
      numberText(row.worstSafurisk),
      numberText(row.worstRiskhub),
      row.overThresholdTimes || '-',
      numberText(row.p95AbsDiff),
      String(row.missingPoints),
      row.conclusion,
      row.notice || '-',
    ]
      .map(markdownCell)
      .join(' | '),
  );

  return [
    `# ${report.title}`,
    '',
    `- 生成时间：${report.generatedAt}`,
    `- Run：${report.runId}`,
    `- Run 状态：${report.runStatus}`,
    `- 数据来源：${report.source}`,
    `- 查询日期：${report.dateRange}`,
    `- X 轴窗口：${report.window}`,
    `- Position：${report.position}`,
    `- 阈值：abs diff < ${report.threshold}`,
    `- Login 数：${report.totalLogins}`,
    `- Symbol 记录数：${rows.length}`,
    `- 执行结果：PASS ${counts.PASS} / WARN ${counts.WARN} / FAIL ${counts.FAIL} / ERROR ${counts.ERROR}`,
    `- 最大偏差：${numberText(report.maxAbsDiff)}`,
    '',
    `## 结论`,
    '',
    report.verdict,
    '',
    `## 重点结论`,
    '',
    ...highlights.map((item) => `- ${item}`),
    '',
    `## Login 对比明细`,
    '',
    `Login | Symbol | Position | 状态 | 最大偏差 | 最大偏差X轴时间 | ${markdownCell(systemValueLabel('Safu', report.position))} | ${markdownCell(systemValueLabel('RiskHub', report.position))} | 超阈值X轴时间 | P95偏差 | 缺失点 | 结论 | 提示`,
    '--- | --- | --- | --- | ---: | --- | ---: | ---: | --- | ---: | ---: | --- | ---',
    ...tableRows,
    '',
  ].join('\n');
}

function buildReadableReportHighlights(
  report: Omit<TestReport, 'markdown'> | TestReport | null,
  run: MonitorRun | null,
  rows: LoginReportRow[],
) {
  if (!report || !run) return ['暂无可用测试结果。'];

  const counts = statusCounts(rows);
  const skipped = rows.filter((row) => row.skipTimeDecay).length;
  const symbolUnavailable = rows.filter((row) => row.symbolUnavailable).length;
  const overThresholdPoints = rows.reduce((sum, row) => sum + row.overThresholdPoints, 0);
  const missingPoints = rows.reduce((sum, row) => sum + row.missingPoints, 0);
  const topFails = topFailRows(rows);
  const messages = [
    `本次覆盖 ${report.totalLogins} 个 login、${rows.length} 条 symbol 记录，查询范围 ${report.dateRange}，X 轴窗口 ${report.window}，阈值为 abs diff < ${report.threshold}。`,
    `结果分布：PASS ${counts.PASS} 个，WARN ${counts.WARN} 个，FAIL ${counts.FAIL} 个，ERROR ${counts.ERROR} 个。`,
  ];

  if (overThresholdPoints > 0) {
    messages.push(`共有 ${overThresholdPoints} 个X轴时间到达/超过阈值，需要优先核对对应 login 的 Safurisk 与 RiskHub 曲线。`);
  } else {
    messages.push('未发现到达/超过阈值的X轴时间。');
  }

  if (missingPoints > 0) {
    messages.push(`共有 ${missingPoints} 个缺失点，建议核对两套系统同一时间范围下的数据完整性。`);
  }

  if (counts.ERROR > 0) {
    messages.push(`有 ${counts.ERROR} 条记录执行错误，本轮可先忽略；请优先查看 FAIL 状态的数据。`);
  }

  if (topFails.length > 0) {
    const riskText = topFails
      .slice(0, 5)
      .map((row) => `${row.login}${row.symbol !== '-' ? `/${row.symbol}` : ''}/${row.position}(${row.status}, max ${numberText(row.maxAbsDiff)} @ ${row.worstTime})`)
      .join('、');
    messages.push(`优先关注 FAIL 账号：${riskText}。`);
  } else if (counts.ERROR > 0) {
    messages.push('当前没有 FAIL 状态数据，ERROR 记录可待登录态或接口恢复后再复查。');
  }

  if (skipped > 0) {
    messages.push(`${skipped} 个 login 当前无交易 symbol，已跳过 Time Decay 请求并按通过展示。`);
  }

  if (symbolUnavailable > 0) {
    const unavailableText = rows
      .filter((row) => row.symbolUnavailable)
      .slice(0, 5)
      .map((row) => `${row.login}/${row.symbol}`)
      .join('、');
    messages.push(`${symbolUnavailable} 个 login 的选中 symbol 当前不可用，已按通过展示，示例：${unavailableText || '详见明细表'}。`);
  }

  if (counts.FAIL === 0 && counts.ERROR === 0 && counts.WARN === 0) {
    messages.push('本次没有失败、错误或告警账号，整体结果通过。');
  }

  return messages;
}

function topRiskRows(rows: LoginReportRow[]) {
  return [...rows]
    .filter((row) => !row.skipTimeDecay && row.status !== 'PASS')
    .sort((left, right) => {
      const statusDiff = statusPriority(right.status) - statusPriority(left.status);
      if (statusDiff !== 0) return statusDiff;
      const diff = (right.maxAbsDiff ?? Number.NEGATIVE_INFINITY) - (left.maxAbsDiff ?? Number.NEGATIVE_INFINITY);
      if (diff !== 0) return diff;
      return right.overThresholdPoints - left.overThresholdPoints;
    });
}

function topFailRows(rows: LoginReportRow[]) {
  return [...rows]
    .filter((row) => !row.skipTimeDecay && String(row.status || '').toUpperCase() === 'FAIL')
    .sort((left, right) => {
      const diff = (right.maxAbsDiff ?? Number.NEGATIVE_INFINITY) - (left.maxAbsDiff ?? Number.NEGATIVE_INFINITY);
      if (diff !== 0) return diff;
      return right.overThresholdPoints - left.overThresholdPoints || left.login.localeCompare(right.login) || left.symbol.localeCompare(right.symbol);
    });
}

function buildLoginSymbolMeta(rows: LoginReportRow[]): Map<string, LoginSymbolMeta> {
  const groups = new Map<string, string[]>();
  for (const row of rows) {
    const bucket = groups.get(row.login) || [];
    if (row.symbol && row.symbol !== '-' && !bucket.includes(row.symbol)) {
      bucket.push(row.symbol);
    }
    groups.set(row.login, bucket);
  }

  const meta = new Map<string, LoginSymbolMeta>();
  for (const row of rows) {
    const symbols = (groups.get(row.login) || []).sort((left, right) => left.localeCompare(right));
    const symbolCount = symbols.length || 1;
    const index = row.symbol && row.symbol !== '-' ? Math.max(symbols.indexOf(row.symbol) + 1, 1) : 1;
    meta.set(row.key, {
      count: symbolCount,
      index,
    });
  }
  return meta;
}

function reportPositions(rows: LoginReportRow[]) {
  const positions = Array.from(new Set(rows.map((row) => row.position).filter(Boolean)));
  return positions.length ? positions.join(' / ') : 'close / open / close&open';
}

function statusPriority(status: string) {
  const normalized = String(status || '').toUpperCase();
  if (normalized === 'FAIL') return 5;
  if (normalized === 'PASS') return 4;
  if (normalized === 'WARN') return 3;
  if (normalized === 'UNKNOWN') return 2;
  if (normalized === 'ERROR') return 1;
  return 0;
}

function compareReportCaseRows(left: LoginReportRow, right: LoginReportRow) {
  const statusDiff = reportStatusOrder(left.status) - reportStatusOrder(right.status);
  if (statusDiff !== 0) return statusDiff;
  const diff = (right.maxAbsDiff ?? Number.NEGATIVE_INFINITY) - (left.maxAbsDiff ?? Number.NEGATIVE_INFINITY);
  if (diff !== 0) return diff;
  return left.login.localeCompare(right.login) || left.symbol.localeCompare(right.symbol) || left.position.localeCompare(right.position);
}

function reportStatusOrder(status: string) {
  const normalized = String(status || '').toUpperCase();
  if (normalized === 'FAIL') return 0;
  if (normalized === 'PASS') return 1;
  if (normalized === 'WARN') return 2;
  if (normalized === 'UNKNOWN') return 3;
  if (normalized === 'ERROR') return 4;
  return 3;
}

function parseManualLoginInput(value: string): { logins: string[]; invalid: string[] } {
  const parts = String(value || '')
    .split(/[\s,，;；]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  const logins: string[] = [];
  const invalid: string[] = [];
  for (const item of parts) {
    if (!/^\d+$/.test(item)) {
      invalid.push(item);
      continue;
    }
    if (!logins.includes(item)) {
      logins.push(item);
    }
  }
  return { logins, invalid };
}

function statusClass(status: string) {
  const normalized = String(status || '').toUpperCase();
  if (normalized === 'PASS') return 'passed';
  if (normalized === 'WARN') return 'warning';
  if (normalized === 'FAIL') return 'failed';
  if (normalized === 'ERROR') return 'broken';
  return 'unknown';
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
  const hasExclusiveMax = window.max_time_exclusive !== undefined;
  const max = Number(hasExclusiveMax ? window.max_time_exclusive : window.max_time_inclusive ?? 480);
  return {
    min: Number.isFinite(min) ? min : -30,
    max: Number.isFinite(max) ? max : 480,
    maxExclusive: hasExclusiveMax,
  };
}

function timeInWindow(timeValue: number, window: TimeWindow) {
  if (timeValue < window.min) return false;
  return window.maxExclusive ? timeValue < window.max : timeValue <= window.max;
}

function windowText(window: TimeWindow) {
  return window.maxExclusive ? `${window.min}s ~ <${window.max}s` : `${window.min}s ~ ${window.max}s`;
}

function plannedQueryDateRange(monitor: Monitor | null) {
  const [startDate, endDate] = plannedQueryDateRangeValue(monitor);
  return `${formatDayjsDate(startDate)} ~ ${formatDayjsDate(endDate)}`;
}

function plannedQueryDateRangeValue(monitor: Monitor | null): [Dayjs, Dayjs] {
  const schema = asRecord(monitor?.schema_definition);
  const targetResolution = asRecord(schema.target_resolution);
  const defaults = asRecord(targetResolution.defaults);
  const policy = asRecord(defaults.date_range);
  const days = positiveInteger(policy.days) ?? 6;
  const endOffsetDays = positiveInteger(policy.end_offset_days) ?? 1;
  const endDate = dayjs().startOf('day').subtract(endOffsetDays, 'day');
  const startDate = endDate.subtract(days - 1, 'day');
  return [startDate, endDate];
}

function dateRangeText(value: DateRangeValue) {
  if (!value) return '';
  return `${formatDayjsDate(value[0])} ~ ${formatDayjsDate(value[1])}`;
}

function formatDayjsDate(value: Dayjs) {
  return value.format('YYYY-MM-DD');
}

function positiveInteger(value: unknown) {
  const numberValue = Number(value);
  return Number.isInteger(numberValue) && numberValue > 0 ? numberValue : null;
}

function resolvedTargetLimit(mode: string, customValue: number | null) {
  const value = mode === 'custom' ? customValue : Number(mode);
  if (value === null) return null;
  return Number.isInteger(value) && value >= 1 && value <= 100 ? value : null;
}

function resolvedTargetOffset(value: number | null) {
  if (value === null) return null;
  return Number.isInteger(value) && value >= 0 && value <= 1000 ? value : null;
}

function targetLabel(targetId: string, monitorTargets: MonitorTargets | null, run: MonitorRun | null) {
  const target =
    arrayFrom((run?.summary as Record<string, unknown> | undefined)?.targets).find(
      (item) => String(item.target_id) === targetId,
    ) ||
    (monitorTargets?.targets || []).find((item) => String(item.target_id) === targetId);
  if (!target) return targetId;
  const dimensions = asRecord(target.dimensions);
  const conditions = asRecord(target.search_conditions);
  const login = firstText(conditions.login, target.login, dimensions.login);
  const symbol = displaySymbol(firstText(conditions.symbol, target.symbol, dimensions.symbol));
  const position = firstText(conditions.position_label, target.position_label, dimensions.position_label, conditions.position, target.position, dimensions.position);
  const mt = firstText(conditions.safurisk_mt, target.safurisk_mt, dimensions.safurisk_mt);
  const server = firstText(conditions.riskhub_server_id, target.riskhub_server_id, dimensions.riskhub_server_id);
  return `${login} · ${symbol} · ${position} · Safu ${mt} · RH ${server}`;
}

function runLabel(run: MonitorRun) {
  const startedAt = run.started_at ? new Date(run.started_at).toLocaleString() : '-';
  return `${run.status} · ${startedAt}`;
}

function runExecutionRange(run: MonitorRun) {
  const startedAt = run.started_at ? new Date(run.started_at).toLocaleString() : '-';
  const finishedAt = run.finished_at ? new Date(run.finished_at).toLocaleString() : '-';
  return `${startedAt} ~ ${finishedAt}`;
}

function runQueryDateRange(run: MonitorRun) {
  const summary = asRecord(run.summary);
  const targetResolution = asRecord(summary.target_resolution);
  const manualDateRange = asRecord(targetResolution.manual_date_range);
  const firstTarget = asRecord(arrayFrom(summary.targets)[0]);
  const firstTargetConditions = asRecord(firstTarget.search_conditions);
  const startDate = optionalText(manualDateRange.start_date, firstTargetConditions.start_date, firstTarget.start_date);
  const endDate = optionalText(manualDateRange.end_date, firstTargetConditions.end_date, firstTarget.end_date);
  return startDate && endDate ? `${startDate} ~ ${endDate}` : '';
}

function formatNumber(value: number | null | undefined) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(2);
}

function number4Cell(value: number | null | undefined) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(4);
}

function number2Cell(value: number | null | undefined) {
  if (value === null || value === undefined) return '-';
  return value.toFixed(2);
}

function integerCell(value: number | null | undefined) {
  if (value === null || value === undefined) return '-';
  return String(Math.trunc(value));
}

function numberSorter(key: keyof LoginReportRow) {
  return (left: LoginReportRow, right: LoginReportRow) => {
    const leftValue = numberOrNull(left[key]) ?? Number.NEGATIVE_INFINITY;
    const rightValue = numberOrNull(right[key]) ?? Number.NEGATIVE_INFINITY;
    return leftValue - rightValue;
  };
}

function textSorter(key: keyof LoginReportRow) {
  return (left: LoginReportRow, right: LoginReportRow) => String(left[key] ?? '').localeCompare(String(right[key] ?? ''));
}

function uniqueLoginCount(rows: LoginReportRow[]) {
  return new Set(rows.map((row) => row.login).filter(Boolean)).size;
}

function numberOrNull(value: unknown) {
  if (value === null || value === undefined || value === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function integerValue(value: unknown) {
  const numberValue = numberOrNull(value);
  return numberValue === null ? 0 : Math.trunc(numberValue);
}

function maxNumber(values: number[]) {
  return values.length ? Math.max(...values) : null;
}

function average(values: number[]) {
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function percentile(values: number[], ratio: number) {
  if (!values.length) return null;
  const sorted = [...values].sort((left, right) => left - right);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * ratio) - 1));
  return sorted[index];
}

function reportConclusion(status: string, overThresholdPoints: number, missingPoints: number, errorMessage: string) {
  const normalized = status.toUpperCase();
  if (normalized === 'ERROR') return errorMessage ? `执行错误：${errorMessage.slice(0, 42)}` : '执行错误';
  if (normalized === 'FAIL') return overThresholdPoints > 0 ? `${overThresholdPoints} 个X轴时间到达/超过阈值` : '未通过';
  if (normalized === 'WARN') return missingPoints > 0 ? `${missingPoints} 个缺失点` : '数量差异';
  if (normalized === 'PASS') return '通过';
  return '待确认';
}

function correctedTargetStatus(
  rawStatus: string,
  maxAbsDiff: number | null,
  threshold: number,
  errorMessage?: string,
  notice?: string,
) {
  const normalized = String(rawStatus || 'UNKNOWN').toUpperCase();
  const hasError = Boolean(errorMessage && errorMessage !== '-' && errorMessage.trim());
  if (notice && isRiskhubNoExactSeriesNotice(notice)) return 'PASS';
  if (notice && isSymbolUnavailableNotice(notice)) return 'PASS';
  if (normalized === 'ERROR' || hasError) return 'ERROR';
  if (maxAbsDiff === null) {
    if (notice && normalized === 'PASS') return 'PASS';
    return normalized === 'RUNNING' ? 'RUNNING' : 'UNKNOWN';
  }
  return maxAbsDiff < threshold ? 'PASS' : 'FAIL';
}

function correctedPointStatus(rawStatus: string, absDiff: number | null | undefined, threshold: number) {
  const normalized = String(rawStatus || 'UNKNOWN');
  if (normalized.includes('missing') || normalized === 'run_error') return normalized;
  const value = numberOrNull(absDiff);
  if (value === null) return normalized;
  return value < threshold ? 'normal' : 'abnormal';
}

function statusCounts(rows: LoginReportRow[]) {
  return rows.reduce(
    (counts, row) => {
      const status = String(row.status || 'UNKNOWN').toUpperCase();
      if (status === 'PASS') counts.PASS += 1;
      else if (status === 'WARN') counts.WARN += 1;
      else if (status === 'FAIL') counts.FAIL += 1;
      else if (status === 'ERROR') counts.ERROR += 1;
      else counts.UNKNOWN += 1;
      return counts;
    },
    { PASS: 0, WARN: 0, FAIL: 0, ERROR: 0, UNKNOWN: 0 },
  );
}

function timeDecayDataSourceLabel(run: MonitorRun) {
  const targetResolution = asRecord(asRecord(run.summary).target_resolution);
  const limit = positiveInteger(targetResolution.target_limit) ?? 30;
  const offset = Number(targetResolution.target_offset ?? 0);
  const source = optionalText(targetResolution.overview_source);
  return `Safurisk Watch List ${offset > 0 ? `跳过前 ${offset} · ` : ''}取 ${limit}${source ? ` · ${source}` : ''}`;
}

function passRateEligibleTotal(counts: ReturnType<typeof statusCounts>) {
  return counts.PASS + counts.WARN + counts.FAIL + counts.UNKNOWN;
}

function reportStatusFromCounts(counts: ReturnType<typeof statusCounts>, total: number, fallback: string) {
  if (!total) return fallback || 'UNKNOWN';
  if (counts.FAIL > 0) return 'FAIL';
  if (counts.WARN > 0) return 'WARN';
  if (counts.ERROR > 0) return 'ERROR';
  if (counts.PASS > 0 && counts.PASS === total) return 'PASS';
  return fallback || 'UNKNOWN';
}

function maxAbsDiffFromRows(rows: LoginReportRow[]) {
  return maxNumber(
    rows
      .map((row) => row.maxAbsDiff)
      .filter((value): value is number => value !== null && value !== undefined),
  );
}

function numberText(value: number | null | undefined) {
  return value === null || value === undefined ? '-' : value.toFixed(4);
}

function buildSafuriskTimeDecayUrl(login: string, mt: string) {
  const params = new URLSearchParams();
  appendQuery(params, 'login', login);
  appendQuery(params, 'mt', mt);
  return `${SAFURISK_WEB_BASE_URL}/dashboard/account-details?${params.toString()}`;
}

function buildRiskhubTimeDecayUrl({
  login,
  riskhubServerId,
  symbol,
  position,
  action,
  startDate,
  endDate,
}: {
  login: string;
  riskhubServerId: string;
  symbol: string;
  position: string;
  action: string;
  startDate: string;
  endDate: string;
}) {
  const params = new URLSearchParams();
  appendQuery(params, 'login', login);
  appendQuery(params, 'login_server', `${login},${riskhubServerId}`);
  appendQuery(params, 'server', riskhubServerId);
  appendQuery(params, 'symbol', symbol);
  appendQuery(params, 'position', position);
  appendQuery(params, 'action', action);
  appendQuery(params, 'start_date', startDate);
  appendQuery(params, 'end_date', endDate);
  return `${RISKHUB_WEB_BASE_URL}/time-decay?${params.toString()}`;
}

function appendQuery(params: URLSearchParams, key: string, value: string) {
  const normalized = String(value || '').trim();
  if (isMeaningfulText(normalized) && normalized !== NO_TRADE_SYMBOL_PLACEHOLDER) {
    params.set(key, normalized);
  }
}

function markdownCell(value: string) {
  return value.replace(/\|/g, '\\|').replace(/\n/g, ' ');
}

type ExcelCellInput = {
  value: unknown;
  href?: string;
  style?: 'Title' | 'Section' | 'Header' | 'Pass' | 'Warn' | 'Fail' | 'Error';
};

type XlsxSheet = {
  name: string;
  rows: Array<Array<unknown | ExcelCellInput>>;
};

function buildExcelReportXlsx(report: TestReport, run: MonitorRun, rows: LoginReportRow[]) {
  const counts = statusCounts(rows);
  const missingPointTotal = rows.reduce((sum, row) => sum + row.missingPoints, 0);
  const skippedTotal = rows.filter((row) => row.skipTimeDecay).length;
  const symbolUnavailableTotal = rows.filter((row) => row.symbolUnavailable).length;
  const readableSheet = buildReadableReportSheetRows(report, run, rows);
  const summaryRows = [
    ['生成时间', report.generatedAt],
    ['Run', report.runId],
    ['Run 状态', report.runStatus],
    ['数据来源', report.source],
    ['查询日期', report.dateRange],
    ['X 轴窗口', report.window],
    ['Position', report.position],
    ['阈值', `abs diff < ${report.threshold}`],
    ['Login 数', report.totalLogins],
    ['PASS', counts.PASS],
    ['WARN', counts.WARN],
    ['FAIL', counts.FAIL],
    ['ERROR', counts.ERROR],
    ['最大偏差', numberText(report.maxAbsDiff)],
    ['缺失点', missingPointTotal],
    ['无交易symbol跳过', skippedTotal],
    ['Symbol不存在通过', symbolUnavailableTotal],
    ['结论', report.verdict],
  ];
  const detailHeaders = [
    'Rank',
    'Login',
    'Symbol',
    '状态',
    'Position',
    'Net Lots',
    'Safu close数量',
    'Safurisk MT',
	    'RiskHub Server',
	    'Safu URL',
	    'RiskHub URL',
	    '日期范围',
	    '点位数',
    'Common Points',
    '最大偏差',
    '最大偏差X轴时间',
    systemValueLabel('Safu', report.position),
    systemValueLabel('RiskHub', report.position),
    '超阈值X轴时间',
    '平均偏差',
    'P95偏差',
    '缺失点',
    '结论',
    '提示',
    '错误信息',
  ];

	  const summarySheet = [
	    [{ value: '指标', style: 'Header' }, { value: '值', style: 'Header' }],
	    ...summaryRows,
	  ];
	  const detailSheet = [
	    detailHeaders.map((header) => ({ value: header, style: 'Header' as const })),
	    ...rows.map((row, index) => {
	      const values = [
	        index + 1,
	        row.login,
	        row.symbol,
	        { value: row.status, style: statusExcelStyle(row.status) },
	        row.position,
	        numberText(row.netLots),
	        row.safuriskSymbolCloseCount ?? '-',
	        row.safuriskMt,
	        row.riskhubServerId,
	        { value: 'Safu', href: row.safuriskUrl },
	        { value: 'RiskHub', href: row.riskhubUrl },
	        row.dateRange,
	        row.points,
	        row.commonPoints ?? '-',
        numberText(row.maxAbsDiff),
        row.worstTime,
        numberText(row.worstSafurisk),
        numberText(row.worstRiskhub),
        row.overThresholdTimes || '-',
        numberText(row.avgAbsDiff),
        numberText(row.p95AbsDiff),
        row.missingPoints,
	        row.conclusion,
	        row.notice || '-',
	        row.errorMessage,
	      ];
	      return values;
	    }),
	  ];

	  return buildXlsxArchive([
	    { name: '测试报告', rows: readableSheet },
	    { name: '报告摘要', rows: summarySheet },
	    { name: 'Login time decay对比报表', rows: detailSheet },
	  ]);
	}

function buildXYDetailsXlsx(run: MonitorRun, report: TestReport | null, rows: XYDetailExportRow[]) {
  const counts = rows.reduce(
    (result, row) => {
      const status = String(row.status || 'UNKNOWN').toUpperCase();
      result[status] = (result[status] || 0) + 1;
      return result;
    },
    {} as Record<string, number>,
  );
  const summaryRows: Array<Array<unknown | ExcelCellInput>> = [
    [{ value: '指标', style: 'Header' }, { value: '值', style: 'Header' }],
    ['生成时间', new Date().toLocaleString()],
    ['Run', run.id],
    ['Run 状态', run.status],
    ['数据来源', report?.source || '-'],
    ['查询日期', report?.dateRange || '-'],
    ['X 轴窗口', report?.window || '-'],
    ['Position', report?.position || '-'],
    ['Login 数', uniqueXYLogins(rows)],
    ['Symbol 记录数', uniqueXYTargets(rows)],
    ['点位数', rows.length],
    ['PASS 点位', counts.PASS || 0],
    ['WARN 点位', counts.WARN || 0],
    ['FAIL 点位', counts.FAIL || 0],
    ['ERROR 点位', counts.ERROR || 0],
  ];
  const detailSheet: Array<Array<unknown | ExcelCellInput>> = [
    [
      { value: 'Login', style: 'Header' },
      { value: 'Symbol', style: 'Header' },
      { value: 'Position', style: 'Header' },
      { value: 'Safurisk MT', style: 'Header' },
      { value: 'RiskHub Server', style: 'Header' },
      { value: '日期范围', style: 'Header' },
      { value: 'X(time)', style: 'Header' },
      { value: 'Safurisk Y', style: 'Header' },
      { value: 'RiskHub Y', style: 'Header' },
      { value: 'Diff', style: 'Header' },
      { value: 'Abs Diff', style: 'Header' },
      { value: '状态', style: 'Header' },
      { value: 'Flags', style: 'Header' },
      { value: 'Target ID', style: 'Header' },
    ],
    ...rows.map((row) => [
      row.login,
      row.symbol,
      row.position,
      row.safuriskMt,
      row.riskhubServerId,
      row.dateRange,
      row.x,
      row.safurisk_y ?? '-',
      row.riskhub_y ?? '-',
      row.diff ?? '-',
      row.abs_diff ?? '-',
      { value: row.status, style: statusExcelStyle(row.status) },
      flagText(row.flags),
      row.target_id,
    ]),
  ];

  return buildXlsxArchive([
    { name: '导出说明', rows: summaryRows },
    { name: 'X-Y 对比明细', rows: detailSheet },
  ]);
}

function timeDecayXYDetailFilename(positionMode: TimeDecayPositionMode, run: MonitorRun) {
  return `time-decay-${timeDecayReportPositionFilenamePart(positionMode)}-xy-detail-${safeFilename(run.id)}.xlsx`;
}

function uniqueXYLogins(rows: XYDetailExportRow[]) {
  return new Set(rows.map((row) => row.login).filter((value) => value && value !== '-')).size;
}

function uniqueXYTargets(rows: XYDetailExportRow[]) {
  return new Set(rows.map((row) => row.target_id).filter(Boolean)).size;
}

function buildReadableReportSheetRows(
  report: TestReport,
  run: MonitorRun,
  rows: LoginReportRow[],
): Array<Array<unknown | ExcelCellInput>> {
  const counts = statusCounts(rows);
  const missingPointTotal = rows.reduce((sum, row) => sum + row.missingPoints, 0);
  const skippedTotal = rows.filter((row) => row.skipTimeDecay).length;
  const symbolUnavailableTotal = rows.filter((row) => row.symbolUnavailable).length;
  const highlights = buildReadableReportHighlights(report, run, rows);
  const topRows = topRiskRows(rows).slice(0, 10);

  return [
    [{ value: report.title, style: 'Title' }],
    [],
    [{ value: '一、总体结论', style: 'Section' }],
    ['结论', report.verdict],
    ['Run', report.runId],
    ['Run 状态', report.runStatus],
    ['生成时间', report.generatedAt],
    [],
    [{ value: '二、测试范围', style: 'Section' }],
    ['数据来源', report.source],
    ['查询日期', report.dateRange],
    ['X 轴窗口', report.window],
    ['Position', report.position],
    ['阈值', `abs diff < ${report.threshold}`],
    ['最大偏差', numberText(report.maxAbsDiff)],
    [],
    [{ value: '三、结果统计', style: 'Section' }],
    ['Login 总数', rows.length],
    ['PASS', counts.PASS],
    ['WARN', counts.WARN],
    ['FAIL', counts.FAIL],
    ['ERROR', counts.ERROR],
    ['UNKNOWN', counts.UNKNOWN],
    ['缺失点', missingPointTotal],
    ['无交易symbol跳过', skippedTotal],
    ['Symbol不存在通过', symbolUnavailableTotal],
    [],
    [{ value: '四、重点结论', style: 'Section' }],
    ...highlights.map((item, index) => [index + 1, item]),
    [],
    [{ value: '五、优先关注 Login', style: 'Section' }],
    [
      { value: 'Login', style: 'Header' },
      { value: 'Symbol', style: 'Header' },
      { value: 'Position', style: 'Header' },
      { value: '状态', style: 'Header' },
      { value: 'Safu close数量', style: 'Header' },
      { value: '最大偏差', style: 'Header' },
      { value: '最大偏差X轴时间', style: 'Header' },
      { value: systemValueLabel('Safu', report.position), style: 'Header' },
      { value: systemValueLabel('RiskHub', report.position), style: 'Header' },
      { value: '超阈值X轴时间', style: 'Header' },
      { value: 'P95偏差', style: 'Header' },
      { value: '缺失点', style: 'Header' },
      { value: '结论', style: 'Header' },
      { value: '提示', style: 'Header' },
    ],
    ...(topRows.length
        ? topRows.map((row) => [
          row.login,
          row.symbol,
          row.position,
          { value: row.status, style: statusExcelStyle(row.status) },
          row.safuriskSymbolCloseCount ?? '-',
          numberText(row.maxAbsDiff),
          row.worstTime,
          numberText(row.worstSafurisk),
          numberText(row.worstRiskhub),
          row.overThresholdTimes || '-',
          numberText(row.p95AbsDiff),
          row.missingPoints,
          row.conclusion,
          row.notice || '-',
        ])
      : [['-', '-', '无优先关注账号', '-', '-', '-', '-', '-', '-', '-', '-', '-', '-', '-']]),
  ];
}

function buildXlsxArchive(sheets: XlsxSheet[]) {
  const worksheetFiles = sheets.flatMap((sheet, index) => {
    const built = buildXlsxWorksheet(sheet);
    const sheetNumber = index + 1;
    const files = [
      {
        path: `xl/worksheets/sheet${sheetNumber}.xml`,
        content: built.xml,
      },
    ];
    if (built.relationships) {
      files.push({
        path: `xl/worksheets/_rels/sheet${sheetNumber}.xml.rels`,
        content: built.relationships,
      });
    }
    return files;
  });

  return zipStore([
    {
      path: '[Content_Types].xml',
      content: buildContentTypesXml(sheets),
    },
    {
      path: '_rels/.rels',
      content: [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>',
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>',
        '</Relationships>',
      ].join(''),
    },
    {
      path: 'docProps/core.xml',
      content: buildCorePropertiesXml(),
    },
    {
      path: 'docProps/app.xml',
      content: buildAppPropertiesXml(sheets),
    },
    {
      path: 'xl/workbook.xml',
      content: buildWorkbookXml(sheets),
    },
    {
      path: 'xl/_rels/workbook.xml.rels',
      content: buildWorkbookRelsXml(sheets),
    },
    {
      path: 'xl/styles.xml',
      content: buildXlsxStylesXml(),
    },
    ...worksheetFiles,
  ]);
}

function buildContentTypesXml(sheets: XlsxSheet[]) {
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
    '<Default Extension="xml" ContentType="application/xml"/>',
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
    '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ...sheets.map(
      (_sheet, index) =>
        `<Override PartName="/xl/worksheets/sheet${index + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`,
    ),
    '</Types>',
  ].join('');
}

function buildCorePropertiesXml() {
  const timestamp = new Date().toISOString();
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">',
    '<dc:title>Time Decay Login Compare Report</dc:title>',
    '<dc:creator>safu自动化测试</dc:creator>',
    `<cp:lastModifiedBy>safu自动化测试</cp:lastModifiedBy>`,
    `<dcterms:created xsi:type="dcterms:W3CDTF">${timestamp}</dcterms:created>`,
    `<dcterms:modified xsi:type="dcterms:W3CDTF">${timestamp}</dcterms:modified>`,
    '</cp:coreProperties>',
  ].join('');
}

function buildAppPropertiesXml(sheets: XlsxSheet[]) {
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">',
    '<Application>safu自动化测试</Application>',
    '<DocSecurity>0</DocSecurity>',
    '<ScaleCrop>false</ScaleCrop>',
    '<HeadingPairs><vt:vector size="2" baseType="variant"><vt:variant><vt:lpstr>Worksheets</vt:lpstr></vt:variant><vt:variant><vt:i4>',
    String(sheets.length),
    '</vt:i4></vt:variant></vt:vector></HeadingPairs>',
    `<TitlesOfParts><vt:vector size="${sheets.length}" baseType="lpstr">`,
    ...sheets.map((sheet, index) => `<vt:lpstr>${xmlText(xlsxSheetName(sheet.name, index))}</vt:lpstr>`),
    '</vt:vector></TitlesOfParts>',
    '<Company></Company>',
    '<LinksUpToDate>false</LinksUpToDate>',
    '<SharedDoc>false</SharedDoc>',
    '<HyperlinksChanged>false</HyperlinksChanged>',
    '<AppVersion>16.0300</AppVersion>',
    '</Properties>',
  ].join('');
}

function buildWorkbookXml(sheets: XlsxSheet[]) {
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
    '<sheets>',
    ...sheets.map(
      (sheet, index) =>
        `<sheet name="${xmlAttr(xlsxSheetName(sheet.name, index))}" sheetId="${index + 1}" r:id="rId${index + 1}"/>`,
    ),
    '</sheets>',
    '</workbook>',
  ].join('');
}

function buildWorkbookRelsXml(sheets: XlsxSheet[]) {
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
    ...sheets.map(
      (_sheet, index) =>
        `<Relationship Id="rId${index + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${index + 1}.xml"/>`,
    ),
    `<Relationship Id="rId${sheets.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>`,
    '</Relationships>',
  ].join('');
}

function buildXlsxWorksheet(sheet: XlsxSheet) {
  const hyperlinks: Array<{ ref: string; id: string; target: string }> = [];
  const rowsXml = sheet.rows
    .map((row, rowIndex) => {
      const cellsXml = row
        .map((input, columnIndex) => {
          const cell = isExcelCellInput(input) ? input : { value: input };
          const ref = cellRef(rowIndex, columnIndex);
          if (cell.href) {
            hyperlinks.push({ ref, id: `rId${hyperlinks.length + 1}`, target: String(cell.href) });
          }
          return xlsxCellXml(ref, cell);
        })
        .join('');
      return `<row r="${rowIndex + 1}">${cellsXml}</row>`;
    })
    .join('');
  const hyperlinksXml = hyperlinks.length
    ? `<hyperlinks>${hyperlinks.map((link) => `<hyperlink ref="${link.ref}" r:id="${link.id}"/>`).join('')}</hyperlinks>`
    : '';
  const relsXml = hyperlinks.length
    ? [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
        ...hyperlinks.map(
          (link) =>
            `<Relationship Id="${link.id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="${xmlAttr(link.target)}" TargetMode="External"/>`,
        ),
        '</Relationships>',
      ].join('')
    : '';

  return {
    xml: [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
      '<sheetViews><sheetView workbookViewId="0"/></sheetViews>',
      buildXlsxColumnsXml(sheet.rows),
      '<sheetData>',
      rowsXml,
      '</sheetData>',
      hyperlinksXml,
      '</worksheet>',
    ].join(''),
    relationships: relsXml,
  };
}

function xlsxCellXml(ref: string, cell: ExcelCellInput) {
  const value = cell.value ?? '';
  const styleIndex = xlsxStyleIndex(cell);
  const styleAttr = styleIndex ? ` s="${styleIndex}"` : '';
  if (typeof value === 'number' && Number.isFinite(value)) {
    return `<c r="${ref}"${styleAttr}><v>${value}</v></c>`;
  }
  return `<c r="${ref}" t="inlineStr"${styleAttr}><is><t>${xmlText(value)}</t></is></c>`;
}

function xlsxStyleIndex(cell: ExcelCellInput) {
  if (cell.style === 'Title') return 1;
  if (cell.style === 'Section') return 2;
  if (cell.style === 'Header') return 3;
  if (cell.style === 'Pass') return 4;
  if (cell.style === 'Warn') return 5;
  if (cell.style === 'Fail' || cell.style === 'Error') return 6;
  if (cell.href) return 7;
  return 0;
}

function buildXlsxColumnsXml(rows: XlsxSheet['rows']) {
  const columnCount = Math.max(1, ...rows.map((row) => row.length));
  const widths = Array.from({ length: columnCount }, (_item, index) => {
    const maxLength = rows.reduce((max, row) => {
      const cell = row[index];
      const value = isExcelCellInput(cell) ? cell.value : cell;
      return Math.max(max, String(value ?? '').length);
    }, 8);
    return Math.min(52, Math.max(10, maxLength + 2));
  });
  return `<cols>${widths
    .map((width, index) => `<col min="${index + 1}" max="${index + 1}" width="${width}" customWidth="1"/>`)
    .join('')}</cols>`;
}

function buildXlsxStylesXml() {
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
    '<fonts count="8">',
    '<font><sz val="11"/><name val="Arial"/></font>',
    '<font><b/><sz val="16"/><name val="Arial"/><color rgb="FF163B3A"/></font>',
    '<font><b/><sz val="12"/><name val="Arial"/><color rgb="FF163B3A"/></font>',
    '<font><b/><sz val="11"/><name val="Arial"/></font>',
    '<font><b/><sz val="11"/><name val="Arial"/><color rgb="FF107C41"/></font>',
    '<font><b/><sz val="11"/><name val="Arial"/><color rgb="FF9A6700"/></font>',
    '<font><b/><sz val="11"/><name val="Arial"/><color rgb="FFA4262C"/></font>',
    '<font><u/><sz val="11"/><name val="Arial"/><color rgb="FF1A5FB4"/></font>',
    '</fonts>',
    '<fills count="4">',
    '<fill><patternFill patternType="none"/></fill>',
    '<fill><patternFill patternType="gray125"/></fill>',
    '<fill><patternFill patternType="solid"><fgColor rgb="FFEAF4F2"/><bgColor indexed="64"/></patternFill></fill>',
    '<fill><patternFill patternType="solid"><fgColor rgb="FFF4F8F7"/><bgColor indexed="64"/></patternFill></fill>',
    '</fills>',
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>',
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>',
    '<cellXfs count="8">',
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="3" fillId="2" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="5" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="6" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '<xf numFmtId="0" fontId="7" fillId="0" borderId="0" xfId="0"><alignment vertical="center"/></xf>',
    '</cellXfs>',
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>',
    '</styleSheet>',
  ].join('');
}

function xlsxSheetName(name: string, index: number) {
  const safe = String(name || `Sheet${index + 1}`)
    .replace(/[\[\]:*?/\\]/g, ' ')
    .trim();
  return (safe || `Sheet${index + 1}`).slice(0, 31);
}

function cellRef(rowIndex: number, columnIndex: number) {
  return `${columnName(columnIndex)}${rowIndex + 1}`;
}

function columnName(columnIndex: number) {
  let dividend = columnIndex + 1;
  let name = '';
  while (dividend > 0) {
    const modulo = (dividend - 1) % 26;
    name = String.fromCharCode(65 + modulo) + name;
    dividend = Math.floor((dividend - modulo) / 26);
  }
  return name;
}

type ZipInputFile = {
  path: string;
  content: string | Uint8Array;
};

function zipStore(files: ZipInputFile[]) {
  const encoder = new TextEncoder();
  const localParts: Uint8Array[] = [];
  const centralParts: Uint8Array[] = [];
  let offset = 0;

  for (const file of files) {
    const nameBytes = encoder.encode(file.path);
    const data = typeof file.content === 'string' ? encoder.encode(file.content) : file.content;
    const crc = crc32(data);
    const localHeader = zipLocalHeader(nameBytes, data, crc);
    localParts.push(localHeader, data);
    centralParts.push(zipCentralHeader(nameBytes, data, crc, offset));
    offset += localHeader.length + data.length;
  }

  const centralSize = centralParts.reduce((sum, part) => sum + part.length, 0);
  const end = zipEndRecord(files.length, centralSize, offset);
  return concatUint8Arrays([...localParts, ...centralParts, end]);
}

const ZIP_DOS_TIME = 0;
const ZIP_DOS_DATE = 1 | (1 << 5);

function zipLocalHeader(nameBytes: Uint8Array, data: Uint8Array, crc: number) {
  const header = new Uint8Array(30 + nameBytes.length);
  const view = new DataView(header.buffer);
  view.setUint32(0, 0x04034b50, true);
  view.setUint16(4, 20, true);
  view.setUint16(6, 0, true);
  view.setUint16(8, 0, true);
  view.setUint16(10, ZIP_DOS_TIME, true);
  view.setUint16(12, ZIP_DOS_DATE, true);
  view.setUint32(14, crc, true);
  view.setUint32(18, data.length, true);
  view.setUint32(22, data.length, true);
  view.setUint16(26, nameBytes.length, true);
  view.setUint16(28, 0, true);
  header.set(nameBytes, 30);
  return header;
}

function zipCentralHeader(nameBytes: Uint8Array, data: Uint8Array, crc: number, offset: number) {
  const header = new Uint8Array(46 + nameBytes.length);
  const view = new DataView(header.buffer);
  view.setUint32(0, 0x02014b50, true);
  view.setUint16(4, 20, true);
  view.setUint16(6, 20, true);
  view.setUint16(8, 0, true);
  view.setUint16(10, 0, true);
  view.setUint16(12, ZIP_DOS_TIME, true);
  view.setUint16(14, ZIP_DOS_DATE, true);
  view.setUint32(16, crc, true);
  view.setUint32(20, data.length, true);
  view.setUint32(24, data.length, true);
  view.setUint16(28, nameBytes.length, true);
  view.setUint16(30, 0, true);
  view.setUint16(32, 0, true);
  view.setUint16(34, 0, true);
  view.setUint16(36, 0, true);
  view.setUint32(38, 0, true);
  view.setUint32(42, offset, true);
  header.set(nameBytes, 46);
  return header;
}

function zipEndRecord(fileCount: number, centralSize: number, centralOffset: number) {
  const end = new Uint8Array(22);
  const view = new DataView(end.buffer);
  view.setUint32(0, 0x06054b50, true);
  view.setUint16(4, 0, true);
  view.setUint16(6, 0, true);
  view.setUint16(8, fileCount, true);
  view.setUint16(10, fileCount, true);
  view.setUint32(12, centralSize, true);
  view.setUint32(16, centralOffset, true);
  view.setUint16(20, 0, true);
  return end;
}

let crc32Table: Uint32Array | null = null;

function crc32(data: Uint8Array) {
  if (!crc32Table) {
    crc32Table = new Uint32Array(256);
    for (let index = 0; index < 256; index += 1) {
      let value = index;
      for (let bit = 0; bit < 8; bit += 1) {
        value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
      }
      crc32Table[index] = value >>> 0;
    }
  }

  let crc = 0xffffffff;
  for (const byte of data) {
    crc = (crc >>> 8) ^ crc32Table[(crc ^ byte) & 0xff];
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function concatUint8Arrays(parts: Uint8Array[]) {
  const totalLength = parts.reduce((sum, part) => sum + part.length, 0);
  const result = new Uint8Array(totalLength);
  let offset = 0;
  for (const part of parts) {
    result.set(part, offset);
    offset += part.length;
  }
  return result;
}

function buildWorksheet(name: string, rows: Array<Array<unknown | ExcelCellInput>>) {
  return [
    `<Worksheet ss:Name="${xmlAttr(name)}">`,
    '<Table>',
    ...rows.map((row) => `<Row>${row.map(excelXmlCell).join('')}</Row>`),
    '</Table>',
    '</Worksheet>',
  ].join('');
}

function excelXmlCell(input: unknown | ExcelCellInput) {
  const cell = isExcelCellInput(input) ? input : { value: input };
  const value = cell.value ?? '';
  const isNumber = typeof value === 'number' && Number.isFinite(value);
  const attrs = [
    cell.style ? ` ss:StyleID="${cell.style}"` : '',
    cell.href ? ` ss:HRef="${xmlAttr(cell.href)}"` : '',
  ].join('');
  return `<Cell${attrs}><Data ss:Type="${isNumber ? 'Number' : 'String'}">${xmlText(value)}</Data></Cell>`;
}

function isExcelCellInput(value: unknown): value is ExcelCellInput {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value) && 'value' in value);
}

function statusExcelStyle(status: string): ExcelCellInput['style'] {
  const normalized = String(status || '').toUpperCase();
  if (normalized === 'PASS') return 'Pass';
  if (normalized === 'WARN') return 'Warn';
  if (normalized === 'FAIL') return 'Fail';
  if (normalized === 'ERROR') return 'Error';
  return undefined;
}

function xmlText(value: unknown) {
  return String(value ?? '')
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function xmlAttr(value: unknown) {
  return xmlText(value).replace(/'/g, '&apos;');
}

function submitExcelDownload(payload: Record<string, unknown>) {
  const form = document.createElement('form');
  const input = document.createElement('input');
  form.method = 'POST';
  form.action = '/api/exports/time-decay-login-report/download';
  form.enctype = 'application/x-www-form-urlencoded';
  form.style.display = 'none';
  input.type = 'hidden';
  input.name = 'payload';
  input.value = JSON.stringify(payload);
  form.appendChild(input);
  document.body.appendChild(form);
  form.submit();
  window.setTimeout(() => form.remove(), 1000);
}

function targetNotice(...records: Array<Record<string, unknown>>) {
  const explicitNotice = optionalText(
    ...records.flatMap((record) => {
      const dimensions = asRecord(record.dimensions);
      return [
        record.notice,
        dimensions.notice,
        record.skip_reason,
        dimensions.skip_reason,
      ];
    }),
  );
  const unavailableMessage = optionalText(
    ...records.flatMap((record) => {
      const dimensions = asRecord(record.dimensions);
      return [
        record.error_message,
        dimensions.error_message,
      ];
    }),
  );
  const unavailableNotice = symbolUnavailableNotice(explicitNotice || unavailableMessage);
  const riskhubNoExactSeriesNotice = riskhubNoExactSeriesNoticeText(explicitNotice || unavailableMessage);
  if (riskhubNoExactSeriesNotice) return riskhubNoExactSeriesNotice;
  if (unavailableNotice) return unavailableNotice;
  if (explicitNotice) return explicitNotice;
  return targetNoTradeSymbol(...records) ? NO_TRADE_SYMBOL_NOTICE : '';
}

function targetNoTradeSymbol(...records: Array<Record<string, unknown>>) {
  return records.some((record) => {
    const dimensions = asRecord(record.dimensions);
    return (
      booleanValue(record.skip_time_decay) ||
      booleanValue(record.no_trade_symbol) ||
      booleanValue(record.overview_symbol_missing) ||
      booleanValue(dimensions.overview_symbol_missing)
    );
  });
}

function targetSymbolUnavailable(...records: Array<Record<string, unknown>>) {
  return records.some((record) => {
    const dimensions = asRecord(record.dimensions);
    return (
      booleanValue(record.symbol_unavailable) ||
      booleanValue(dimensions.symbol_unavailable) ||
      Boolean(symbolUnavailableNotice(record.notice)) ||
      Boolean(symbolUnavailableNotice(record.error_message))
    );
  });
}

function symbolUnavailableNotice(value: unknown) {
  const text = optionalText(value);
  if (!text) return '';
  const match = text.match(/Safurisk symbol\s+([^\s]+)\s+is not available/i) || text.match(/^([A-Z0-9._-]+)\s+is not available$/i);
  if (!match) return '';
  return `${match[1].toUpperCase()} is not available`;
}

function riskhubNoExactSeriesNoticeText(value: unknown) {
  const text = optionalText(value);
  return text.toLowerCase().includes(RISKHUB_NO_EXACT_SERIES_ERROR) ? RISKHUB_NO_EXACT_SERIES_NOTICE : '';
}

function isSymbolUnavailableNotice(value: unknown) {
  return Boolean(symbolUnavailableNotice(value));
}

function isRiskhubNoExactSeriesNotice(value: unknown) {
  return Boolean(riskhubNoExactSeriesNoticeText(value));
}

function displaySymbol(value: unknown) {
  const text = optionalText(value);
  return text && text !== NO_TRADE_SYMBOL_PLACEHOLDER ? text : '-';
}

function firstText(...values: unknown[]) {
  return optionalText(...values) || '-';
}

function optionalText(...values: unknown[]) {
  const value = values.find(isMeaningfulText);
  return value === undefined ? '' : String(value).trim();
}

function isMeaningfulText(value: unknown) {
  const text = String(value ?? '').trim();
  return Boolean(text && text !== '-' && !['null', 'none', 'nan', 'n/a', 'na'].includes(text.toLowerCase()));
}

function booleanValue(value: unknown) {
  if (value === true || value === 1) return true;
  const text = String(value ?? '').trim().toLowerCase();
  return text === 'true' || text === '1' || text === 'yes';
}

function flagText(flags: unknown) {
  return Array.isArray(flags) && flags.length ? flags.map(String).join(', ') : '-';
}

async function downloadCurrentTimeDecayReport({
  run,
  report,
  rows,
  highlights,
}: {
  run: MonitorRun;
  report: TestReport;
  rows: LoginReportRow[];
  highlights: string[];
}) {
  const html = buildStandaloneTimeDecayReportHtml({ run, report, rows, highlights });
  return saveHtmlText(timeDecayReportDownloadFilename(report, run), html);
}

function timeDecayReportDownloadFilename(report: TestReport, run: MonitorRun) {
  const position = timeDecayReportPositionFilenamePart(report.position);
  return `time-decay-${position}-report-${safeFilename(run.id)}.html`;
}

function timeDecayReportPositionFilenamePart(value: unknown) {
  const text = optionalText(value).toLowerCase();
  return (
    text
      .replace(/\s*\/\s*/g, '-')
      .replace(/\s+/g, '-')
      .replace(/[^a-z0-9&_-]+/g, '-')
      .replace(/-+/g, '-')
      .replace(/^-|-$/g, '') || 'unknown'
  );
}

function buildStandaloneTimeDecayReportHtml({
  run,
  rows,
}: {
  run: MonitorRun;
  report: TestReport;
  rows: LoginReportRow[];
  highlights: string[];
}) {
  const page = document.querySelector('.basic-page');
  if (!page) {
    throw new Error('当前页面没有可下载的 Time Decay 报告');
  }
  const clone = page.cloneNode(true) as HTMLElement;
  const actionBar = clone.querySelector('.basic-header-actions');
  actionBar?.remove();
  hydrateClonedReportTables(clone, rows);

  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Time Decay Report - ${escapeHtml(run.id)}</title>
  <style>
    ${collectCurrentPageCss()}
    body { margin: 0; background: #f6f8fb; color: #172033; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; }
    .export-page { max-width: 1320px; margin: 0 auto; padding: 28px; }
    .export-page .basic-page { width: 100%; }
    .export-page .static-export-table-wrap { padding: 0; }
    .export-page .static-export-table .ant-table-cell { vertical-align: top; }
    .export-page .static-export-pagination { padding: 12px 18px 16px; }
    .export-page .static-export-pagination .ant-pagination-total-text { color: #667386; font-size: 12px; font-weight: 720; }
  </style>
</head>
<body>
  <main class="export-page">${clone.outerHTML}</main>
  ${staticAntPaginationScript()}
</body>
  </html>`;
}

function hydrateClonedReportTables(clone: HTMLElement, rows: LoginReportRow[]) {
  const testCasesPanel = Array.from(clone.querySelectorAll('.allure-panel')).find((panel) =>
    panel.querySelector('.allure-panel-head h3')?.textContent?.trim() === 'Test Cases',
  );
  const tableWrap = testCasesPanel?.querySelector('.table-wrap');
  if (tableWrap) {
    tableWrap.innerHTML = buildStaticAntTestCasesTable(rows);
  }
}

function buildStaticAntTestCasesTable(rows: LoginReportRow[]) {
  const caseRows = [...rows].sort(compareReportCaseRows);
  const loginSymbolMeta = buildLoginSymbolMeta(caseRows);
  const position = caseRows[0]?.position || '';
  return `<div class="ant-table-wrapper css-dev-only-do-not-override-cjhjdd">
    <div class="ant-spin-nested-loading css-dev-only-do-not-override-cjhjdd">
      <div class="ant-spin-container">
        <div class="ant-table css-dev-only-do-not-override-cjhjdd static-export-table">
          <div class="ant-table-container">
            <div class="ant-table-content">
              <table style="table-layout: fixed; width: 100%;" data-static-paginated-table="time-decay-cases" data-page-size="12">
                <colgroup>
                  <col style="width: 86px" />
                  <col style="width: 142px" />
                  <col style="width: 88px" />
                  <col style="width: 102px" />
                  <col style="width: 116px" />
                  <col style="width: 84px" />
                  <col style="width: 92px" />
                  <col style="width: 76px" />
                  <col style="width: 64px" />
                  <col style="width: 100px" />
                  <col style="width: 78px" />
                  <col style="width: 150px" />
                  <col style="width: 120px" />
                </colgroup>
                <thead class="ant-table-thead">
                  <tr>
                    <th class="ant-table-cell" scope="col">测试结果</th>
                    <th class="ant-table-cell" scope="col">Login / Symbol</th>
                    <th class="ant-table-cell" scope="col">Position</th>
                    <th class="ant-table-cell" scope="col">Symbol 标志</th>
                    <th class="ant-table-cell" scope="col" style="text-align: right;">最大偏差 / X轴时间</th>
                    <th class="ant-table-cell" scope="col" style="text-align: right;">${escapeHtml(systemValueLabel('Safu', position))}</th>
                    <th class="ant-table-cell" scope="col" style="text-align: right;">${escapeHtml(systemValueLabel('RiskHub', position))}</th>
                    <th class="ant-table-cell" scope="col" style="text-align: right;">P95偏差</th>
                    <th class="ant-table-cell" scope="col" style="text-align: right;">缺失点</th>
                    <th class="ant-table-cell" scope="col">覆盖时间</th>
                    <th class="ant-table-cell" scope="col">URL</th>
                    <th class="ant-table-cell" scope="col">结论</th>
                    <th class="ant-table-cell" scope="col">提示</th>
                  </tr>
                </thead>
                <tbody class="ant-table-tbody">
                  ${caseRows.map((row) => staticAntCaseRow(row, loginSymbolMeta.get(row.key))).join('')}
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <ul class="ant-pagination ant-table-pagination ant-table-pagination-right css-dev-only-do-not-override-cjhjdd static-export-pagination" data-static-pager-for="time-decay-cases"></ul>
      </div>
    </div>
  </div>`;
}

function staticAntCaseRow(row: LoginReportRow, meta?: LoginSymbolMeta) {
  const detailRow = row.overThresholdDetails.length
    ? `<tr class="ant-table-expanded-row static-threshold-expand-row">
        <td class="ant-table-cell" colspan="13">${staticThresholdDetails(row)}</td>
      </tr>`
    : '';
  return `<tr class="ant-table-row ant-table-row-level-0" data-row-key="${escapeAttribute(row.key)}">
    <td class="ant-table-cell">${staticStatus(row.status)}</td>
    <td class="ant-table-cell"><div class="report-login-cell"><strong>${escapeHtml(row.login)}</strong><span>${escapeHtml(row.symbol)} · ${escapeHtml(row.position)}</span></div></td>
    <td class="ant-table-cell">${escapeHtml(row.position)}</td>
    <td class="ant-table-cell">${staticSymbolFlag(row, meta)}</td>
    <td class="ant-table-cell" style="text-align: right;">${staticMaxDiffCell(row)}</td>
    <td class="ant-table-cell" style="text-align: right;">${escapeHtml(number4Cell(row.worstSafurisk))}</td>
    <td class="ant-table-cell" style="text-align: right;">${escapeHtml(number4Cell(row.worstRiskhub))}</td>
    <td class="ant-table-cell" style="text-align: right;">${escapeHtml(number2Cell(row.p95AbsDiff))}</td>
    <td class="ant-table-cell" style="text-align: right;">${escapeHtml(row.missingPoints)}</td>
    <td class="ant-table-cell">${escapeHtml(row.coverage)}</td>
    <td class="ant-table-cell">${staticUrlLinks(row)}</td>
    <td class="ant-table-cell">${escapeHtml(row.conclusion)}</td>
    <td class="ant-table-cell">${escapeHtml(row.notice || row.errorMessage || '-')}</td>
  </tr>${detailRow}`;
}

function staticAntPaginationScript() {
  return `<script>
(function () {
  function setupTable(table) {
    var id = table.getAttribute('data-static-paginated-table');
    var tbody = table.tBodies && table.tBodies[0];
    if (!id || !tbody) return;
    var physicalRows = Array.prototype.slice.call(tbody.rows);
    var rows = [];
    physicalRows.forEach(function (row) {
      if (row.classList.contains('static-threshold-expand-row') && rows.length) {
        rows[rows.length - 1].push(row);
      } else {
        rows.push([row]);
      }
    });
    var pageSize = parseInt(table.getAttribute('data-page-size') || '12', 10);
    if (!Number.isFinite(pageSize) || pageSize <= 0) pageSize = 12;
    var pager = document.querySelector('[data-static-pager-for="' + id + '"]');
    if (!pager) return;
    var currentPage = 1;
    var pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

    function pageList() {
      var output = [];
      var start = Math.max(1, currentPage - 2);
      var end = Math.min(pageCount, currentPage + 2);
      if (start > 1) output.push(1);
      if (start > 2) output.push('...');
      for (var page = start; page <= end; page += 1) output.push(page);
      if (end < pageCount - 1) output.push('...');
      if (end < pageCount) output.push(pageCount);
      return output;
    }

    function pageItem(label, page, disabled, active, kind) {
      var li = document.createElement('li');
      li.title = String(label);
      li.tabIndex = disabled ? -1 : 0;
      li.setAttribute('aria-disabled', disabled ? 'true' : 'false');
      if (kind === 'prev') li.className = 'ant-pagination-prev' + (disabled ? ' ant-pagination-disabled' : '');
      else if (kind === 'next') li.className = 'ant-pagination-next' + (disabled ? ' ant-pagination-disabled' : '');
      else li.className = 'ant-pagination-item ant-pagination-item-' + page + (active ? ' ant-pagination-item-active' : '');

      var button = document.createElement(kind === 'page' ? 'a' : 'button');
      if (kind !== 'page') {
        button.type = 'button';
        button.className = 'ant-pagination-item-link';
        button.disabled = disabled;
      } else {
        button.rel = 'nofollow';
      }
      button.textContent = String(label);
      button.addEventListener('click', function () {
        if (disabled) return;
        currentPage = page;
        render();
      });
      li.appendChild(button);
      return li;
    }

    function renderPager() {
      pager.innerHTML = '';
      var total = document.createElement('li');
      total.className = 'ant-pagination-total-text';
      total.textContent = '共 ' + rows.length + ' 条，每页 ' + pageSize + ' 条';
      pager.appendChild(total);
      pager.appendChild(pageItem('上一页', Math.max(1, currentPage - 1), currentPage === 1, false, 'prev'));
      pageList().forEach(function (page) {
        if (page === '...') {
          var dot = document.createElement('li');
          dot.className = 'ant-pagination-jump-next ant-pagination-disabled';
          dot.textContent = '...';
          pager.appendChild(dot);
          return;
        }
        pager.appendChild(pageItem(String(page), page, false, page === currentPage, 'page'));
      });
      pager.appendChild(pageItem('下一页', Math.min(pageCount, currentPage + 1), currentPage === pageCount, false, 'next'));
    }

    function render() {
      pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
      if (currentPage > pageCount) currentPage = pageCount;
      var start = (currentPage - 1) * pageSize;
      var end = start + pageSize;
      rows.forEach(function (group, index) {
        group.forEach(function (row) {
          row.style.display = index >= start && index < end ? '' : 'none';
        });
      });
      renderPager();
    }

    render();
  }

  document.querySelectorAll('[data-static-paginated-table]').forEach(setupTable);
}());
</script>`;
}

function staticInfo(label: string, value: unknown) {
  return `<div class="basic-info-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function staticMetric(label: string, value: unknown, caption: string) {
  return `<div class="static-metric"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong><small>${escapeHtml(caption)}</small></div>`;
}

function staticMaxDiffCell(row: LoginReportRow) {
  return `<div class="report-login-cell report-max-diff-cell"><strong>${escapeHtml(number2Cell(row.maxAbsDiff))}</strong><span>X轴 ${escapeHtml(row.worstTime || '-')}</span></div>`;
}

function staticThresholdDetails(row: LoginReportRow) {
  if (!row.overThresholdDetails.length) return '-';
  return `<details class="static-threshold-details">
    <summary>超阈值 ${escapeHtml(row.overThresholdDetails.length)} 个</summary>
    <div>${row.overThresholdDetails.map((item) => `<p>${escapeHtml(item)}</p>`).join('')}</div>
  </details>`;
}

function staticStatus(status: unknown) {
  const normalized = String(status || 'UNKNOWN').toUpperCase();
  const className = normalized === 'PASS' ? 'success' : normalized === 'WARN' ? 'warning' : normalized === 'ERROR' ? 'volcano' : normalized === 'FAIL' ? 'error' : 'default';
  return `<span class="ant-tag ant-tag-${className} status-badge status-badge-${escapeAttribute(normalized.toLowerCase())}">${escapeHtml(normalized)}</span>`;
}

function staticFailureCards(rows: LoginReportRow[]) {
  if (!rows.length) return '';
  return `<div class="static-failure-list">${rows
    .map(
      (row) => `<div class="static-failure-item">
        <div><strong>${escapeHtml(row.login)} / ${escapeHtml(row.symbol)}</strong><span>${escapeHtml(row.conclusion)}</span></div>
        <div><small>max</small><b>${escapeHtml(number2Cell(row.maxAbsDiff))}</b><small>X轴 ${escapeHtml(row.worstTime || '-')}</small></div>
      </div>`,
    )
    .join('')}</div>`;
}

function staticCaseRow(row: LoginReportRow, meta?: LoginSymbolMeta) {
  return `<tr>
    <td>${staticStatus(row.status)}</td>
    <td><div class="report-login-cell"><strong>${escapeHtml(row.login)}</strong><span>${escapeHtml(row.symbol)} · ${escapeHtml(row.position)}</span></div></td>
    <td>${escapeHtml(row.position)}</td>
    <td>${staticSymbolFlag(row, meta)}</td>
    <td class="num">${staticMaxDiffCell(row)}</td>
    <td class="num">${escapeHtml(number4Cell(row.worstSafurisk))}</td>
    <td class="num">${escapeHtml(number4Cell(row.worstRiskhub))}</td>
    <td class="num">${escapeHtml(number2Cell(row.p95AbsDiff))}</td>
    <td class="num">${escapeHtml(row.missingPoints)}</td>
    <td>${escapeHtml(row.coverage)}</td>
    <td>${staticUrlLinks(row)}</td>
    <td>${escapeHtml(row.conclusion)}</td>
    <td class="static-note">${escapeHtml(row.notice || row.errorMessage || '-')}</td>
  </tr>`;
}

function staticFailureRow(row: LoginReportRow) {
  return `<tr>
    <td>${escapeHtml(row.login)}</td>
    <td>${escapeHtml(row.symbol)}</td>
    <td>${staticStatus(row.status)}</td>
    <td class="num">${staticMaxDiffCell(row)}</td>
    <td class="num">${escapeHtml(row.missingPoints)}</td>
    <td>${escapeHtml(row.errorMessage || row.notice || row.conclusion)}</td>
  </tr>`;
}

function staticSymbolFlag(row: LoginReportRow, meta?: LoginSymbolMeta) {
  const isMulti = Boolean(meta && meta.count > 1);
  const text = isMulti ? `多 symbol ${meta?.index ?? 1}/${meta?.count ?? 1}` : '单 symbol';
  const className = isMulti ? 'symbol-case-flag symbol-case-flag-multi' : 'symbol-case-flag symbol-case-flag-single';
  return `<span class="${className}">${escapeHtml(text)}</span>`;
}

function staticUrlLinks(row: LoginReportRow) {
  return `<div class="static-links">
    <a href="${escapeAttribute(row.safuriskUrl)}" target="_blank" rel="noreferrer">Safu</a>
    <a href="${escapeAttribute(row.riskhubUrl)}" target="_blank" rel="noreferrer">RiskHub</a>
  </div>`;
}

function staticPaginationScript() {
  return `<script>
(function () {
  function setupTable(table) {
    var id = table.getAttribute('data-paginated-table');
    var tbody = table.tBodies && table.tBodies[0];
    if (!id || !tbody) return;
    var rows = Array.prototype.slice.call(tbody.rows);
    var pageSize = parseInt(table.getAttribute('data-page-size') || '12', 10);
    if (!Number.isFinite(pageSize) || pageSize <= 0) pageSize = 12;
    var pager = document.querySelector('[data-pager-for="' + id + '"]');
    var info = document.querySelector('[data-page-info-for="' + id + '"]');
    if (!pager || !info) return;
    var currentPage = 1;
    var pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

    function makeButton(label, page, disabled, active) {
      var button = document.createElement('button');
      button.type = 'button';
      button.textContent = label;
      button.disabled = Boolean(disabled);
      if (active) button.className = 'active';
      button.addEventListener('click', function () {
        currentPage = page;
        render();
      });
      return button;
    }

    function pages() {
      var output = [];
      var start = Math.max(1, currentPage - 2);
      var end = Math.min(pageCount, currentPage + 2);
      if (start > 1) output.push(1);
      if (start > 2) output.push('...');
      for (var page = start; page <= end; page += 1) output.push(page);
      if (end < pageCount - 1) output.push('...');
      if (end < pageCount) output.push(pageCount);
      return output;
    }

    function renderPager() {
      pager.innerHTML = '';
      pager.appendChild(makeButton('上一页', Math.max(1, currentPage - 1), currentPage === 1, false));
      pages().forEach(function (page) {
        if (page === '...') {
          var dot = document.createElement('span');
          dot.textContent = '...';
          pager.appendChild(dot);
          return;
        }
        pager.appendChild(makeButton(String(page), page, false, page === currentPage));
      });
      pager.appendChild(makeButton('下一页', Math.min(pageCount, currentPage + 1), currentPage === pageCount, false));
    }

    function render() {
      pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
      if (currentPage > pageCount) currentPage = pageCount;
      var start = (currentPage - 1) * pageSize;
      var end = start + pageSize;
      rows.forEach(function (row, index) {
        row.style.display = index >= start && index < end ? '' : 'none';
      });
      var from = rows.length ? start + 1 : 0;
      var to = Math.min(end, rows.length);
      info.textContent = '共 ' + rows.length + ' 条，每页 ' + pageSize + ' 条，当前 ' + from + '-' + to + ' 条';
      renderPager();
    }

    render();
  }

  document.querySelectorAll('[data-paginated-table]').forEach(setupTable);
}());
</script>`;
}

function collectCurrentPageCss() {
  const css: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      const rules = Array.from(sheet.cssRules || []);
      css.push(rules.map((rule) => rule.cssText).join('\n'));
    } catch {
      // Cross-origin stylesheets are skipped; the app's bundled CSS is same-origin and inlined above.
    }
  }
  return css.join('\n');
}

function escapeHtml(value: unknown) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function escapeAttribute(value: unknown) {
  return escapeHtml(value);
}

function safeFilename(value: unknown) {
  return String(value || 'latest').replace(/[^a-zA-Z0-9_-]+/g, '_').slice(0, 120) || 'latest';
}

function normalizeFlags(flags: unknown) {
  return Array.isArray(flags) ? flags.map(String) : [];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return value as Record<string, unknown>;
}

function arrayFrom(value: unknown): Array<Record<string, unknown>> {
  return Array.isArray(value) ? value as Array<Record<string, unknown>> : [];
}
