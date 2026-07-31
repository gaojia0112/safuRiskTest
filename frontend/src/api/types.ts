export type Status = 'PASS' | 'WARN' | 'FAIL' | 'ERROR' | 'UNKNOWN' | 'RUNNING';

export interface Monitor {
  id: string;
  name: string;
  title: string;
  domain: string;
  monitor_type: string;
  enabled: boolean;
  status: Status;
  owner: string;
  tags: string[];
  schema_definition: Record<string, unknown>;
  compare_rule: Record<string, unknown>;
  alert_policy: Record<string, unknown>;
  targets: Array<Record<string, unknown>>;
  created_at: string;
  updated_at: string;
}

export interface DataSourceDefinition {
  id: string;
  name: string;
  system: string;
  source_type: string;
  environment: string;
  status: string;
  owner: string;
  credential_ref: string | null;
  endpoint: string | null;
  config: Record<string, unknown>;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface CompareRuleDefinition {
  id: string;
  name: string;
  rule_type: string;
  description: string;
  config: Record<string, unknown>;
  severity_policy: Record<string, unknown>;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface MetricDefinition {
  id: string;
  name: string;
  title: string;
  domain: string;
  metric_type: string;
  unit: string;
  status: string;
  owner: string;
  description: string;
  dimensions: string[] | Record<string, unknown>;
  datasets: Array<Record<string, unknown>> | Record<string, unknown>;
  compare_rule_ids: string[] | Record<string, unknown>;
  monitor_ids: string[] | Record<string, unknown>;
  report_config: Record<string, unknown>;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface ReportSnapshot {
  id: string;
  metric_id: string;
  monitor_id: string;
  run_id: string;
  title: string;
  status: string;
  report_type: string;
  summary: Record<string, unknown>;
  dimensions: Record<string, unknown>;
  artifacts: Array<Record<string, unknown>>;
  created_at: string;
}

export interface MonitorRun {
  id: string;
  monitor_id: string;
  status: Status;
  trigger: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  total_targets: number;
  pass_targets: number;
  warn_targets: number;
  fail_targets: number;
  error_targets: number;
  max_abs_diff: number | null;
  abnormal_points: number;
  missing_points: number;
  summary: Record<string, unknown>;
  error_message: string | null;
}

export interface Finding {
  id: string;
  run_id: string;
  monitor_id: string;
  target_id: string;
  severity: string;
  status: string;
  finding_type: string;
  title: string;
  message: string;
  time_value: number | null;
  left_value: number | null;
  right_value: number | null;
  diff: number | null;
  abs_diff: number | null;
  flags: string[];
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface ComparisonDetail {
  id: string;
  run_id: string;
  monitor_id: string;
  target_id: string;
  time_value: number | null;
  left_value: number | null;
  right_value: number | null;
  diff: number | null;
  abs_diff: number | null;
  status: string;
  severity: string;
  flags: string[];
  created_at: string;
}

export interface TimeDecayRiskhubJson {
  run_id: string;
  target_id: string;
  system?: string;
  artifact: string;
  payload: unknown;
}

export type TimeDecaySystemJson = TimeDecayRiskhubJson;

export interface Incident {
  id: string;
  monitor_id: string;
  run_id: string;
  target_id: string | null;
  severity: string;
  status: string;
  title: string;
  message: string;
  dedup_key: string;
  created_at: string;
  updated_at: string;
}

export interface SafuAlterDiff {
  case_id: number | string;
  field: string;
  api: unknown;
  db: unknown;
  message: string;
}

export interface SafuAlterFieldResult {
  field: string;
  api: unknown;
  db: unknown;
  result: 'PASS' | 'FAIL';
  message: string;
}

export interface SafuAlterCaseResult {
  status: string;
  case_id: number | string;
  result: 'PASS' | 'FAIL';
  diff_count: number;
  row_diff_count?: number;
  diff_fields?: string[];
  fields?: SafuAlterFieldResult[];
  diffs?: SafuAlterDiff[];
  message: string;
}

export interface SafuAlterStatusResult {
  status: string;
  result: 'PASS' | 'FAIL';
  api_count: number;
  db_count: number;
  diff_count: number;
  cases?: SafuAlterCaseResult[];
  diffs: SafuAlterDiff[];
}

export interface SafuAlterRun {
  run_id: string;
  module: string;
  status: 'PASS' | 'FAIL';
  started_at: string;
  finished_at: string;
  duration_ms: number;
  api_url: string;
  db_label: string;
  total_api_rows: number;
  total_db_rows: number;
  total_diff_rows: number;
  compare_fields: string[];
  statuses: SafuAlterStatusResult[];
  local_report?: LocalReport;
  local_report_url?: string;
}

export interface SafuTradeDiff {
  trade: number | null;
  field: string;
  api: unknown;
  db: unknown;
  message: string;
}

export interface SafuMt4Trade {
  ticket: number | null;
  login: number | null;
  symbol: string;
  volume_lots: number | null;
  open_time: string | null;
  open_price: number | null;
  sl: number | null;
  tp: number | null;
  close_time: string | null;
  close_price: number | null;
  reason: number | null;
  commission: number | null;
  swaps: number | null;
  profit: number | null;
  comment: string;
  hold_minutes: number | null;
}

export interface SafuTradeCompareRow {
  trade: number | null;
  result: 'PASS' | 'FAIL';
  api: SafuMt4Trade | null;
  db: SafuMt4Trade | null;
  diffs: SafuTradeDiff[];
}

export interface SafuTradeRecordRow {
  key: string;
  case_id: number | null;
  case_ids: number[];
  login: number | null;
  mt: number | null;
  source: string;
  db_source?: string;
  symbol: string;
  symbols: string[];
  order_no: string;
  rule_code: string;
  rule_name: string;
  title: string;
  case_key: string;
  last_trigger_at: string;
  trigger_count: number | null;
  api_close_lots: number | null;
  api_position_lots: number | null;
  api_avg_hold_minutes: number | null;
  api_trade_count: number;
  db_trade_count: number;
  matched_trade_count: number;
  missing_db_count: number;
  missing_api_count: number;
  db_symbol_trade_count: number;
  db_symbol_lots: number | null;
  db_ticket_lots: number | null;
  db_avg_hold_minutes: number | null;
  result: 'PASS' | 'FAIL';
  message: string;
  compare_diffs: SafuTradeDiff[];
  trades: SafuTradeCompareRow[];
  summary: string;
}

export interface SafuTradeRecordsRun {
  run_id: string;
  module: string;
  status: 'PASS' | 'FAIL';
  started_at: string;
  finished_at: string;
  duration_ms: number;
  api_url: string;
  status_filter: string;
  source_filter: string;
  db_source: string;
  trade_window?: {
    close_time_from: string;
    close_time_condition: string;
    api_start_date?: string;
    api_end_date?: string;
  };
  total_api_cases: number;
  target_cases: number;
  target_accounts: number;
  skipped_non_mt4: number;
  skipped_unsupported_mt?: number;
  pass_rows: number;
  fail_rows: number;
  total_api_trade_rows: number;
  total_trade_rows: number;
  rows: SafuTradeRecordRow[];
  failures: SafuTradeRecordRow[];
  local_report?: LocalReport;
  local_report_url?: string;
}

export interface LocalReport {
  type: string;
  filename?: string;
  path: string;
  latest_path: string;
  latest_json_path: string;
}

export interface ActiveTraderRow {
  key: string;
  index: number;
  login: number;
  api_name: string;
  api_group: string;
  mt_server: number | null;
  candidate_mt_servers: number[];
  account_mt_server: number | null;
  user_mt_server: number | null;
  checked_account_tables: string[];
  checked_user_tables: string[];
  account_table: string;
  account_found: boolean;
  user_table: string;
  user_found: boolean;
  safu_account_name: string;
  safu_group: string;
  safu_account_leverage: number | null;
  safu_profit: number | null;
  leverage: number | null;
  register_date: string | null;
  last_trade_date: string | null;
  country: string;
  crm_found: boolean;
  crm_account_name: string;
  crm_deposit_group: number | null;
  crm_leverage: number | null;
  crm_register: string | null;
  crm_profit: number | null;
  crm_mt_server_id: number | null;
  crm_mt_group_name: string;
  compare_diffs: Array<{
    field: string;
    safu: string | number | null;
    crm: string | number | null;
  }>;
  company_pnl: number | null;
  unrealised_eod: number | null;
  realised_eod: number | null;
  market_volume_usd: number | null;
  unrealised_mt: number | null;
  realised_mt: number | null;
  result: 'PASS' | 'FAIL';
  message: string;
}

export interface ActiveTradersRun {
  run_id: string;
  module: string;
  status: 'PASS' | 'FAIL';
  started_at: string;
  finished_at: string;
  duration_ms: number;
  api_url: string;
  request: {
    type: string;
    limit: number;
    group_by: string[];
  };
  data_source: string;
  total_rows: number;
  pass_rows: number;
  fail_rows: number;
  group_count: number;
  mt_server_count: number;
  rows: ActiveTraderRow[];
  failures: ActiveTraderRow[];
  local_report?: LocalReport;
  local_report_url?: string;
}

export interface SafuOverviewDiff {
  field: string;
  label: string;
  safu: number | string | null;
  db: number | string | null;
  diff: number | null;
  raw_diff?: number | null;
  db_comparison_value?: number | null;
  comparison_mode?: 'direct' | 'inverse_sign' | 'absolute_value';
  tolerance: number | null;
  tolerance_mode?: 'absolute' | 'relative';
  tolerance_ratio?: number | null;
  message: string;
}

export interface SafuOverviewMetrics {
  symbol: string;
  source?: string;
  source_key?: string;
  row_count?: number;
  net_lots: number;
  long_lots: number;
  short_lots: number;
  net_volume: number;
  market_volume_usd: number | null;
  last_quote: number | null;
  close_lots: number | null;
  long_vwap: number;
  short_vwap: number;
  profit_per_million: number;
  unrealised_eod: number | null;
  realised_eod: number | null;
  unrealised_mt: number | null;
  realised_mt: number | null;
  swap_eod: number | null;
  volume_traded_usd: number | null;
  commission: number | null;
  company_pnl: number;
}

export interface SafuOverviewRow {
  key: string;
  symbol: string;
  source?: string;
  result: 'PASS' | 'FAIL';
  safu: SafuOverviewMetrics | null;
  db: SafuOverviewMetrics | null;
  diffs: SafuOverviewDiff[];
  message: string;
}

export interface SafuOverviewRun {
  run_id: string;
  module: string;
  status: 'PASS' | 'FAIL' | 'ERROR';
  started_at: string;
  finished_at: string;
  duration_ms: number;
  page_url: string;
  data_source: string;
  source_filter: string;
  group_by?: string[];
  group_by_labels?: string[];
  include_source_dimension?: boolean;
  db_source: string;
  compare_fields: string[];
  inverse_sign_compare_fields?: string[];
  absolute_value_compare_fields?: string[];
  websocket_frame_count: number;
  parsed_frame_index: number | null;
  parsed_row_count: number;
  websocket_parsed_row_count?: number;
  safu_symbol_count: number;
  db_symbol_count: number;
  total_rows: number;
  pass_rows: number;
  fail_rows: number;
  skipped_safu_missing_count?: number;
  skipped_safu_missing_rows?: Array<{
    key: string;
    symbol: string;
    source: string;
    reason: 'safu_symbol_missing';
    message: string;
    safu: null;
    db: SafuOverviewMetrics;
  }>;
  skipped_mt5_no_trade_count?: number;
  skipped_mt5_no_trade_rows?: Array<{
    key: string;
    symbol: string;
    source: string;
    reason: 'safu_no_current_trade' | 'db_no_current_trade';
    message: string;
    safu: SafuOverviewMetrics | null;
    db: SafuOverviewMetrics | null;
  }>;
  rows: SafuOverviewRow[];
  failures: SafuOverviewRow[];
  frame_samples: Array<{ index: number; size: number; type?: string; event?: string; sample: string; hex_prefix?: string }>;
  artifact?: string;
  message: string;
  local_report?: LocalReport;
  local_report_url?: string;
}

export interface WatchListAutomationStep {
  phase?: 'watchlist_creation' | 'report_watchlist_check';
  name: string;
  status: 'PASS' | 'FAIL' | 'ERROR' | 'SKIP';
  message: string;
  watchlist?: string;
  before?: string[];
  after?: string[];
  report_page?: string;
  report_url?: string;
  target_url?: string;
  screenshot_url?: string;
  options?: string[];
  request_verified?: boolean;
  empty_result?: boolean;
  submitted?: boolean;
  selected_watchlist?: string;
  expected_watchlists?: string[];
  visible_watchlists?: string[];
  missing_watchlists?: string[];
}

export interface WatchListAutomationRun {
  module: 'watch-list' | 'watch-list-filters';
  status: 'PASS' | 'FAIL';
  started_at: string;
  finished_at: string;
  duration_ms: number;
  page_url: string;
  requested_count: number;
  created_count: number;
  name_prefix: string;
  created_names: string[];
  remaining_created_names: string[];
  deleted_count: number;
  run_lifecycle_tests: boolean;
  pass_steps: number;
  skip_steps: number;
  fail_steps: number;
  report_pass_pages: string[];
  report_fail_pages: string[];
  run_id: string;
  creation_steps: WatchListAutomationStep[];
  report_steps: WatchListAutomationStep[];
  steps: WatchListAutomationStep[];
  message: string;
}

export type RateLimitScenario = 'login_ip' | 'login_email' | 'mfa_ip' | 'mfa_ticket';

export interface RateLimitAttempt {
  request_no: number;
  phase: 'burst' | 'refill';
  timestamp: string;
  http_status: number;
  business_code?: string | number | null;
  limited: boolean;
  account_locked?: boolean;
  retry_after?: string | null;
  rate_limit_limit?: string | null;
  rate_limit_remaining?: string | null;
  rate_limit_reset?: string | null;
  duration_ms: number;
  message: string;
}

export interface RateLimitSecurityRun {
  module: 'api-rate-limit-security';
  run_id: string;
  scenario: RateLimitScenario;
  scenario_name: string;
  endpoint: string;
  dimension: string;
  capacity: number;
  refill_seconds: number;
  started_at: string;
  finished_at: string;
  duration_ms: number;
  status: 'PASS' | 'FAIL';
  burst_pass: boolean;
  refill_pass: boolean;
  first_limited_request?: number | null;
  limited_request_numbers: number[];
  burst_allowed_count: number;
  burst_limited_count: number;
  waited_refill_seconds: number;
  attempts: RateLimitAttempt[];
  summary: string;
  setup?: Record<string, unknown>;
}

export interface AutomationDefinition {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  trigger_type: string;
  priority: number;
  conditions: Record<string, unknown>;
  actions: Array<Record<string, unknown>> | Record<string, unknown>;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface AutomationExecution {
  id: string;
  automation_id: string;
  monitor_id: string;
  run_id: string;
  status: string;
  matched: boolean;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface AutomationPreview {
  automation_id: string;
  matched: boolean;
  trigger_type: string;
  conditions: Record<string, unknown>;
  planned_actions: Array<Record<string, unknown>>;
  context: Record<string, unknown>;
}

export interface DashboardSummary {
  metric_count: number;
  active_metric_count: number;
  data_source_count: number;
  compare_rule_count: number;
  report_count: number;
  metric_status_counts: Record<string, number>;
  monitors: number;
  target_count: number;
  pass_count: number;
  warn_count: number;
  fail_count: number;
  error_count: number;
  latest_runs: MonitorRun[];
  latest_reports: ReportSnapshot[];
  open_incidents: Incident[];
  open_incident_count: number;
  max_abs_diff: number | null;
  abnormal_points: number;
  missing_points: number;
  latest_dimension_summary: Record<string, unknown>;
  latest_comparable_run: MonitorRun | null;
  comparable_dimension_summary: Record<string, unknown>;
  metric_health: Array<Record<string, unknown>>;
}

export interface MonitorTargets {
  monitor_id: string;
  target_resolution: Record<string, unknown>;
  stats: Record<string, unknown>;
  warnings: string[];
  targets: Array<Record<string, unknown>>;
}

export interface TargetInventoryOverview {
  total_targets: number;
  monitor_count: number;
  metric_count: number;
  active_target_count: number;
  source_count: number;
  dimension_keys: string[];
  rollups: Record<string, unknown>;
  monitors: Array<Record<string, unknown>>;
  targets: Array<Record<string, unknown>>;
}

export interface MetricProfile {
  metric: MetricDefinition;
  data_sources: DataSourceDefinition[];
  compare_rules: CompareRuleDefinition[];
  monitors: Monitor[];
  runs: MonitorRun[];
  reports: ReportSnapshot[];
}

export interface CompareRulePreview {
  rule_id: string;
  rule_name: string;
  rule_type: string;
  status: string;
  summary: Record<string, unknown>;
  details: Array<Record<string, unknown>>;
  detail_count: number;
  sample: Record<string, unknown>;
}
