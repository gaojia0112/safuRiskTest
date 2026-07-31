import type {
  AutomationDefinition,
  AutomationExecution,
  AutomationPreview,
  ActiveTradersRun,
  CompareRuleDefinition,
  CompareRulePreview,
  ComparisonDetail,
  DashboardSummary,
  DataSourceDefinition,
  Finding,
  Incident,
  LocalReport,
  MetricDefinition,
  MetricProfile,
  Monitor,
  MonitorRun,
  MonitorTargets,
  ReportSnapshot,
  SafuAlterRun,
  SafuOverviewRun,
  SafuTradeRecordsRun,
  TargetInventoryOverview,
  TimeDecayRiskhubJson,
  WatchListAutomationRun,
  RateLimitScenario,
  RateLimitSecurityRun,
} from './types';

export type SaveReportResponse = {
  local_report: LocalReport;
  local_report_url: string;
  download_url: string;
};

export type RunMonitorPayload = {
  start_date?: string;
  end_date?: string;
  position_mode?: string;
  manual_logins?: string[];
  overview_source?: string;
  target_source_page?: string;
  overview_symbol_category?: string;
  overview_symbols?: string[];
  target_limit?: number;
  target_offset?: number;
};

export type MonitorTargetsParams = Pick<
  RunMonitorPayload,
  | 'start_date'
  | 'end_date'
  | 'overview_source'
  | 'target_source_page'
  | 'overview_symbol_category'
  | 'overview_symbols'
  | 'target_limit'
  | 'target_offset'
>;

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { 'content-type': 'application/json' },
    ...init,
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || response.statusText);
  }
  return response.json() as Promise<T>;
}

export const api = {
  dashboard: () => request<DashboardSummary>('/api/dashboard/summary'),
  metrics: () => request<MetricDefinition[]>('/api/catalog/metrics'),
  metricProfile: (id: string) => request<MetricProfile>(`/api/catalog/metrics/${id}/profile`),
  saveMetric: (payload: MetricDefinition) =>
    request<MetricDefinition>('/api/catalog/metrics', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  dataSources: () => request<DataSourceDefinition[]>('/api/catalog/data-sources'),
  saveDataSource: (payload: DataSourceDefinition) =>
    request<DataSourceDefinition>('/api/catalog/data-sources', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  compareRules: () => request<CompareRuleDefinition[]>('/api/catalog/compare-rules'),
  previewCompareRule: (id: string) =>
    request<CompareRulePreview>(`/api/catalog/compare-rules/${id}/preview`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  saveCompareRule: (payload: CompareRuleDefinition) =>
    request<CompareRuleDefinition>('/api/catalog/compare-rules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  automations: () => request<AutomationDefinition[]>('/api/automations'),
  saveAutomation: (payload: AutomationDefinition) =>
    request<AutomationDefinition>('/api/automations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  automationExecutions: () => request<AutomationExecution[]>('/api/automations/executions'),
  previewAutomation: (id: string, runId?: string) =>
    request<AutomationPreview>(`/api/automations/${id}/preview`, {
      method: 'POST',
      body: JSON.stringify(runId ? { run_id: runId } : {}),
    }),
  reports: () => request<ReportSnapshot[]>('/api/reports/snapshots'),
  generateReport: (runId: string) =>
    request<ReportSnapshot>(`/api/reports/snapshots/from-run/${runId}`, {
      method: 'POST',
    }),
  monitors: () => request<Monitor[]>('/api/monitors'),
  saveMonitor: (payload: Monitor) =>
    request<Monitor>('/api/monitors', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  monitor: (id: string) => request<Monitor>(`/api/monitors/${id}`),
  monitorTargets: (id: string, params?: MonitorTargetsParams) =>
    request<MonitorTargets>(`/api/monitors/${id}/targets${queryString(params)}`),
  targetOverview: () => request<TargetInventoryOverview>('/api/targets/overview'),
  runMonitor: (id: string, payload?: RunMonitorPayload) =>
    request<MonitorRun>(`/api/monitors/${id}/run`, {
      method: 'POST',
      body: JSON.stringify({ trigger: 'manual', ...(payload ?? {}) }),
    }),
  runs: () => request<MonitorRun[]>('/api/runs'),
  run: (id: string) => request<MonitorRun>(`/api/runs/${id}`),
  findings: (runId: string) => request<Finding[]>(`/api/runs/${runId}/findings`),
  details: (runId: string) => request<ComparisonDetail[]>(`/api/runs/${runId}/details`),
  timeDecayRiskhubJson: (runId: string, targetId: string) =>
    request<TimeDecayRiskhubJson>(
      `/api/runs/${encodeURIComponent(runId)}/time-decay/riskhub-json?target_id=${encodeURIComponent(targetId)}`,
    ),
  timeDecaySafuriskJson: (runId: string, targetId: string) =>
    request<TimeDecayRiskhubJson>(
      `/api/runs/${encodeURIComponent(runId)}/time-decay/safurisk-json?target_id=${encodeURIComponent(targetId)}`,
    ),
  incidents: () => request<Incident[]>('/api/incidents'),
  ackIncident: (id: string) => request<Incident>(`/api/incidents/${id}/ack`, { method: 'POST' }),
  resolveIncident: (id: string) => request<Incident>(`/api/incidents/${id}/resolve`, { method: 'POST' }),
  suppressIncident: (id: string) => request<Incident>(`/api/incidents/${id}/suppress`, { method: 'POST' }),
  reopenIncident: (id: string) => request<Incident>(`/api/incidents/${id}/reopen`, { method: 'POST' }),
  schemaDefinitions: () => request<Array<Record<string, unknown>>>('/api/schema-definitions'),
  runSafuAlter: (statuses: string[]) =>
    request<SafuAlterRun>('/api/safu-alter/run', {
      method: 'POST',
      body: JSON.stringify({ statuses }),
    }),
  saveSafuAlterReport: (payload: SafuAlterRun) =>
    request<SaveReportResponse>('/api/safu-alter/report/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runSafuTradeRecords: () =>
    request<SafuTradeRecordsRun>('/api/safu-alter/trade-records/run', {
      method: 'POST',
      body: JSON.stringify({ status: 'monitoring' }),
    }),
  saveSafuTradeRecordsReport: (payload: SafuTradeRecordsRun) =>
    request<SaveReportResponse>('/api/safu-alter/trade-records/report/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runActiveTraders: (limit = 100) =>
    request<ActiveTradersRun>('/api/active-traders/run', {
      method: 'POST',
      body: JSON.stringify({ limit }),
    }),
  saveActiveTradersReport: (payload: ActiveTradersRun) =>
    request<SaveReportResponse>('/api/active-traders/report/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runSafuOverview: (timeoutSeconds = 25, sourceFilter = 'ALL', groupBy: string[] = ['coreSym', 'source']) =>
    request<SafuOverviewRun>('/api/safu-overview/run', {
      method: 'POST',
      body: JSON.stringify({ timeout_seconds: timeoutSeconds, source_filter: sourceFilter, group_by: groupBy }),
    }),
  saveSafuOverviewReport: (payload: SafuOverviewRun) =>
    request<SaveReportResponse>('/api/safu-overview/report/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runWatchListAutomation: (count: number, namePrefix: string, runLifecycleTests = false) =>
    request<WatchListAutomationRun>('/api/watch-list/run', {
      method: 'POST',
      body: JSON.stringify({ count, name_prefix: namePrefix, run_lifecycle_tests: runLifecycleTests }),
    }),
  inspectWatchListReportFilters: () =>
    request<WatchListAutomationRun>('/api/watch-list/inspect-report-filters', {
      method: 'POST',
    }),
  runRateLimitSecurity: (scenario: RateLimitScenario) =>
    request<RateLimitSecurityRun>('/api/security/rate-limit/run', {
      method: 'POST',
      body: JSON.stringify({ scenario, confirmed: true }),
    }),
  saveTimeDecayReport: (runId?: string) =>
    request<SaveReportResponse>('/api/time-decay/report/save', {
      method: 'POST',
      body: JSON.stringify(runId ? { run_id: runId } : {}),
    }),
  exportTimeDecayLoginReport: (payload: Record<string, unknown>) =>
    request<{ filename: string; downloadUrl: string }>('/api/exports/time-decay-login-report', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

function queryString(params?: Record<string, unknown>) {
  if (!params) return '';
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    if (Array.isArray(value)) {
      value.forEach((item) => {
        if (item !== undefined && item !== null && item !== '') query.append(key, String(item));
      });
      return;
    }
    query.set(key, String(value));
  });
  const text = query.toString();
  return text ? `?${text}` : '';
}
